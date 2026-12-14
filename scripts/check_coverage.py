#!/usr/bin/env python3
"""Line coverage of the integration by the test scripts, with Python's standard library only (sys.monitoring).

Home Assistant's quality scale asks for more than 95% of the integration's lines covered by tests, and every line of
config_flow.py. The tests are plain scripts (see tests/README.md), so this runs each one in its own process, records
which of the integration's lines ran, and fails when either bar is missed:

    python3 scripts/check_coverage.py                    run the test scripts, print the table, check the bars
    python3 scripts/check_coverage.py --trace OUT ARGS   (internal) run one script under the recorder, lines go to OUT

A line counts as code when Python compiles an instruction for it, so comments, blank lines and docstrings never count
against the total. scripts/check.sh runs this instead of calling the test scripts directly.
"""

import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import CodeType

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "custom_components" / "carrier_infinity"
# The test scripts and their arguments (SOAK_YEARS and SOAK_SEEDS set the electricity simulation's length).
TESTS = [
    ["tests/test_integration.py"],
    ["tests/test_energy_soak.py", os.environ.get("SOAK_YEARS", "3"), os.environ.get("SOAK_SEEDS", "2")],
]
OVERALL_MINIMUM = 95.0  # percent of all the integration's lines (quality scale: test-coverage)
FULL_COVERAGE = ("config_flow.py",)  # files whose every line must run (quality scale: config-flow-test-coverage)


def code_lines(path: Path) -> set[int]:
    """The lines of a Python file that hold code: every line any instruction of the compiled file belongs to."""
    lines: set[int] = set()
    pending = [compile(path.read_text(), str(path), "exec")]
    while pending:
        code = pending.pop()
        lines.update(line for _, _, line in code.co_lines() if line is not None and line > 0)
        # Annotations are compiled into separate __annotate__ functions (Python 3.14) that only run when something
        # asks for them, which Home Assistant doesn't: they are type hints, not code the tests could reach.
        pending.extend(c for c in code.co_consts if isinstance(c, CodeType) and c.co_name != "__annotate__")
    return lines


def trace(out: Path, script: list[str]) -> int:
    """Run one test script in this process, record the integration's lines it runs, write them to `out` as JSON."""
    prefix = str(SOURCE) + os.sep
    seen: dict[str, set[int]] = {}
    monitoring = sys.monitoring
    tool = monitoring.COVERAGE_ID

    def on_line(code: CodeType, line: int) -> object:
        """Remember the line if it is the integration's; either way, never report this spot again (keeps it fast)."""
        if code.co_filename.startswith(prefix):
            seen.setdefault(code.co_filename, set()).add(line)
        return monitoring.DISABLE

    monitoring.use_tool_id(tool, "carrier_infinity coverage")
    monitoring.register_callback(tool, monitoring.events.LINE, on_line)
    monitoring.set_events(tool, monitoring.events.LINE)
    sys.argv = script
    sys.path.insert(0, str(Path(script[0]).resolve().parent))  # as when the script is run directly
    status = 0
    try:
        runpy.run_path(script[0], run_name="__main__")
    except SystemExit as exit_:
        status = exit_.code if isinstance(exit_.code, int) else (0 if exit_.code is None else 1)
    finally:
        monitoring.set_events(tool, monitoring.events.NO_EVENTS)
        monitoring.free_tool_id(tool)
        out.write_text(json.dumps({name: sorted(lines) for name, lines in seen.items()}))
    return status


def main() -> int:
    """Run every test script under the recorder, then print the coverage table and check the bars."""
    ran: dict[str, set[int]] = {}
    failed = []
    with tempfile.TemporaryDirectory() as tmp:
        for number, script in enumerate(TESTS):
            out = Path(tmp) / f"{number}.json"
            result = subprocess.run([sys.executable, __file__, "--trace", str(out), *script], cwd=ROOT, check=False)
            if result.returncode:
                failed.append(script[0])
            if out.exists():
                for name, lines in json.loads(out.read_text()).items():
                    ran.setdefault(name, set()).update(lines)
    if failed:
        print(f"\nTests failed: {', '.join(failed)}")
        return 1

    total_code = total_ran = 0
    problems = []
    print(f"\n{'File':<20} {'Lines':>6} {'Missed':>7} {'Cover':>7}   Missed lines")
    for path in sorted(SOURCE.glob("*.py")):
        code = code_lines(path)
        missed = sorted(code - ran.get(str(path), set()))
        cover = 100.0 * (len(code) - len(missed)) / len(code) if code else 100.0
        total_code, total_ran = total_code + len(code), total_ran + len(code) - len(missed)
        print(f"{path.name:<20} {len(code):>6} {len(missed):>7} {cover:>6.1f}%   {', '.join(map(str, missed))}")
        if path.name in FULL_COVERAGE and missed:
            problems.append(f"{path.name} must be fully covered")
    overall = 100.0 * total_ran / total_code
    print(f"{'Total':<20} {total_code:>6} {total_code - total_ran:>7} {overall:>6.1f}%")
    if overall <= OVERALL_MINIMUM:
        problems.append(f"overall coverage must be above {OVERALL_MINIMUM:.0f}%")
    for problem in problems:
        print(f"FAIL {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--trace"]:
        sys.exit(trace(Path(sys.argv[2]), sys.argv[3:]))
    sys.exit(main())
