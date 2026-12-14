# Tests

Run everything from the repository root, in a Python 3.14 virtual environment. `scripts/check.sh` is what both CI
systems run: it installs `requirements-ci.txt` (ruff, pinned by hash), `requirements-typing.txt` (mypy) and
`requirements_test.txt`, runs ruff and `mypy --strict`, runs the two integration tests below through
`scripts/check_coverage.py` (which fails at 95% line coverage or less, or if `config_flow.py` isn't fully covered),
runs `test_release.py`, and builds and checks the zip. Each test is a plain Python script, not a pytest suite: it prints what it
checks and exits non-zero if anything failed.

| File | What it checks |
|---|---|
| `test_integration.py` | The whole Home Assistant side (coordinator, climate, sensors, new systems and zones, config flow, diagnostics, log filter, translations and icons) against Home Assistant stand-ins (`stubs.py`) and recorded Carrier data (`fixtures/`) |
| `test_energy_soak.py` | Long-run simulation of the lifetime electricity meter (`sensor.py`) against a model of Carrier's cloud; takes years and seeds as arguments (CI runs 3 × 2, the full check is 30 × 6) |
| `test_release.py` | The release scripts in `scripts/` (date versions, the version check and notes, the zip, publishing to a fake Gitea server, GitHub's release plan), that every workflow turns telemetry off, runs bash and pins what it uses, that every place naming the oldest Home Assistant agrees, and that `quality_scale.yaml` lists every quality scale rule |
| `stubs.py` | Stand-ins for Home Assistant 2026.11 and for carrier_api's network layer |
| `fixtures/` | Recorded Carrier responses from carrier_api's test suite (see `fixtures/README.md`) |

The stand-ins can't prove the integration works on a real Home Assistant. Home Assistant's own test harness,
`pytest-homeassistant-custom-component`, replaces them once it has a release for current Home Assistant (the newest,
0.13.375, brings 2026.10.4 and fails to load on 2026.12). Until then, try changes on a real Home Assistant too.
