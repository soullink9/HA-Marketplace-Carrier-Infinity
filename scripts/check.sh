#!/usr/bin/env bash
# Every check a change has to pass, in one place, so the Gitea and GitHub workflows run exactly the same steps (and so
# can anyone, from the repository root, inside a Python 3.14 virtual environment):
#
#   scripts/check.sh          everything: install, lint, every test, build and check the zip
#   scripts/check.sh lint     install ruff, then ruff check and ruff format --check
#   scripts/check.sh test     install, then every test, and build and check the zip
#
# SOAK_YEARS and SOAK_SEEDS set the electricity simulation's length (default: 3 years x 2 seeds, a few seconds; the
# full check before releasing a change to the meter is SOAK_YEARS=30 SOAK_SEEDS=6).
set -euo pipefail
cd "$(dirname "$0")/.."

what="${1:-all}"
case "$what" in
  all | lint | test) ;;
  *)
    echo "usage: scripts/check.sh [all|lint|test]" >&2
    exit 2
    ;;
esac

if [[ "$what" != test ]]; then
  # ruff from the exact wheels whose hashes requirements-ci.txt lists, never a build from source
  python -m pip install --quiet --no-cache-dir --require-hashes --only-binary=:all: -r requirements-ci.txt
  ruff check
  ruff format --check
fi

if [[ "$what" != lint ]]; then
  python -m pip install --quiet --no-cache-dir -r requirements_test.txt
  python3 tests/test_integration.py
  python3 tests/test_energy_soak.py "${SOAK_YEARS:-3}" "${SOAK_SEEDS:-2}"
  python3 tests/test_release.py
  python3 scripts/build_package.py
fi
