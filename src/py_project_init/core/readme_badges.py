"""Helpers for generating, injecting, and updating Shields.io README badges."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

README_BADGES_OPTION_ID = "enable_readme_badges"
DEFAULT_INITIAL_VERSION = "0.1.0"
DEFAULT_BADGE_STYLE = "flat"
VERSION_BADGE_COLOR = "blue"
LICENSE_BADGE_COLOR = "green"

VERSION_BADGE_PATTERN = re.compile(
    r"(https://img\.shields\.io/badge/version-)(v?)(\d+\.\d+\.\d+)(-[^\s)\]]+)"
)


def is_readme_badges_enabled(context: dict[str, Any]) -> bool:
    """Returns True if README Shields.io badges should be inserted."""
    value = context.get(README_BADGES_OPTION_ID)
    if value is None:
        return True
    return bool(value)


def normalize_license(raw_license: Any) -> str:
    """Returns a stripped license string, or empty string when unset."""
    value = str(raw_license or "").strip()
    if not value or value.lower() in {"keine", "none"}:
        return ""
    return value


def resolve_initial_version(context: dict[str, Any]) -> str:
    """Resolves the initial project version without a leading 'v' prefix."""
    raw_version = str(context.get("version") or "").strip().lstrip("vV")
    return raw_version or DEFAULT_INITIAL_VERSION


def escape_shields_segment(value: str) -> str:
    """Escapes a value for use in a Shields.io static badge path segment."""
    escaped = value.replace("_", "__").replace("-", "--").replace(" ", "_")
    return quote(escaped, safe="-_.")


def build_readme_badges_block(
    version: str = DEFAULT_INITIAL_VERSION,
    license_name: str = "",
    style: str = DEFAULT_BADGE_STYLE,
) -> str:
    """Builds a Markdown block with flat Shields.io version and optional license pills."""
    clean_version = str(version or "").strip().lstrip("vV") or DEFAULT_INITIAL_VERSION
    escaped_version = escape_shields_segment(clean_version)
    lines = [
        f"![Version](https://img.shields.io/badge/version-{escaped_version}-{VERSION_BADGE_COLOR}?style={style})"
    ]

    clean_license = normalize_license(license_name)
    if clean_license:
        escaped_license = escape_shields_segment(clean_license)
        lines.append(
            f"![Lizenz](https://img.shields.io/badge/license-{escaped_license}-{LICENSE_BADGE_COLOR}?style={style})"
        )

    return "\n".join(lines)


def inject_readme_badges(readme_content: str, context: dict[str, Any]) -> str:
    """Inserts Shields.io badges directly below the first H1 heading of README.md."""
    if not is_readme_badges_enabled(context):
        return readme_content

    if (
        VERSION_BADGE_PATTERN.search(readme_content)
        or "img.shields.io/badge/version-" in readme_content
    ):
        return readme_content

    badge_lines = build_readme_badges_block(
        version=resolve_initial_version(context),
        license_name=str(context.get("license") or ""),
    ).splitlines()

    lines = readme_content.splitlines()
    h1_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.startswith("# "):
            h1_idx = idx
            break

    if h1_idx is not None:
        before = lines[: h1_idx + 1]
        after = lines[h1_idx + 1 :]
        while after and not after[0].strip():
            after.pop(0)
        result = before + [""] + badge_lines + ([""] + after if after else [])
    else:
        rest = list(lines)
        while rest and not rest[0].strip():
            rest.pop(0)
        result = badge_lines + ([""] + rest if rest else [])

    return "\n".join(result).rstrip("\r\n") + "\n"


def update_readme_version_badge(readme_content: str, new_version: str) -> str:
    """Updates an existing Shields.io version badge URL in README.md content."""
    clean_version = str(new_version or "").strip().lstrip("vV")
    if not clean_version:
        return readme_content
    return VERSION_BADGE_PATTERN.sub(rf"\g<1>\g<2>{clean_version}\g<4>", readme_content)
