#!/usr/bin/env bash
# Publishes one release on GitHub with gh, from what the release workflow (.github/workflows/release.yml) prepared:
# notes.md from release_notes.py and dist/carrier_infinity.zip from build_package.py.
#
# Reads TAG (already checked to be a version tag), TITLE, LATEST (true for the newest version only) and GH_TOKEN
# from the environment. Gitea publishes with publish_gitea_release.py instead: gh only speaks GitHub's API.
set -euo pipefail

# A draft on this tag is what GitHub leaves when a tag goes missing from Gitea for a while: replace it.
if [[ "$(gh release view "$TAG" --json isDraft --jq .isDraft 2>/dev/null)" == "true" ]]; then
  gh release delete "$TAG" --yes
fi
# "Latest" only for the newest version, so publishing an older version after a newer one doesn't make it the one
# .../releases/latest/download/ hands out. --verify-tag: publish on the tag Gitea sent, and never create one.
gh release create "$TAG" dist/carrier_infinity.zip --verify-tag --title "$TITLE" --notes-file notes.md \
  --latest="$LATEST"
