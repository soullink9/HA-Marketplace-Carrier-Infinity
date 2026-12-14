# Contributing to Carrier Infinity (Cloud)

Thanks for helping. [docs/Development.md](docs/Development.md) explains how the integration works inside; this page
says how to check a change, the standards every change keeps, how to write commits, and how releases are made.

## Checking a change

You need Python 3.14 (what Home Assistant 2026.11 runs on). From the repository root:

```sh
uv venv -p 3.14 .venv && source .venv/bin/activate   # or any Python 3.14 virtual environment
scripts/check.sh
```

`scripts/check.sh` is exactly what both CI systems run:

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-ci.txt   # ruff, pinned by hash
ruff check && ruff format --check
python -m pip install --no-deps --only-binary=:all: -r requirements-typing.txt     # mypy, Home Assistant's types
(cd custom_components && mypy --config-file ../pyproject.toml -p carrier_infinity)  # strict typing
python -m pip install -r requirements_test.txt                                         # carrier-api
python3 scripts/check_coverage.py   # test_integration.py and test_energy_soak.py 3 2, with line coverage
python3 tests/test_release.py
python3 scripts/build_package.py
```

`scripts/check.sh lint`, `scripts/check.sh typing` and `scripts/check.sh test` run each part. The type check is
`mypy --strict`, and the coverage check fails when the tests cover 95% of the integration's lines or less, or miss
any line of `config_flow.py` (Home Assistant's quality scale asks for both; see
[docs/Development.md](docs/Development.md#quality-scale-and-trade-offs)). Any change to the electricity meter (`sensor.py`)
or the coordinator gets the full simulation before it ships: `SOAK_YEARS=30 SOAK_SEEDS=6 scripts/check.sh test`.
Home Assistant's `hassfest` and the Marketplace's HACS action run only on GitHub, after a push.

## Standards for every change

- **Readable over clever.** Write code a newcomer can follow on the first read: a few plain lines with a named
  variable beat a dense one-liner or a nested conditional expression.
- **Comment the why.** Every function and class has a docstring. Comments explain non-obvious reasons (a quirk of
  Carrier's cloud, a Home Assistant rule, a trade-off), not what each line does.
- **Consistent names.** The same words for the same things, Home Assistant's conventions, `snake_case` in Python.
- **Docs in step.** README, `docs/`, docstrings, comments and `CHANGELOG.md` change in the same commit as the code
  they describe.
- **Tests green, behaviour kept.** Every bug fix adds the situation that caused it as a test.
- **No new dependencies without approval** (integration requirements, test packages, CI tools, actions). The only
  requirement is carrier-api, pinned exactly in `manifest.json`, `requirements_test.txt` and
  `requirements-typing.txt`.
- **Fully typed.** Every function has type hints and `mypy --strict` passes; use `CarrierConfigEntry` for the entry.
- **Quality scale kept.** A change that affects a rule updates
  [quality_scale.yaml](custom_components/carrier_infinity/quality_scale.yaml).
- **All cloud traffic goes through carrier_api.** The integration never builds its own requests to Carrier.
- **Validate Carrier's data.** Readings go through `helpers.finite`: anything that isn't a finite number counts as
  missing, and one bad reading never fails a whole update.
- **Secrets stay out of the log and diagnostics.** `coordinator.py` redacts passwords and tokens in the logs of gql,
  carrier_api and the integration; add any new logger that can carry them to `_REDACTED_LOGGERS`. Never log a
  websocket message's body, a serial number or a raw reply. `diagnostics.py` redacts credentials, tokens and serials.
- **Never sign in over and over.** A rejected password stops the integration and asks the user (reauth).
- **Unique IDs never change**, and the electricity meter's saved keys are never renamed (see Development).
- **Security trade-offs are written down** in [docs/Development.md](docs/Development.md#quality-scale-and-trade-offs).

### Test layout

```text
tests/
  stubs.py              stand-ins for Home Assistant 2026.11 and carrier_api's network layer
  test_integration.py   the real integration against the stand-ins and recorded Carrier data
  test_energy_soak.py   a long simulation of the electricity meter; takes years and seeds as arguments
  test_release.py       the release scripts, the workflows' rules, and the places that must agree
  fixtures/             recorded Carrier responses (from carrier_api's tests)
```

Every `test_*.py` is a plain script: it exits non-zero if any check fails. They move to
`pytest-homeassistant-custom-component` once it has a release for Home Assistant 2026.11.

### The Marketplace

`hacs.json` is the Marketplace's file: the name it lists and the oldest Home Assistant the integration installs on,
currently Home Assistant 2026.11 (`"homeassistant": "2026.11.0"`). It doesn't set `zip_release`: the Marketplace
installs `custom_components/carrier_infinity/` from the tagged source. When a change needs a newer Home Assistant,
raise it here, in the README's and docs/Installation.md's **Needs** lines, and in this section; a test fails if they
disagree.

### Only the latest Home Assistant

The integration is built for the current Home Assistant release and nothing older. When Home Assistant adds a new
behaviour (like 2026.11's in-place entity ID change), opt in straight away, and remove any code kept for older
releases.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/), imperative, lower case after the type: `feat`, `fix`,
`ci`, `docs`, `refactor`, `test`, `chore`. A release commit ends its subject with `, release <version>`. The body is
one or two plain sentences, then `- ` bullets.

```
fix: keep the last value when Carrier is briefly unreachable, release 2026.12.3

A one-off connection error no longer makes the thermostats unavailable:
- retry the refresh once after 10 seconds
- add the failure to the tests
```

A breaking change (entity IDs, state values, removed options) adds `!` after the type and a `BREAKING CHANGE:`
paragraph, and needs the maintainer's approval first. No trailers except `Co-authored-by:` for a human contributor
whose work is applied.

## Releasing

Gitea is the main copy of this repository. It push-mirrors to GitHub, the public copy the Marketplace installs from,
so every link in the docs and release notes points at GitHub.

**Versions are dates:** `YYYY.M.D` with no leading zeros (`2026.1.5`), in US Eastern time; a second release on the
same day adds a fourth number from 2 (`2026.11.29.2`). Never a suffix like `-R2` or `-beta`: Home Assistant and the
Marketplace would sort it below the plain version and not offer it as an update. Tags are `v<version>`, annotated,
with the message `Carrier Infinity (Cloud) <version>`.

Every change to anything that ships or runs (the integration, tests, scripts, workflows, pins) is a release:

1. Change `version` in `custom_components/carrier_infinity/manifest.json`, the only version number in the project.
2. Add `## <version>` at the top of [CHANGELOG.md](CHANGELOG.md), moving anything under `## Unreleased` into it.
   User-facing bullets first; repository changes under `### Repository`.
3. Run `scripts/check.sh`.
4. Commit on `main`, tag: `git tag -a v<version> -m "Carrier Infinity (Cloud) <version>"`.
5. Push both to Gitea: `git push origin main v<version>`. `main` goes before (or with) the tag, never the tag alone.

Then:

- Gitea's **Release** workflow (`.gitea/workflows/release.yml`) checks the tag is a date version matching the
  manifest and the changelog (`scripts/release_notes.py`), runs every check, builds `carrier_infinity.zip` and
  publishes the release `V<version>` on Gitea. If anything fails, nothing is published.
- Gitea's push mirror carries the commits and the tag to GitHub (on push, or at its interval). Every push from it
  starts GitHub's **Release** workflow (`.github/workflows/release.yml`), which publishes every version tag that has
  no GitHub release yet, oldest first, with the same zip, title and notes. The Marketplace picks it up from there.

A change that touches only documentation (README, `docs/`, this page and the other root `.md` files) is a plain
`docs:` commit on `main`, with no version and no tag.

**Pinning:** GitHub actions are pinned by commit SHA (version in a comment), the Gitea image by digest, ruff by
version and wheel hashes in `requirements-ci.txt`, and the type check's packages by exact version in
`requirements-typing.txt` (the file says how to regenerate it for a new Home Assistant). To update one, look up the
new SHA (`git ls-remote`), digest or hashes (`https://pypi.org/pypi/ruff/<version>/json`), replace every occurrence,
and ship it as a release.

**No telemetry:** every workflow sets `GH_TELEMETRY=false` and `DO_NOT_TRACK=1` in its top-level `env`
(`tests/test_release.py` checks it). Check any new tool, action or dependency for telemetry and turn it off; see
[docs/Privacy.md](docs/Privacy.md#telemetry).

**Keep every tag on Gitea.** The mirror makes GitHub's tags match Gitea's, so a tag deleted on Gitea disappears from
GitHub too and its release turns into a draft. Never move or delete a pushed tag: fix forward with a new release.
Never make tags or releases on GitHub itself.

**A release doesn't appear on GitHub:** check that the mirror has synced (Gitea: **Settings → Repository → Mirror
settings → Synchronize now**), then GitHub's **Actions → Release** run. Running it again (**Run workflow**) publishes
every tag still missing a release.

## Reporting bugs

[Open an issue](https://github.com/soullink9/HA-Marketplace-Carrier-Infinity/issues/new/choose) with your Home Assistant
version, the integration's version, your thermostat's model, what you did and what you expected, and the log: on the
integration's page choose **Enable debug logging**, reproduce the problem, then **Disable debug logging** to download
it. **Download diagnostics** helps too. The log contains your thermostat's serial number, so check it before posting.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
