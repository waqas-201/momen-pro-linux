"""Irreversible Adult Content & Anti-VPN Shield card."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from momen_pro.blocker.adult_shield import (
    AdultShieldSystemStatus,
    inspect_system_shield,
)
from momen_pro.models import AdultShieldConfig


class AdultShieldCard(Gtk.Box):
    """Permanently arms Adult DNS, DoH-disable browser policies, /etc/hosts, and VPN blocks."""

    def __init__(
        self,
        *,
        on_enable_permanently: Callable[[], None] | None = None,
        on_apply_system_shield: Callable[[], None] | None = None,
        status_inspector: Callable[[], AdultShieldSystemStatus] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("dark-card")
        self.set_name("adult-shield-card")

        self._on_enable_permanently = on_enable_permanently
        self._on_apply_system_shield = on_apply_system_shield
        self._inspect = status_inspector or inspect_system_shield
        self._locked = False

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        header_col.set_hexpand(True)

        kicker = Gtk.Label(label="IRREVERSIBLE ADULT & ANTI-VPN SHIELD")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        header_col.append(kicker)

        self.title_label = Gtk.Label(label="Permanent Adult Site & VPN Block")
        self.title_label.add_css_class("mp-section-title")
        self.title_label.set_xalign(0.0)
        self.title_label.set_wrap(True)
        header_col.append(self.title_label)
        header_row.append(header_col)

        self.state_badge = Gtk.Label(label="OFF")
        self.state_badge.add_css_class("mp-status-pill-open")
        self.state_badge.set_name("adult-shield-badge")
        self.state_badge.set_valign(Gtk.Align.CENTER)
        header_row.append(self.state_badge)
        self.append(header_row)

        self.warning_label = Gtk.Label(
            label=(
                "Once enabled, this shield CANNOT be turned off in Momen Pro. It permanently "
                "blocks adult & DoH domains in /etc/hosts, disables browser DNS-over-HTTPS "
                "(Firefox/Chrome/Brave), enforces CleanBrowsing/Cloudflare Family DNS, kills VPN "
                "apps 24/7, and installs nftables firewall rules against DNS/VPN bypasses."
            )
        )
        self.warning_label.add_css_class("mp-muted-caption")
        self.warning_label.set_xalign(0.0)
        self.warning_label.set_wrap(True)
        self.append(self.warning_label)

        self.system_status_label = Gtk.Label(label="")
        self.system_status_label.add_css_class("mp-gold-caption")
        self.system_status_label.set_xalign(0.0)
        self.system_status_label.set_wrap(True)
        self.system_status_label.set_name("adult-shield-system-status")
        self.append(self.system_status_label)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.enable_btn = Gtk.Button(label="Enable Adult Shield Permanently")
        self.enable_btn.add_css_class("cta-button-gold")
        self.enable_btn.set_hexpand(True)
        self.enable_btn.set_name("enable-adult-shield-btn")
        self.enable_btn.connect("clicked", lambda _b: self._prompt_confirm())
        btn_row.append(self.enable_btn)

        self.reapply_btn = Gtk.Button(label="Apply / Re-apply System Shield (pkexec)")
        self.reapply_btn.add_css_class("mp-outline-pill-btn")
        self.reapply_btn.set_hexpand(True)
        self.reapply_btn.set_name("apply-adult-shield-btn")
        self.reapply_btn.set_visible(False)
        self.reapply_btn.connect(
            "clicked",
            lambda _b: self._on_apply_system_shield()
            if self._on_apply_system_shield
            else None,
        )
        btn_row.append(self.reapply_btn)
        self.append(btn_row)

    def _prompt_confirm(self) -> None:
        if self._locked:
            return
        root = self.get_root()
        if isinstance(root, Gtk.Window):
            dialog = Adw.AlertDialog(
                heading="Enable Irreversible Adult Shield?",
                body=(
                    "This action is permanent and cannot be undone inside Momen Pro.\n\n"
                    "It will permanently lock adult content filtering, force Family DNS, "
                    "disable browser DNS-over-HTTPS, block VPN apps/tunnels, and prompt "
                    "for your administrator password (pkexec) to install system-wide rules."
                ),
            )
            dialog.add_response("cancel", "Cancel")
            dialog.add_response("lock", "Yes, Lock Permanently")
            dialog.set_response_appearance("lock", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.set_default_response("cancel")
            dialog.set_close_response("cancel")

            def _on_choice(dlg: Adw.AlertDialog, res: Gio.AsyncResult) -> None:
                try:
                    choice = dlg.choose_finish(res)
                except Exception:
                    return
                if choice == "lock":
                    self.confirm_and_enable()

            dialog.choose(root, None, _on_choice)
        else:
            self.confirm_and_enable()

    def confirm_and_enable(self) -> None:
        """Directly confirm and arm the irreversible shield (used by dialog & tests)."""
        if self._locked:
            return
        if self._on_enable_permanently is not None:
            self._on_enable_permanently()

    def update(self, *, adult_shield: AdultShieldConfig) -> None:
        self._locked = bool(adult_shield.locked)
        for cls in ("mp-status-pill-open", "status-badge-success", "status-badge-gold"):
            self.state_badge.remove_css_class(cls)

        sys_status = self._inspect()
        active_layers = []
        if sys_status.hosts_active:
            active_layers.append("/etc/hosts")
        if sys_status.firefox_policy_active or sys_status.chrome_policy_active:
            active_layers.append("Browser DoH-off")
        if sys_status.dns_dropin_active:
            active_layers.append("Family DNS")
        if sys_status.nftables_active:
            active_layers.append("nftables Anti-VPN")

        if self._locked:
            self.state_badge.set_text("PERMANENTLY ARMED")
            self.state_badge.add_css_class("status-badge-success")
            self.enable_btn.set_visible(False)
            self.reapply_btn.set_visible(True)
            locked_when = ""
            if adult_shield.locked_at_ms:
                dt = datetime.fromtimestamp(adult_shield.locked_at_ms / 1000.0)
                locked_when = f" since {dt.strftime('%Y-%m-%d %H:%M')}"
            layers_txt = ", ".join(active_layers) if active_layers else "User-space VPN guard active (click Apply for root OS rules)"
            self.system_status_label.set_text(
                f"Irreversibly locked{locked_when}. OS layers: {layers_txt}."
            )
        else:
            self.state_badge.set_text("OFF")
            self.state_badge.add_css_class("mp-status-pill-open")
            self.enable_btn.set_visible(True)
            self.reapply_btn.set_visible(False)
            self.system_status_label.set_text(
                "Not yet locked. Click below to permanently enable Adult & Anti-VPN protection."
            )
