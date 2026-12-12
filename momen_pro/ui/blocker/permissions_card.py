"""Linux enforcement & systemd user service status card."""

from __future__ import annotations

import os
import shutil
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.blocker.daemon import (
    SystemdServiceStatus,
    default_overlay_socket_path,
    get_systemd_service_status,
    install_systemd_service,
    uninstall_systemd_service,
)
from momen_pro.blocker.hosts_blocker import HostsBlocker


class PermissionsSetupCard(Gtk.Box):
    """Displays Linux systemd user service, /proc, /etc/hosts elevation, and IPC status."""

    def __init__(
        self,
        *,
        hosts_blocker: HostsBlocker | None = None,
        on_feedback: Callable[[bool, str], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("dark-card")
        self.set_name("permissions-setup-card")

        self.hosts_blocker = hosts_blocker or HostsBlocker()
        self._on_feedback = on_feedback

        # Header
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        header_col.set_hexpand(True)

        kicker = Gtk.Label(label="LINUX ENFORCEMENT")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        header_col.append(kicker)

        self.title_label = Gtk.Label(label="System Services & Privileges")
        self.title_label.add_css_class("mp-section-title")
        self.title_label.set_xalign(0.0)
        header_col.append(self.title_label)
        header_row.append(header_col)

        self.refresh_btn = Gtk.Button(label="↻ Refresh")
        self.refresh_btn.add_css_class("mp-outline-pill-btn")
        self.refresh_btn.set_name("refresh-permissions-btn")
        self.refresh_btn.connect("clicked", lambda _b: self.refresh())
        header_row.append(self.refresh_btn)
        self.append(header_row)

        self.rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.append(self.rows_box)

        # Row 1: systemd --user guard daemon
        self._systemd_badge, self._systemd_btn = self._add_row(
            icon_name="system-run-symbolic",
            title="Background Guard Daemon (systemd --user)",
            description="Runs Prayer Guard continuously across sessions (~/.config/systemd/user/).",
            action_label="Install & Start",
            action_name="install-systemd-btn",
            on_action=self._on_toggle_systemd,
        )

        # Row 2: User-space /proc process blocker
        self._proc_badge, _ = self._add_row(
            icon_name="utilities-system-monitor-symbolic",
            title="User-Space App Blocker (/proc)",
            description="Pauses or closes your selected desktop apps during prayer without root.",
            action_label=None,
            action_name=None,
            on_action=None,
        )

        # Row 3: /etc/hosts & pkexec elevation
        self._hosts_badge, self._hosts_btn = self._add_row(
            icon_name="network-workgroup-symbolic",
            title="Website Blocker (/etc/hosts + pkexec)",
            description="Manages # BEGIN MOMEN-PRO entries in /etc/hosts via PolicyKit elevation.",
            action_label="Prepare Helper",
            action_name="prepare-hosts-helper-btn",
            on_action=self._on_prepare_hosts_helper,
        )

        # Row 4: Overlay IPC & Desktop Notifications
        self._ipc_badge, _ = self._add_row(
            icon_name="alarm-symbolic",
            title="Prayer Overlay IPC & Notifications",
            description="Connects background guard ticks to the full-screen Prayer Overlay.",
            action_label=None,
            action_name=None,
            on_action=None,
        )

        self._last_systemd_status: SystemdServiceStatus | None = None
        self.refresh()

    def _add_row(
        self,
        *,
        icon_name: str,
        title: str,
        description: str,
        action_label: str | None,
        action_name: str | None,
        on_action: Callable[[], None] | None,
    ) -> tuple[Gtk.Label, Gtk.Button | None]:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("mp-subrow")
        row.set_valign(Gtk.Align.CENTER)

        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(18)
        row.append(icon)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        body.set_hexpand(True)
        lbl = Gtk.Label(label=title)
        lbl.add_css_class("mp-card-title")
        lbl.set_xalign(0.0)
        lbl.set_wrap(True)
        body.append(lbl)

        desc = Gtk.Label(label=description)
        desc.add_css_class("mp-muted-caption")
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        body.append(desc)
        row.append(body)

        badge = Gtk.Label(label="Checking…")
        badge.add_css_class("mp-status-pill-open")
        badge.set_valign(Gtk.Align.CENTER)
        row.append(badge)

        btn: Gtk.Button | None = None
        if action_label and on_action is not None:
            btn = Gtk.Button(label=action_label)
            btn.add_css_class("mp-gold-small-btn")
            btn.set_valign(Gtk.Align.CENTER)
            if action_name:
                btn.set_name(action_name)
            btn.connect("clicked", lambda _b: on_action())
            row.append(btn)

        self.rows_box.append(row)
        return badge, btn

    def _set_badge(self, badge: Gtk.Label, text: str, *, ok: bool, warn: bool = False) -> None:
        for cls in ("status-badge-success", "status-badge-gold", "mp-status-pill-open"):
            badge.remove_css_class(cls)
        badge.set_text(text)
        if ok:
            badge.add_css_class("status-badge-success")
        elif warn:
            badge.add_css_class("status-badge-gold")
        else:
            badge.add_css_class("mp-status-pill-open")

    def refresh(self) -> None:
        """Probe systemd user unit, /proc access, /etc/hosts elevation, and IPC."""
        ready_count = 0

        # 1. systemd --user
        sd = get_systemd_service_status()
        self._last_systemd_status = sd
        if sd.active:
            self._set_badge(self._systemd_badge, "✓ Active", ok=True)
            ready_count += 1
            if self._systemd_btn is not None:
                self._systemd_btn.set_label("Uninstall")
        elif sd.installed:
            self._set_badge(self._systemd_badge, "Installed", ok=False, warn=True)
            ready_count += 1
            if self._systemd_btn is not None:
                self._systemd_btn.set_label("Enable & Start")
        else:
            self._set_badge(self._systemd_badge, "Not Installed", ok=False)
            if self._systemd_btn is not None:
                self._systemd_btn.set_label("Install Unit")

        # 2. /proc access
        proc_ok = os.access("/proc", os.R_OK)
        if proc_ok:
            self._set_badge(self._proc_badge, "✓ Ready", ok=True)
            ready_count += 1
        else:
            self._set_badge(self._proc_badge, "Unavailable", ok=False)

        # 3. /etc/hosts + pkexec
        needs_root = self.hosts_blocker.needs_root_for_write()
        has_pkexec = shutil.which("pkexec") is not None
        if not needs_root:
            self._set_badge(self._hosts_badge, "✓ Writable", ok=True)
            ready_count += 1
        elif has_pkexec:
            self._set_badge(self._hosts_badge, "✓ pkexec Ready", ok=True)
            ready_count += 1
        else:
            self._set_badge(self._hosts_badge, "Needs pkexec", ok=False, warn=True)

        # 4. Overlay IPC
        sock_path = default_overlay_socket_path()
        if sock_path.exists():
            self._set_badge(self._ipc_badge, "✓ Listening", ok=True)
            ready_count += 1
        else:
            self._set_badge(self._ipc_badge, "In-App Ready", ok=False, warn=True)
            ready_count += 1

        self.title_label.set_text(f"System Services & Privileges ({ready_count}/4)")

    def _on_toggle_systemd(self) -> None:
        sd = self._last_systemd_status or get_systemd_service_status()
        if sd.active:
            removed = uninstall_systemd_service(disable=True)
            msg = (
                "Stopped and removed systemd user service."
                if removed
                else "No systemd user service file to remove."
            )
            if self._on_feedback is not None:
                self._on_feedback(True, msg)
        else:
            res = install_systemd_service(enable=True, start=True)
            if res.systemctl_error:
                msg = (
                    f"Unit written to {res.service_path} (systemctl: {res.systemctl_error})"
                )
                if self._on_feedback is not None:
                    self._on_feedback(False, msg)
            else:
                if self._on_feedback is not None:
                    self._on_feedback(
                        True, f"Installed & started {res.service_path.name}."
                    )
        self.refresh()

    def _on_prepare_hosts_helper(self) -> None:
        helper_path = self.hosts_blocker.ensure_helper_script()
        if self._on_feedback is not None:
            self._on_feedback(
                True,
                f"Prepared pkexec hosts helper at {helper_path}.",
            )
        self.refresh()
