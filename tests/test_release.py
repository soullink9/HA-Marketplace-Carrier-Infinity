"""Release scripts: date versions (scripts/versions.py), the version check and notes (scripts/release_notes.py),
building and checking the zip (scripts/build_package.py, scripts/check_package.py), publishing on Gitea
(scripts/publish_gitea_release.py) against a fake Gitea server, and planning GitHub's releases
(scripts/plan_github_releases.py). These run in both release workflows, so a mistake here would stop or spoil a release.

Also the rules every workflow keeps (no telemetry, bash, no actions on Gitea, no actions/checkout on pull requests)
and the places that have to agree (the version, and the oldest Home Assistant the integration supports).

Run:  python3 tests/test_release.py   (Python's standard library only; prints PASS/FAIL per check)
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile

sys.dont_write_bytecode = True  # keep __pycache__ out of the repository (and out of the zip built below)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_package  # noqa: E402,I001  (scripts/ is put on the path just above)
import check_package  # noqa: E402
import plan_github_releases  # noqa: E402
import release_notes  # noqa: E402
import versions  # noqa: E402

DOMAIN = "carrier_infinity"
REPO = "soullink9/HA-Marketplace-Carrier-Infinity"
ZIP = f"{DOMAIN}.zip"
FAILURES = []
TMP = Path(tempfile.mkdtemp())
VERSION = json.loads((ROOT / "custom_components" / DOMAIN / "manifest.json").read_text())["version"]


def check(ok, message):
    """Print one result and remember failures."""
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        FAILURES.append(message)


# --- release_notes.py: the tag must match every version in the project, and the notes give the zip's address ---
def notes_script(tag, root=ROOT):
    """Run release_notes.py (from `root`, a copy of the repository when a test changes files) for a tag."""
    notes = TMP / "notes.md"
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "release_notes.py"), tag, REPO, str(notes)],
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout, result.stderr


def repository_copy():
    """The files release_notes.py reads, copied somewhere a test can change them."""
    copy = Path(tempfile.mkdtemp(dir=TMP))
    paths = ["scripts/release_notes.py", "scripts/versions.py", "CHANGELOG.md", "hacs.json"]
    paths += [f"custom_components/{DOMAIN}/manifest.json"]
    for path in paths:
        (copy / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, copy / path)
    return copy


def test_versions():
    """What counts as a version tag, and how versions sort."""
    good = ["v2026.11.29", "V2026.1.5", "v2026.12.31", "v2026.11.29.2", "v2026.11.29.10"]
    bad = ["v2026.01.05", "v2026.11.29-R2", "v2026.11.29.1", "v2026.11.29.0", "v2026.13.1", "v2026.11.32",
           "v1.4.2", "2026.11.29", "v2026.11.29 ", "v2026.11.29\n", "v2026.11.29/../x", "latest"]  # fmt: skip
    check(all(versions.is_version_tag(tag) for tag in good), "date versions are version tags: " + ", ".join(good))
    wrong = [tag for tag in bad if versions.is_version_tag(tag)]
    check(
        not wrong, f"leading zeros, suffixes, a fourth number of 0 or 1, X.Y.Z and stray characters are not ({wrong})"
    )
    order = ["2026.11.9", "2026.11.29", "2026.11.29.2", "2026.11.29.10", "2026.11.30", "2027.1.1"]
    check(
        sorted(sorted(order), key=versions.sort_key) == order,  # text order first, which is wrong
        "versions sort number by number (2026.11.29 < .2 < .10 < 2026.11.30)",
    )
    check(versions.is_version_tag(f"v{VERSION}"), f"the integration's own version is a date version ({VERSION})")


def test_notes():
    """The version check, the notes and the release's title."""
    code, out, err = notes_script(f"v{VERSION}")
    notes = (TMP / "notes.md").read_text() if code == 0 else ""
    check(
        code == 0 and out.strip() == f"title=V{VERSION}",
        f"the integration's own version: notes written, title V{VERSION} given to the workflow ({out.strip()!r} {err.strip()!r})",
    )
    zip_url = f"https://github.com/{REPO}/releases/download/v{VERSION}/{ZIP}"
    check(
        zip_url in notes and "Marketplace" in notes,
        "notes say how to install: the Marketplace, or the zip's own address",
    )
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"].removesuffix(".0")
    check(f"Home Assistant {minimum} and newer" in notes, f"…and the oldest Home Assistant it installs on ({minimum})")
    check(
        "## What's in it" in notes and release_notes.changelog_section(VERSION) is not None,
        "…then that version's changelog",
    )
    check(
        not re.search(r"\]\((?!https?:|#)", notes),
        "every link in the notes is absolute, so it works on the release page",
    )
    check(notes_script(f"V{VERSION}")[0] == 0, "a capital V works too")

    for tag in ("v2026.1.1", "v1.4.2", "v2026.11.29-R2", "v2026.11.29;rm -rf"):
        code, _, err = notes_script(tag)
        check(
            code != 0 and (tag in err or "isn't the integration's version" in err),
            f"{tag}: refused ({err.strip()[:90]})",
        )

    copy = repository_copy()
    manifest = copy / "custom_components" / DOMAIN / "manifest.json"
    data = json.loads(manifest.read_text())
    data["version"] = "2030.1.1"
    manifest.write_text(json.dumps(data))
    code, _, err = notes_script("v2030.1.1", copy)
    check(
        code != 0 and "no section for 2030.1.1" in err, f"a version with no changelog section: refused ({err.strip()})"
    )

    copy = repository_copy()
    changelog = copy / "CHANGELOG.md"
    changelog.write_text(changelog.read_text().replace(f"## {VERSION}\n", f"## {VERSION}.2\n", 1))
    code, _, err = notes_script(f"v{VERSION}", copy)
    check(
        code != 0 and "no section" in err,
        f"only a {VERSION}.2 section: {VERSION} isn't taken for it ({err.strip()})",
    )


# --- build_package.py and check_package.py: what installs as custom_components/<domain>/ ---------------------
def make_zip(name, files):
    """A zip with the given {name: content}."""
    path = TMP / name
    with zipfile.ZipFile(path, "w") as archive:
        for member, data in files.items():
            archive.writestr(member, data)
    return path


def built_files():
    """The real build's files, as {name: bytes}, to make broken copies of."""
    with zipfile.ZipFile(ROOT / "dist" / ZIP) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_package():
    """The real build passes; every kind of broken zip is refused."""
    first = build_package.build()
    first_bytes = first.read_bytes()
    check(check_package.problems_in(first) == [], f"the real build: dist/{ZIP} passes the install check")
    check(build_package.build().read_bytes() == first_bytes, "building again gives the same zip, byte for byte")
    good = built_files()
    check(all(name.startswith(f"{DOMAIN}/") for name in good), f"everything is inside {DOMAIN}/")
    check(not any("__pycache__" in name for name in good), "no __pycache__ in the zip")

    flat = {name.split("/", 1)[1]: data for name, data in good.items()}
    check(check_package.problems_in(make_zip("flat.zip", flat)) != [], f"files not inside {DOMAIN}/: refused")
    (TMP / "page.zip").write_text("<html>release page</html>")
    check(check_package.problems_in(TMP / "page.zip") != [], "a web page saved as .zip: refused")
    old = dict(good)
    manifest = json.loads(old[f"{DOMAIN}/manifest.json"])
    manifest["version"] = "0.0.1"
    old[f"{DOMAIN}/manifest.json"] = json.dumps(manifest)
    problems = check_package.problems_in(make_zip("old.zip", old))
    check(any("rebuild" in problem for problem in problems), "a zip of another version: refused")
    leftovers = {**good, f"{DOMAIN}/__pycache__/const.cpython-314.pyc": b"\0"}
    check(check_package.problems_in(make_zip("cache.zip", leftovers)) != [], "a zip with __pycache__ in it: refused")
    for required in ("brand/icon.png", "brand/icon@2x.png", "LICENSE"):
        missing = {name: data for name, data in good.items() if name != f"{DOMAIN}/{required}"}
        check(check_package.problems_in(make_zip("missing.zip", missing)) != [], f"a zip without {required}: refused")
    swapped = {**good, f"{DOMAIN}/brand/icon@2x.png": good[f"{DOMAIN}/brand/icon.png"]}
    problems = check_package.problems_in(make_zip("small.zip", swapped))
    check(any("512×512" in problem for problem in problems), f"an icon@2x.png that isn't 512×512: refused ({problems})")
    not_png = {**good, f"{DOMAIN}/brand/icon.png": b"<svg/>"}
    check(check_package.problems_in(make_zip("svg.zip", not_png)) != [], "an icon that isn't a PNG: refused")
    unsafe = {**good, f"{DOMAIN}/../evil.py": b""}
    check(check_package.problems_in(make_zip("unsafe.zip", unsafe)) != [], "a path climbing out with ..: refused")
    wrong_domain = dict(good)
    manifest = json.loads(good[f"{DOMAIN}/manifest.json"])
    manifest["domain"] = "something_else"
    wrong_domain[f"{DOMAIN}/manifest.json"] = json.dumps(manifest)
    check(
        check_package.problems_in(make_zip("domain.zip", wrong_domain)) != [], "a manifest for another domain: refused"
    )


# --- publish_gitea_release.py against a fake Gitea ------------------------------------------------------------
class FakeGitea(BaseHTTPRequestHandler):
    """Just enough of Gitea's release API: releases by tag, create, edit, delete and upload attachments."""

    releases = {}
    calls = []
    uploads = {}  # asset id -> (bytes, sent as "attachment", content type)
    next_id = 1
    fail_uploads = False  # refuse every upload, like a Gitea whose disk is full

    def log_message(self, *args):
        """Keep the test's output to its results."""

    def reply(self, code, body=None):
        """Send a JSON reply."""
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        """Every method: check the token, then act like Gitea's release endpoints."""
        base = "/api/v1/repos/owner/repo"
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        FakeGitea.calls.append((self.command, self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "token secret":
            return self.reply(401, {"message": "token is required"})
        if not path.startswith(base):
            return self.reply(404, {"message": "not found"})
        path = path[len(base) :]
        if self.command == "GET" and path.startswith("/releases/tags/"):
            tag = path.rsplit("/", 1)[1]
            found = [release for release in FakeGitea.releases.values() if release["tag_name"] == tag]
            if found:
                return self.reply(200, found[0])
            return self.reply(404, {"message": "release not found"})
        if self.command == "POST" and path == "/releases":
            release = {**json.loads(body), "id": FakeGitea.next_id, "assets": []}
            FakeGitea.releases[release["id"]] = release
            FakeGitea.next_id += 1
            return self.reply(201, release)
        match = re.fullmatch(r"/releases/(\d+)(/assets(?:/(\d+))?)?", path)
        if not match or int(match[1]) not in FakeGitea.releases:
            return self.reply(404, {"message": "not found"})
        release = FakeGitea.releases[int(match[1])]
        if self.command == "PATCH" and not match[2]:
            release.update(json.loads(body))
            return self.reply(200, release)
        if self.command == "DELETE" and match[3]:
            release["assets"] = [asset for asset in release["assets"] if asset["id"] != int(match[3])]
            return self.reply(204)
        if self.command == "POST" and match[2] and not match[3] and FakeGitea.fail_uploads:
            return self.reply(500, {"message": "upload failed"})
        if self.command == "POST" and match[2] and not match[3]:
            boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
            part = body.split(b"--" + boundary)[1]
            head, content = part.split(b"\r\n\r\n", 1)
            name = self.path.split("name=")[1]
            asset = {"id": FakeGitea.next_id, "name": name}
            content_type = re.search(rb"Content-Type: ([^\r]+)", head)[1].decode()
            FakeGitea.uploads[asset["id"]] = (content[:-2], b'name="attachment"' in head, content_type)
            FakeGitea.next_id += 1
            release["assets"].append(asset)
            return self.reply(201, asset)
        return self.reply(405, {"message": "method not allowed"})

    do_GET = do_POST = do_PATCH = do_DELETE = handle_any


def test_publish():
    """Create, update, refuse: the Gitea side of a release."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGitea)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    gitea_url = f"http://127.0.0.1:{server.server_port}"
    files = [ROOT / "dist" / ZIP] + [ROOT / "dist" / name for _, name in build_package.EXTRA_COPIES]
    env = {**os.environ, "GITHUB_SERVER_URL": gitea_url, "GITHUB_REPOSITORY": "owner/repo", "RELEASE_TOKEN": "secret"}
    notes_script(f"v{VERSION}")
    notes = (TMP / "notes.md").read_text()

    def run_publish(title, extra_env=None, upload=files):
        command = [sys.executable, str(ROOT / "scripts" / "publish_gitea_release.py"), "v1.9.0", "abc123", title]
        command += [str(TMP / "notes.md")] + [str(path) for path in upload]
        return subprocess.run(command, env={**env, **(extra_env or {})}, capture_output=True, text=True)

    result = run_publish("V1.9.0")
    release = next(iter(FakeGitea.releases.values()), {})
    check(
        result.returncode == 0
        and release.get("tag_name") == "v1.9.0"
        and release.get("target_commitish") == "abc123"
        and release.get("name") == "V1.9.0"
        and release.get("body") == notes
        and release.get("prerelease") is False,
        f"new release: created with its tag on the released commit, title and notes ({result.stdout.strip()!r} {result.stderr.strip()!r})",
    )
    uploaded = {asset["name"]: FakeGitea.uploads[asset["id"]] for asset in release.get("assets", [])}
    check(
        sorted(uploaded) == sorted(path.name for path in files)
        and all(uploaded[path.name][:2] == (path.read_bytes(), True) for path in files),
        f'…and its files uploaded byte for byte, as Gitea\'s "attachment" field ({", ".join(sorted(uploaded))})',
    )
    check(uploaded.get(ZIP, (None, None, ""))[2] == "application/zip", "the zip is sent as application/zip")
    check(all(auth == "token secret" for _, _, auth in FakeGitea.calls), "every call carries the token")

    result = run_publish("V1.9.0 again")
    check(
        result.returncode == 0
        and len(FakeGitea.releases) == 1
        and release["name"] == "V1.9.0 again"
        and sorted(asset["name"] for asset in release["assets"]) == sorted(path.name for path in files),
        "run again for the same tag: the release is updated and its files replaced, not doubled",
    )

    before = sorted((asset["id"], asset["name"]) for asset in release["assets"])
    FakeGitea.fail_uploads = True
    result = run_publish("V1.9.0 upload fails")
    FakeGitea.fail_uploads = False
    check(
        result.returncode != 0 and sorted((asset["id"], asset["name"]) for asset in release["assets"]) == before,
        "an upload that fails: stops with an error, and the release keeps its previous files",
    )

    result = run_publish("V1.9.0", {"RELEASE_TOKEN": "wrong"})
    check(
        result.returncode != 0 and "401" in result.stderr,
        f"a token Gitea refuses: stops with Gitea's answer ({result.stderr.strip()[:80]})",
    )
    result = run_publish(
        "V1.9.0 inside", {"GITHUB_SERVER_URL": "https://gitea.example.invalid", "GITEA_INTERNAL_URL": gitea_url}
    )
    check(
        result.returncode == 0 and release["name"] == "V1.9.0 inside",
        "public address unreachable from the runner: GITEA_INTERNAL_URL is used instead",
    )
    result = run_publish("V1.9.0", {"RELEASE_TOKEN": ""})
    check(
        result.returncode != 0 and "RELEASE_TOKEN" in result.stderr, "no token: stops and says which setting is missing"
    )
    result = run_publish("V1.9.0", upload=[])
    check(
        result.returncode != 0 and "Nothing to upload" in result.stderr, "no files named: stops before touching Gitea"
    )
    server.shutdown()


# --- plan_github_releases.py: which releases GitHub still needs, after a push from Gitea's mirror ---
def test_plan():
    """Missing and draft releases are planned oldest first; "Latest" goes only to the newest version."""
    plan = plan_github_releases.plan
    tags = ["v1.4.2", "v2026.11.29", "v2026.11.9", "v2026.11.29.10", "v2026.11.29.2", "latest", "v2026.01.05"]
    releases = [{"tagName": "v1.4.2", "isDraft": False}, {"tagName": "v2026.11.9", "isDraft": True}]
    planned, skipped = plan(tags, releases)
    check(
        [entry["tag"] for entry in planned] == ["v2026.11.9", "v2026.11.29", "v2026.11.29.2", "v2026.11.29.10"]
        and not skipped,
        "every version tag without a published release (a draft counts as missing), oldest first, number by number; "
        "X.Y.Z and other tags ignored",
    )
    check(
        [entry["tag"] for entry in planned if entry["latest"]] == ["v2026.11.29.10"],
        "only the newest version is Latest",
    )
    check(
        plan(["v2026.11.29"], [{"tagName": "v2026.11.29", "isDraft": False}]) == ([], []),
        "every release published: nothing to do",
    )
    planned, _ = plan(["v2026.11.28", "v2026.11.29"], [{"tagName": "v2026.11.29", "isDraft": False}])
    check(planned == [{"tag": "v2026.11.28", "latest": False}], "an older version published late isn't made Latest")
    planned, skipped = plan(["v2026.11.1", "v2026.11.2"], [], buildable=lambda tag: tag != "v2026.11.1")
    check(
        skipped == ["v2026.11.1"] and [entry["tag"] for entry in planned] == ["v2026.11.2"],
        "a tag without the scripts is left out",
    )

    # The script itself, in a real repository: an old tag from before scripts/, then two releases, one published.
    repo = Path(tempfile.mkdtemp(dir=TMP))
    git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "old"], check=True)
    subprocess.run([*git, "tag", "v2026.1.1"], check=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "release_notes.py").write_text("")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "scripts"], check=True)
    subprocess.run([*git, "tag", "v2026.2.1"], check=True)
    subprocess.run([*git, "tag", "v2026.2.1.2"], check=True)
    (repo / "releases.json").write_text(json.dumps([{"tagName": "v2026.2.1", "isDraft": False}]))
    outputs = repo / "outputs.txt"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "plan_github_releases.py"), "releases.json", str(outputs)],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    check(
        result.returncode == 0 and outputs.read_text() == 'releases=[{"tag": "v2026.2.1.2", "latest": true}]\n',
        f"the script writes the plan to the step's outputs ({result.stderr.strip() or outputs.read_text().strip()})",
    )
    check("::warning::v2026.1.1" in result.stdout, "…and warns, in the run's log, about the tag it can't build")


# --- the workflows and the places that must agree ---------------------------------------------------------------
WORKFLOWS = sorted([*ROOT.glob(".github/workflows/*.yml"), *ROOT.glob(".gitea/workflows/*.yml")])


def top_level_block(text, key):
    """The lines of a top-level YAML block (`key:` at column 0, up to the next top-level key), without comments."""
    match = re.search(rf"^{key}:.*\n((?:[ #].*\n|\n)*)", text, re.M)
    if not match:
        return []
    return [line.strip() for line in match[1].splitlines() if line.strip() and not line.strip().startswith("#")]


def test_no_telemetry():
    """Every workflow turns off telemetry for every tool it runs, in its top-level env (see docs/Privacy.md)."""
    check(len(WORKFLOWS) == 5, f"five workflows (update this count when adding one): {[p.name for p in WORKFLOWS]}")
    for path in WORKFLOWS:
        env = top_level_block(path.read_text(), "env")
        name = path.relative_to(ROOT)
        check(
            env[:2] == ['GH_TELEMETRY: "false"', 'DO_NOT_TRACK: "1"'],
            f"{name}: its env starts by turning telemetry off",
        )


def test_workflow_rules():
    """bash everywhere, no actions on Gitea, no actions/checkout where pull requests run, permissions declared."""
    for path in WORKFLOWS:
        text = path.read_text()
        name = path.relative_to(ROOT)
        check(top_level_block(text, "defaults") == ["run:", "shell: bash"], f"{name}: bash is the default shell")
        check(top_level_block(text, "permissions") or "permissions: {}" in text, f"{name}: declares its permissions")
        uses = re.findall(r"uses:\s*(\S+)", text)
        if ".gitea" in path.parts:
            check(not uses, f"{name}: no actions (Gitea would download them from GitHub)")
            check("@sha256:" in text, f"{name}: the container image is pinned by digest")
        else:
            check(
                all(re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u) for u in uses), f"{name}: every action pinned to a commit"
            )
        if re.search(r"^\s*pull_request:", text, re.M):
            check(
                not any(u.startswith("actions/checkout") for u in uses),
                f"{name}: runs on pull requests, so no checkout",
            )
    scripts_used = {m for path in WORKFLOWS for m in re.findall(r"scripts/[\w.]+", path.read_text())}
    missing = [s for s in scripts_used if not (ROOT / s).exists()]
    check(not missing, f"every script a workflow calls exists ({missing})")
    for script in ROOT.glob("scripts/*.sh"):
        lines = script.read_text().splitlines()
        check(
            lines[0] == "#!/usr/bin/env bash" and "set -euo pipefail" in lines and os.access(script, os.X_OK),
            f"{script.name}: bash, set -euo pipefail, executable",
        )


def test_minimum_home_assistant():
    """hacs.json, the README, the installation page and CONTRIBUTING.md name the same oldest Home Assistant."""
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    check(re.fullmatch(r"\d{4}\.\d{1,2}\.0", minimum) is not None, f"hacs.json sets it explicitly ({minimum})")
    short = minimum.removesuffix(".0")
    places = {
        "README.md": r"\*\*Needs:\*\* Home Assistant (\d{4}\.\d+) or newer",
        "docs/Installation.md": r"\*\*Needs:\*\* Home Assistant (\d{4}\.\d+) or newer",
        "CONTRIBUTING.md": r"### The Marketplace[\s\S]*?Home Assistant (\d{4}\.\d+)",
    }
    for path, pattern in places.items():
        found = re.search(pattern, (ROOT / path).read_text())
        check(found and found[1] == short, f"{path} says Home Assistant {short} ({found and found[1]})")


# Every rule of Home Assistant's integration quality scale, by tier, as hassfest lists them
# (script/hassfest/quality_scale.py in Home Assistant core). Update when Home Assistant adds or retires a rule.
QUALITY_SCALE = {
    "bronze": [
        "action-setup",
        "appropriate-polling",
        "brands",
        "common-modules",
        "config-flow-test-coverage",
        "config-flow",
        "dependency-transparency",
        "docs-actions",
        "docs-conditions",
        "docs-high-level-description",
        "docs-installation-instructions",
        "docs-removal-instructions",
        "docs-triggers",
        "entity-event-setup",
        "entity-unique-id",
        "has-entity-name",
        "runtime-data",
        "test-before-configure",
        "test-before-setup",
        "unique-config-entry",
    ],
    "silver": [
        "action-exceptions",
        "config-entry-unloading",
        "docs-configuration-parameters",
        "docs-installation-parameters",
        "entity-unavailable",
        "integration-owner",
        "log-when-unavailable",
        "parallel-updates",
        "reauthentication-flow",
        "test-coverage",
    ],
    "gold": [
        "devices",
        "diagnostics",
        "discovery-update-info",
        "discovery",
        "docs-data-update",
        "docs-examples",
        "docs-known-limitations",
        "docs-supported-devices",
        "docs-supported-functions",
        "docs-troubleshooting",
        "docs-use-cases",
        "dynamic-devices",
        "entity-category",
        "entity-device-class",
        "entity-disabled-by-default",
        "entity-translations",
        "exception-translations",
        "icon-translations",
        "reconfiguration-flow",
        "repair-issues",
        "stale-devices",
    ],
    "platinum": ["async-dependency", "inject-websession", "strict-typing"],
}


def read_quality_scale(path):
    """The rules in quality_scale.yaml as {rule: (status, comment)}, plus any line it couldn't read.

    The file keeps to two shapes, so a few lines of parsing do (the tests use only Python's standard library):
    `  rule: status`, or `  rule:` followed by `    status: ...` and `    comment: ...` on one line each.
    """
    rules, unreadable, current = {}, [], None
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#") or line == "rules:":
            continue
        if match := re.fullmatch(r"  ([a-z-]+):(?: (\w+))?", line):
            current = match[1]
            if current in rules:
                unreadable.append(f"{current} listed twice")
            rules[current] = (match[2], None)
        elif current and (match := re.fullmatch(r"    (status|comment): (.+)", line)):
            status, comment = rules[current]
            rules[current] = (match[2], comment) if match[1] == "status" else (status, match[2])
        else:
            unreadable.append(line)
    return rules, unreadable


def test_quality_scale():
    """quality_scale.yaml names every rule once, with a known status, and says why each exempt rule doesn't apply."""
    manifest = json.loads((ROOT / "custom_components" / DOMAIN / "manifest.json").read_text())
    rules, unreadable = read_quality_scale(ROOT / "custom_components" / DOMAIN / "quality_scale.yaml")
    check(not unreadable, f"quality_scale.yaml: every line is a rule, a status or a comment ({unreadable})")
    every_rule = [rule for tier in QUALITY_SCALE.values() for rule in tier]
    check(sorted(rules) == sorted(every_rule), f"quality_scale.yaml lists all {len(every_rule)} rules, and only those")
    bad = [rule for rule, (status, _) in rules.items() if status not in ("done", "todo", "exempt")]
    check(not bad, f"quality_scale.yaml: every status is done, todo or exempt ({bad})")
    silent = [rule for rule, (status, comment) in rules.items() if status == "exempt" and not comment]
    check(not silent, f"quality_scale.yaml: every exempt rule says why ({silent})")
    typing = dict(
        line.split("==", 1)
        for line in (ROOT / "requirements-typing.txt").read_text().splitlines()
        if line and not line.startswith("#")
    )
    library, version = manifest["requirements"][0].split("==")
    check(typing.get(library) == version, f"requirements-typing.txt: {library} at manifest.json's version ({version})")
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    checked = typing.get("homeassistant", "0")
    check(
        [int(part) for part in checked.split(".")] >= [int(part) for part in minimum.split(".")],
        f"requirements-typing.txt: type checks against Home Assistant {checked}, not older than hacs.json's {minimum}",
    )
    check("mypy" in typing, "requirements-typing.txt pins mypy")
    declared = manifest.get("quality_scale")
    if declared:
        tiers = list(QUALITY_SCALE)
        needed = [rule for tier in tiers[: tiers.index(declared) + 1] for rule in QUALITY_SCALE[tier]]
        unmet = [rule for rule in needed if rules.get(rule, ("todo",))[0] == "todo"]
        check(not unmet, f"manifest.json claims {declared}, and every rule up to it is done or exempt ({unmet})")


if __name__ == "__main__":
    try:
        test_versions()
        test_notes()
        test_package()
        test_publish()
        test_plan()
        test_no_telemetry()
        test_workflow_rules()
        test_minimum_home_assistant()
        test_quality_scale()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        sys.exit(1)
    print("All checks passed.")
