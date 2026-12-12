"""User-space Linux process blocker scanning ``/proc`` during active prayer windows.

Operates purely in user space (matching only processes owned by the current UID)
so no root privileges are needed to pause or terminate blocked distraction apps.
"""

from __future__ import annotations

import os
import signal
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Sequence

from momen_pro.models import BlockedApp

DEFAULT_PROC_ROOT = Path("/proc")

# Processes that must never be terminated or paused by the blocker.
PROTECTED_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "systemd",
        "init",
        "dbus-daemon",
        "dbus-broker",
        "gnome-shell",
        "kwin_wayland",
        "kwin_x11",
        "sway",
        "hyprland",
        "pipewire",
        "wireplumber",
        "pulseaudio",
        "xorg",
        "xwayland",
        "bash",
        "zsh",
        "fish",
        "sh",
        "dash",
        "momen-pro",
        "momen_pro",
    }
)

_WRAPPER_EXECUTABLES: frozenset[str] = frozenset(
    {
        "python",
        "python3",
        "node",
        "electron",
        "env",
        "sh",
        "bash",
        "flatpak",
        "bwrap",
    }
)


class BlockAction(str, Enum):
    """Signal strategy applied to matched processes."""

    TERMINATE = "terminate"
    PAUSE = "pause"
    RESUME = "resume"


@dataclass(frozen=True)
class ProcessInfo:
    """Snapshot of a user-space process read from ``/proc/<pid>``."""

    pid: int
    uid: int
    comm: str = ""
    exe_name: str = ""
    cmdline: tuple[str, ...] = ()

    @property
    def argv0_name(self) -> str:
        if not self.cmdline:
            return ""
        return Path(self.cmdline[0]).name

    @property
    def display_name(self) -> str:
        return self.exe_name or self.argv0_name or self.comm or str(self.pid)


@dataclass(frozen=True)
class BlockedProcessEvent:
    """Audit event emitted whenever a blocked process is terminated, paused, or resumed."""

    pid: int
    app_id: str
    app_label: str
    process_name: str
    action: BlockAction
    timestamp_ms: int
    success: bool
    error: str | None = None


def _strip_deleted_suffix(name: str) -> str:
    if name.endswith(" (deleted)"):
        return name[: -len(" (deleted)")]
    return name


def _normalize_proc_token(token: str) -> str:
    cleaned = token.strip()
    if cleaned.endswith(".desktop"):
        cleaned = cleaned[:-8]
    if "/" in cleaned:
        cleaned = Path(cleaned).name
    return cleaned.lower()


_EXEC_ALIASES: dict[str, tuple[str, ...]] = {
    "google-chrome-stable": ("chrome", "google-chrome"),
    "google-chrome": ("chrome", "google-chrome-stable"),
    "chromium-browser": ("chromium", "chrome"),
    "chromium": ("chromium-browser", "chrome"),
    "brave-browser": ("brave", "brave-browser-stable"),
    "brave": ("brave-browser",),
    "microsoft-edge-stable": ("msedge", "microsoft-edge"),
    "microsoft-edge": ("msedge",),
    "firefox": ("firefox-bin", "geckomain"),
    "firefox-esr": ("firefox", "firefox-bin"),
    "tor-browser": ("firefox.real", "tor"),
    "telegram-desktop": ("telegram",),
}


def _candidate_targets(app: BlockedApp) -> list[str]:
    targets: list[str] = []

    def _add(tok: str) -> None:
        if tok and tok not in targets:
            targets.append(tok)

    for raw in (app.exec_name, app.app_id):
        norm = _normalize_proc_token(raw)
        if not norm:
            continue
        _add(norm)
        for alias in _EXEC_ALIASES.get(norm, ()):
            _add(alias)
        for suffix in ("-stable", "-beta", "-dev"):
            if norm.endswith(suffix):
                stripped = norm[: -len(suffix)]
                _add(stripped)
                for alias in _EXEC_ALIASES.get(stripped, ()):
                    _add(alias)
        # Also include reverse-DNS leaf (e.g. com.discordapp.Discord -> discord)
        if "." in norm:
            leaf = norm.rsplit(".", 1)[-1]
            _add(leaf)
        # Handle snap desktop naming (e.g. firefox_firefox -> firefox)
        if "_" in norm:
            for part in norm.split("_"):
                _add(part)
    return targets


def _matches_target(proc: ProcessInfo, target: str) -> bool:
    if not target or target in PROTECTED_PROCESS_NAMES:
        return False

    exe_lower = proc.exe_name.lower()
    comm_lower = proc.comm.lower()
    argv0_lower = proc.argv0_name.lower()

    if exe_lower == target or argv0_lower == target:
        return True

    # Linux /proc/<pid>/comm is truncated to 15 bytes.
    if comm_lower:
        if comm_lower == target:
            return True
        if len(target) > 15 and comm_lower == target[:15]:
            return True

    # For wrapper runtimes (electron/python/env), inspect cmdline arguments.
    if exe_lower in _WRAPPER_EXECUTABLES or argv0_lower in _WRAPPER_EXECUTABLES:
        for arg in proc.cmdline[1:]:
            if not arg or arg.startswith("-"):
                continue
            arg_base = _normalize_proc_token(arg)
            if arg_base == target:
                return True
            if target in arg.lower().split("/"):
                return True

    return False


def match_process_to_app(
    proc: ProcessInfo,
    blocked_apps: Sequence[BlockedApp],
) -> BlockedApp | None:
    """Return the first ``BlockedApp`` matching *proc*, or None."""
    proc_names = {
        proc.exe_name.lower(),
        proc.comm.lower(),
        proc.argv0_name.lower(),
    }
    if proc_names & PROTECTED_PROCESS_NAMES:
        return None
    if any("momen_pro" in part or "momen-pro" in part for part in proc.cmdline):
        return None

    for app in blocked_apps:
        for target in _candidate_targets(app):
            if _matches_target(proc, target):
                return app
    return None


def scan_user_processes(
    *,
    proc_root: Path | str = DEFAULT_PROC_ROOT,
    uid: int | None = None,
    exclude_pids: set[int] | None = None,
) -> list[ProcessInfo]:
    """Scan ``proc_root`` for processes belonging to *uid* (defaults to ``os.getuid()``)."""
    root = Path(proc_root)
    if not root.is_dir():
        return []

    target_uid = os.getuid() if uid is None else uid
    skip_pids = {0, 1, os.getpid(), os.getppid()}
    if exclude_pids:
        skip_pids.update(exclude_pids)

    processes: list[ProcessInfo] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return []

    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in skip_pids:
            continue

        try:
            stat_info = entry.stat()
        except OSError:
            continue

        if target_uid is not None and stat_info.st_uid != target_uid:
            continue

        comm = ""
        try:
            comm = (entry / "comm").read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            pass

        exe_name = ""
        try:
            exe_target = os.readlink(entry / "exe")
            exe_name = _strip_deleted_suffix(Path(exe_target).name)
        except OSError:
            pass

        cmdline: tuple[str, ...] = ()
        try:
            raw_cmd = (entry / "cmdline").read_bytes()
            if raw_cmd:
                parts = [
                    p.decode("utf-8", errors="replace")
                    for p in raw_cmd.split(b"\x00")
                    if p
                ]
                cmdline = tuple(parts)
        except OSError:
            pass

        if not (comm or exe_name or cmdline):
            continue

        processes.append(
            ProcessInfo(
                pid=pid,
                uid=stat_info.st_uid,
                comm=comm,
                exe_name=exe_name,
                cmdline=cmdline,
            )
        )

    return processes


class ProcessBlocker:
    """User-space Linux process blocker that scans ``/proc`` and enforces blocks."""

    def __init__(
        self,
        *,
        proc_root: Path | str = DEFAULT_PROC_ROOT,
        uid: int | None = None,
        action: BlockAction = BlockAction.TERMINATE,
        signal_fn: Callable[[int, int], None] | None = None,
    ) -> None:
        self.proc_root = Path(proc_root)
        self.uid = os.getuid() if uid is None else uid
        self.action = action
        self._signal_fn = signal_fn or os.kill
        self._paused_pids: dict[int, BlockedApp] = {}
        self.events: list[BlockedProcessEvent] = []

    @property
    def paused_pids(self) -> dict[int, BlockedApp]:
        return dict(self._paused_pids)

    def scan_matching_processes(
        self,
        blocked_apps: Sequence[BlockedApp],
    ) -> list[tuple[ProcessInfo, BlockedApp]]:
        """Return ``(ProcessInfo, BlockedApp)`` pairs currently running for blocked apps."""
        if not blocked_apps:
            return []
        matches: list[tuple[ProcessInfo, BlockedApp]] = []
        for proc in scan_user_processes(proc_root=self.proc_root, uid=self.uid):
            matched_app = match_process_to_app(proc, blocked_apps)
            if matched_app is not None:
                matches.append((proc, matched_app))
        return matches

    def enforce(
        self,
        blocked_apps: Sequence[BlockedApp],
        *,
        active: bool = True,
        action: BlockAction | None = None,
    ) -> list[BlockedProcessEvent]:
        """Enforce process blocking when *active* is True, or resume paused apps when False."""
        if not active:
            return self.resume_paused()

        chosen_action = action or self.action
        if chosen_action == BlockAction.RESUME:
            return self.resume_paused()

        sig = signal.SIGSTOP if chosen_action == BlockAction.PAUSE else signal.SIGTERM
        emitted: list[BlockedProcessEvent] = []
        now_ms = int(time.time() * 1000)

        for proc, app in self.scan_matching_processes(blocked_apps):
            if chosen_action == BlockAction.PAUSE and proc.pid in self._paused_pids:
                continue
            success = True
            err_msg: str | None = None
            try:
                self._signal_fn(proc.pid, sig)
                if chosen_action == BlockAction.PAUSE:
                    self._paused_pids[proc.pid] = app
            except ProcessLookupError:
                success = False
                err_msg = "Process already exited"
            except OSError as exc:
                success = False
                err_msg = str(exc)

            event = BlockedProcessEvent(
                pid=proc.pid,
                app_id=app.app_id,
                app_label=app.label,
                process_name=proc.display_name,
                action=chosen_action,
                timestamp_ms=now_ms,
                success=success,
                error=err_msg,
            )
            emitted.append(event)
            self.events.append(event)

        return emitted

    def resume_paused(self) -> list[BlockedProcessEvent]:
        """Send ``SIGCONT`` to any processes previously paused with ``SIGSTOP``."""
        if not self._paused_pids:
            return []

        emitted: list[BlockedProcessEvent] = []
        now_ms = int(time.time() * 1000)
        for pid, app in list(self._paused_pids.items()):
            success = True
            err_msg: str | None = None
            try:
                self._signal_fn(pid, signal.SIGCONT)
            except ProcessLookupError:
                success = False
                err_msg = "Process no longer exists"
            except OSError as exc:
                success = False
                err_msg = str(exc)
            finally:
                self._paused_pids.pop(pid, None)

            event = BlockedProcessEvent(
                pid=pid,
                app_id=app.app_id,
                app_label=app.label,
                process_name=app.exec_name or app.label,
                action=BlockAction.RESUME,
                timestamp_ms=now_ms,
                success=success,
                error=err_msg,
            )
            emitted.append(event)
            self.events.append(event)

        return emitted
