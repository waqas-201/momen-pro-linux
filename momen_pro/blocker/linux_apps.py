"""XDG ``.desktop`` application discovery for Linux.

Parses ``/usr/share/applications``, ``~/.local/share/applications``, Flatpak,
and Snap desktop directories to enumerate installed GUI applications with their
``Name``, ``Exec``, ``Icon``, and executable/process name.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from momen_pro.models import DEFAULT_LINUX_SOCIAL_APPS, BlockedApp

SOCIAL_HINT_TOKENS: tuple[str, ...] = (
    "discord",
    "vesktop",
    "telegram",
    "slack",
    "signal",
    "element",
    "whatsapp",
    "instagram",
    "tiktok",
    "musically",
    "youtube",
    "freetube",
    "facebook",
    "twitter",
    "snapchat",
    "reddit",
    "pinterest",
    "threads",
    "linkedin",
    "tumblr",
    "twitch",
    "netflix",
    "steam",
    "lutris",
    "heroic",
    "prism",
    "minecraft",
    "spotify",
    "ferdium",
    "rambox",
    "franz",
    "chatterino",
)

SELF_APP_IDS: frozenset[str] = frozenset(
    {
        "momen-pro.desktop",
        "com.momenpro.app.desktop",
        "com.waqas.momenpro.desktop",
    }
)

SELF_EXEC_NAMES: frozenset[str] = frozenset({"momen-pro", "momen_pro"})

_FIELD_CODES: frozenset[str] = frozenset(
    {"%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"}
)

_ENV_KEY_RE_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_")


@dataclass(frozen=True)
class DesktopAppEntry:
    """Parsed metadata for an installed Linux GUI application."""

    desktop_id: str
    desktop_path: Path
    name: str
    exec_line: str
    exec_name: str
    icon_name: str = ""
    categories: tuple[str, ...] = ()
    wm_class: str = ""
    is_social_hint: bool = False

    def to_blocked_app(self) -> BlockedApp:
        """Convert this entry into a ``BlockedApp`` model."""
        return BlockedApp(
            app_id=self.desktop_id,
            label=self.name,
            exec_name=self.exec_name,
            icon_name=self.icon_name,
            is_social_hint=self.is_social_hint,
        )


def default_application_dirs() -> list[Path]:
    """Return standard XDG application directories ordered by override priority."""
    dirs: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        resolved = p.expanduser()
        if resolved not in seen:
            seen.add(resolved)
            dirs.append(resolved)

    xdg_data_home = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg_data_home:
        _add(Path(xdg_data_home) / "applications")
    _add(Path.home() / ".local" / "share" / "applications")
    _add(Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "applications")

    xdg_data_dirs = os.environ.get("XDG_DATA_DIRS", "").strip()
    if xdg_data_dirs:
        for raw_dir in xdg_data_dirs.split(":"):
            cleaned = raw_dir.strip()
            if cleaned:
                _add(Path(cleaned) / "applications")
    else:
        _add(Path("/usr/local/share/applications"))
        _add(Path("/usr/share/applications"))

    _add(Path("/var/lib/flatpak/exports/share/applications"))
    _add(Path("/var/lib/snapd/desktop/applications"))
    return dirs


def _is_env_assignment(token: str) -> bool:
    if "=" not in token:
        return False
    key = token.split("=", 1)[0]
    return bool(key) and all(ch in _ENV_KEY_RE_CHARS for ch in key)


def extract_exec_binary(exec_line: str) -> str:
    """Extract the primary executable/process name from a ``.desktop`` Exec value."""
    raw = (exec_line or "").strip()
    if not raw:
        return ""

    # Unescape XDG Exec escaped quotes if needed; shlex handles standard quoting.
    try:
        tokens = shlex.split(raw)
    except ValueError:
        tokens = raw.split()

    cleaned_tokens = [
        tok for tok in tokens if tok and tok not in _FIELD_CODES and not tok.startswith("%")
    ]
    if not cleaned_tokens:
        return ""

    idx = 0
    while idx < len(cleaned_tokens):
        tok = cleaned_tokens[idx]
        base = Path(tok).name
        if base == "env" or _is_env_assignment(tok):
            idx += 1
            continue
        if base == "flatpak" and idx + 1 < len(cleaned_tokens) and cleaned_tokens[idx + 1] == "run":
            # Skip `flatpak run [--options] <app-id>` and extract app-id/segment
            j = idx + 2
            while j < len(cleaned_tokens) and cleaned_tokens[j].startswith("-"):
                j += 1
            if j < len(cleaned_tokens):
                app_id = cleaned_tokens[j]
                return app_id.rsplit(".", 1)[-1].lower()
        return base

    return ""


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "yes"}


def _is_social_app(desktop_id: str, name: str, exec_name: str, categories: tuple[str, ...]) -> bool:
    haystack = f"{desktop_id} {name} {exec_name}".lower()
    if any(token in haystack for token in SOCIAL_HINT_TOKENS):
        return True
    cat_lower = {c.lower() for c in categories}
    return bool(cat_lower & {"instantmessaging", "chat", "ircclient", "game"})


def parse_desktop_file(
    path: Path | str,
    *,
    desktop_id: str | None = None,
    include_hidden: bool = False,
) -> DesktopAppEntry | None:
    """Parse a single XDG ``.desktop`` file, returning None if invalid or hidden."""
    file_path = Path(path)
    try:
        content = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    in_desktop_entry = False
    found_desktop_entry = False
    fields: dict[str, str] = {}

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            if section == "Desktop Entry":
                in_desktop_entry = True
                found_desktop_entry = True
            elif in_desktop_entry:
                # Stop once we leave [Desktop Entry] (e.g. [Desktop Action ...])
                break
            else:
                in_desktop_entry = False
            continue

        if not in_desktop_entry or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key not in fields:
            fields[key] = value

    if not found_desktop_entry:
        return None

    entry_type = fields.get("Type", "").strip()
    if entry_type != "Application":
        return None

    if not include_hidden:
        if _parse_bool(fields.get("NoDisplay", "")) or _parse_bool(fields.get("Hidden", "")):
            return None

    name = fields.get("Name", "").strip()
    if not name:
        # Fallback to any localized Name[...] key if base Name is missing
        for k, v in fields.items():
            if k.startswith("Name[") and v.strip():
                name = v.strip()
                break

    exec_line = fields.get("Exec", "").strip()
    if not name or not exec_line:
        return None

    resolved_id = desktop_id or file_path.name
    exec_name = extract_exec_binary(exec_line)
    if not exec_name:
        return None

    if resolved_id.lower() in SELF_APP_IDS or exec_name.lower() in SELF_EXEC_NAMES:
        return None

    icon_name = fields.get("Icon", "").strip()
    wm_class = fields.get("StartupWMClass", "").strip()
    raw_cats = fields.get("Categories", "")
    categories = tuple(c.strip() for c in raw_cats.split(";") if c.strip())

    return DesktopAppEntry(
        desktop_id=resolved_id,
        desktop_path=file_path,
        name=name,
        exec_line=exec_line,
        exec_name=exec_name,
        icon_name=icon_name,
        categories=categories,
        wm_class=wm_class,
        is_social_hint=_is_social_app(resolved_id, name, exec_name, categories),
    )


def _iter_desktop_files(base_dir: Path) -> Iterable[tuple[str, Path]]:
    if not base_dir.is_dir():
        return
    try:
        for root, _, filenames in os.walk(base_dir, followlinks=True):
            root_path = Path(root)
            for fname in sorted(filenames):
                if not fname.endswith(".desktop"):
                    continue
                full_path = root_path / fname
                rel = full_path.relative_to(base_dir)
                # XDG spec: nested subdirectories form hyphenated desktop IDs
                desktop_id = "-".join(rel.parts)
                yield desktop_id, full_path
    except OSError:
        return


def discover_installed_apps(
    search_dirs: Sequence[Path | str] | None = None,
    *,
    include_hidden: bool = False,
) -> list[DesktopAppEntry]:
    """Enumerate installed Linux GUI applications from XDG ``.desktop`` directories."""
    dirs = (
        [Path(d).expanduser() for d in search_dirs]
        if search_dirs is not None
        else default_application_dirs()
    )

    entries_by_id: dict[str, DesktopAppEntry] = {}
    for app_dir in dirs:
        for desktop_id, file_path in _iter_desktop_files(app_dir):
            if desktop_id in entries_by_id:
                continue
            parsed = parse_desktop_file(
                file_path,
                desktop_id=desktop_id,
                include_hidden=include_hidden,
            )
            if parsed is not None:
                entries_by_id[desktop_id] = parsed

    entries = list(entries_by_id.values())
    entries.sort(key=lambda item: (not item.is_social_hint, item.name.lower(), item.desktop_id.lower()))
    return entries


def get_installed_blocked_apps(
    search_dirs: Sequence[Path | str] | None = None,
    *,
    include_hidden: bool = False,
    fallback_to_presets: bool = True,
) -> list[BlockedApp]:
    """Return discovered GUI apps as ``BlockedApp`` models for selection UI."""
    entries = discover_installed_apps(search_dirs=search_dirs, include_hidden=include_hidden)
    if entries:
        return [entry.to_blocked_app() for entry in entries]
    if fallback_to_presets:
        return list(DEFAULT_LINUX_SOCIAL_APPS)
    return []
