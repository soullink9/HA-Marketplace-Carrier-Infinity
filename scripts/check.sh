#!/usr/bin/env bash
# Every check a change has to pass, in one place, so the Gitea and GitHub workflows run exactly the same steps (and so
# can anyone, from the repository root, inside a Python 3.14 virtual environment):
#
#   scripts/check.sh          everything: install, lint, type check, every test with coverage, build and check the zip
#   scripts/check.sh lint     install ruff, then ruff check and ruff format --check
#   scripts/check.sh typing   install mypy and Home Assistant (for its type hints), then mypy --strict
#   scripts/check.sh test     install, then every test with coverage, and build and check the zip
#
# SOAK_YEARS and SOAK_SEEDS set the electricity simulation's length (default: 3 years x 2 seeds, a few seconds; the
# full check before releasing a change to the meter is SOAK_YEARS=30 SOAK_SEEDS=6).
set -euo pipefail
cd "$(dirname "$0")/.."

what="${1:-all}"
case "$what" in
  all | lint | typing | test) ;;
  *)
    echo "usage: scripts/check.sh [all|lint|typing|test]" >&2
    exit 2
    ;;
esac

if [[ "$what" == all || "$what" == lint ]]; then
  # ruff from the exact wheels whose hashes requirements-ci.txt lists, never a build from source
  python -m pip install --quiet --no-cache-dir --require-hashes --only-binary=:all: -r requirements-ci.txt
  ruff check
  ruff format --check
fi

if [[ "$what" == all || "$what" == typing ]]; then
  # Home Assistant is installed only for its type hints (quality scale: strict-typing); nothing here runs it.
  # --no-deps: requirements-typing.txt already lists every package, pinned (the file says why)
  python -m pip install --quiet --no-cache-dir --no-deps --only-binary=:all: -r requirements-typing.txt
  (cd custom_components && mypy --config-file ../pyproject.toml -p carrier_infinity)
fi

if [[ "$what" == all || "$what" == test ]]; then
  python -m pip install --quiet --no-cache-dir -r requirements_test.txt
  # Runs tests/test_integration.py and tests/test_energy_soak.py (SOAK_YEARS x SOAK_SEEDS), and fails below 95%
  # line coverage or below 100% for config_flow.py (quality scale: test-coverage, config-flow-test-coverage).
  python3 scripts/check_coverage.py
  python3 tests/test_release.py
  python3 scripts/build_package.py
fi
