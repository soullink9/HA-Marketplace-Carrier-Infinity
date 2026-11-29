"""Date versions: what a release's version and tag look like, and how two versions compare.

Shared by release_notes.py and plan_github_releases.py (standard library only).

A version is the release date, YYYY.M.D, with no leading zeros (2026.1.5, not 2026.01.05): that is Home Assistant's
own format, and Python's version rules would turn 2026.01.05 into 2026.1.5, which would no longer match the tag. A
second or later release on the same day adds a fourth number from 2 up: 2026.11.29.2. Not -R2 or another suffix: Home
Assistant and the Marketplace compare versions with AwesomeVersion, which reads a suffix as a pre-release and sorts
2026.11.29-R2 below 2026.11.29, so the update would never be offered. A tag is the version with v (or V) in front.
"""

import re

# The whole tag, and nothing else: year, month 1-12, day 1-31, and an optional same-day number from 2.
TAG = re.compile(r"[vV][0-9]{4}\.(1[0-2]|[1-9])\.(3[01]|[12][0-9]|[1-9])(\.([2-9]|[1-9][0-9]+))?")


def is_version_tag(tag):
    """True when `tag` is exactly a date-version tag (v2026.11.29 or v2026.11.29.2)."""
    return TAG.fullmatch(tag) is not None


def version_of(tag):
    """The version a tag names: v2026.11.29 -> 2026.11.29. Raises ValueError for anything that isn't a version tag."""
    if not is_version_tag(tag):
        raise ValueError(
            f"{tag!r} isn't a version tag (v<year>.<month>.<day>, or a fourth number for a same-day release)"
        )
    return tag[1:]


def sort_key(version):
    """Sort key comparing versions number by number (2026.11.29 < 2026.11.29.2 < 2026.11.29.10 < 2026.11.30)."""
    return tuple(int(part) for part in version.split("."))
