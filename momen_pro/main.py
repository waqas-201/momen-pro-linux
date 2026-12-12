"""Adw.Application entry point and CLI launcher for Momen Pro on Linux."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio

from momen_pro import APP_ID, APP_NAME, __version__
from momen_pro.blocker.daemon import get_systemd_service_status
from momen_pro.core.storage import Storage, get_storage
from momen_pro.theme import apply_theme, load_css, load_custom_fonts
from momen_pro.ui.shell import MomenWindow, ensure_shell_css


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for ``momen-pro``."""
    parser = argparse.ArgumentParser(
        prog="momen-pro",
        description=f"{APP_NAME} — Spiritual Companion & Prayer Blocker for Linux",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    parser.add_argument(
        "--overlay",
        action="store_true",
        help="Launch directly into the full-screen Prayer Overlay",
    )
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start in background with Guard daemon & IPC active without showing the window",
    )
    parser.add_argument(
        "--reset-onboarding",
        action="store_true",
        help="Reset saved onboarding progress and start from the Splash/Flow",
    )
    parser.add_argument(
        "--check-daemon",
        action="store_true",
        help="Check systemd user service status for momen-pro-blocker.service and exit",
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Run headless background Prayer Blocker daemon",
    )
    return parser


def check_daemon_status(*, as_json: bool = False) -> dict[str, object]:
    """Inspect systemd user daemon status and return a serializable dict."""
    sd = get_systemd_service_status()
    info: dict[str, object] = {
        "service_name": sd.service_path.name,
        "service_path": str(sd.service_path),
        "installed": sd.installed,
        "enabled": sd.enabled,
        "active": sd.active,
        "systemctl_available": sd.systemctl_available,
    }
    if as_json:
        print(json.dumps(info, indent=2))
    else:
        state = "active" if sd.active else ("installed" if sd.installed else "not-installed")
        print(
            f"{sd.service_path.name}: {state} "
            f"(enabled={sd.enabled}, systemctl={sd.systemctl_available}, path={sd.service_path})"
        )
    return info


class MomenApplication(Adw.Application):
    """libadwaita Application managing MomenWindow, theme CSS, and background daemon."""

    def __init__(
        self,
        *,
        storage: Storage | None = None,
        start_minimized: bool = False,
        start_overlay: bool = False,
        application_id: str = APP_ID,
        flags: Gio.ApplicationFlags = Gio.ApplicationFlags.DEFAULT_FLAGS,
        start_daemon: bool = True,
        start_ipc: bool = True,
    ) -> None:
        super().__init__(application_id=application_id, flags=flags)
        self.storage = storage or get_storage()
        self.start_minimized = bool(start_minimized)
        self.start_overlay = bool(start_overlay)
        self.start_daemon = bool(start_daemon)
        self.start_ipc = bool(start_ipc)
        self.window: MomenWindow | None = None
        self._held = False

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        load_custom_fonts()
        load_css()
        ensure_shell_css()
        onboarding = self.storage.load_onboarding()
        apply_theme(dark=onboarding.flow_completed)

        quit_action = Gio.SimpleAction.new("quit", None)
        quit_action.connect("activate", lambda _a, _p: self.quit())
        self.add_action(quit_action)
        self.set_accels_for_action("app.quit", ["<Control>q"])

        show_action = Gio.SimpleAction.new("show-window", None)
        show_action.connect("activate", lambda _a, _p: self.present_main_window())
        self.add_action(show_action)

    def do_activate(self) -> None:
        if self.window is None:
            self.window = MomenWindow(
                application=self,
                storage=self.storage,
                start_daemon=self.start_daemon,
                start_ipc=self.start_ipc,
            )

        if self.start_overlay:
            self.start_overlay = False
            self.window.show_prayer_overlay()
            return

        if self.start_minimized:
            self.start_minimized = False
            if not self._held:
                self.hold()
                self._held = True
            return

        self.window.present()

    def present_main_window(self) -> None:
        if self.window is None:
            self.do_activate()
        if self.window is not None:
            self.window.present()


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for ``momen-pro``."""
    parser = build_arg_parser()
    args, _unknown = parser.parse_known_args(list(argv) if argv is not None else None)

    if args.check_daemon:
        check_daemon_status()
        return 0

    if args.daemon:
        from momen_pro.blocker.daemon import main as daemon_main

        return daemon_main([])

    storage = get_storage()
    if args.reset_onboarding:
        storage.reset_onboarding()

    app = MomenApplication(
        storage=storage,
        start_minimized=args.minimized,
        start_overlay=args.overlay,
    )
    return int(app.run([]))


if __name__ == "__main__":
    raise SystemExit(main())
