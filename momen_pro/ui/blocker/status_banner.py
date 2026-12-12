"""Prayer Guard live status banner card."""

from __future__ import annotations

from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.models import ActivePrayerWindow


class GuardStatusBanner(Gtk.Box):
    """Top status banner on Prayer Guard showing armed/paused/window/lock state."""

    def __init__(
        self,
        *,
        on_toggle_enabled: Callable[[bool], None] | None = None,
        on_preview_overlay: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("dark-card-elevated")
        self.add_css_class("mp-status-banner")
        self.set_name("guard-status-banner")

        self._on_toggle_enabled = on_toggle_enabled
        self._on_preview_overlay = on_preview_overlay
        self._updating_switch = False

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        top_row.set_valign(Gtk.Align.CENTER)

        self.icon = Gtk.Image.new_from_icon_name("security-high-symbolic")
        self.icon.set_pixel_size(22)
        top_row.append(self.icon)

        badges_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        badges_box.set_hexpand(True)

        self.badge_label = Gtk.Label(label="ARMED")
        self.badge_label.add_css_class("status-badge-success")
        badges_box.append(self.badge_label)

        self.anti_uninstall_tag = Gtk.Label(label="✓ Anti-Uninstall")
        self.anti_uninstall_tag.add_css_class("gold-pill")
        self.anti_uninstall_tag.set_visible(False)
        badges_box.append(self.anti_uninstall_tag)
        top_row.append(badges_box)

        self.enable_switch = Gtk.Switch()
        self.enable_switch.set_name("guard-enabled-switch")
        self.enable_switch.set_valign(Gtk.Align.CENTER)
        self.enable_switch.connect("state-set", self._handle_switch_state_set)
        top_row.append(self.enable_switch)
        self.append(top_row)

        self.title_label = Gtk.Label(label="Protection Ready")
        self.title_label.add_css_class("mp-banner-title")
        self.title_label.set_xalign(0.0)
        self.title_label.set_wrap(True)
        self.append(self.title_label)

        self.subtitle_label = Gtk.Label(label="")
        self.subtitle_label.add_css_class("mp-muted-caption")
        self.subtitle_label.set_xalign(0.0)
        self.subtitle_label.set_wrap(True)
        self.append(self.subtitle_label)

        self.install_pass_label = Gtk.Label(label="")
        self.install_pass_label.add_css_class("mp-gold-caption")
        self.install_pass_label.set_xalign(0.0)
        self.install_pass_label.set_visible(False)
        self.append(self.install_pass_label)

        if on_preview_overlay is not None:
            actions_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.preview_btn = Gtk.Button(label="Preview Prayer Overlay")
            self.preview_btn.add_css_class("mp-outline-pill-btn")
            self.preview_btn.set_name("preview-overlay-btn")
            self.preview_btn.connect("clicked", lambda _b: self._on_preview_overlay())
            actions_row.append(self.preview_btn)
            self.append(actions_row)

    def _handle_switch_state_set(self, _sw: Gtk.Switch, state: bool) -> bool:
        if self._updating_switch:
            return False
        if self._on_toggle_enabled is not None:
            self._on_toggle_enabled(bool(state))
        return True

    def update(
        self,
        *,
        enabled: bool,
        active_window: ActivePrayerWindow | None,
        is_locked_for_day: bool,
        missed_prayer_labels: Sequence[str],
        blocked_apps_count: int,
        blocked_sites_count: int = 0,
        temporary_bypass_remaining_min: int = 0,
        install_pass_remaining_min: int = 0,
        anti_uninstall_enabled: bool = False,
        curfew_active: bool = False,
        curfew_remaining_minutes: int = 0,
        curfew_end_label: str = "Fajr",
        curfew_enabled: bool = False,
        adult_shield_locked: bool = False,
    ) -> None:
        self._updating_switch = True
        self.enable_switch.set_active(enabled)
        self.enable_switch.set_state(enabled)
        self._updating_switch = False

        self.anti_uninstall_tag.set_visible(bool(enabled and anti_uninstall_enabled))

        if install_pass_remaining_min > 0:
            self.install_pass_label.set_text(
                f"New App Install Pass active ({install_pass_remaining_min}m remaining)"
            )
            self.install_pass_label.set_visible(True)
        else:
            self.install_pass_label.set_visible(False)

        for cls in ("mp-banner-gold", "mp-banner-alert", "mp-banner-muted"):
            self.remove_css_class(cls)
        for cls in (
            "status-badge-success",
            "status-badge-gold",
            "mp-status-pill-open",
            "mp-badge-alert",
        ):
            self.badge_label.remove_css_class(cls)

        target_desc = (
            f"{blocked_apps_count} app{'s' if blocked_apps_count == 1 else 's'} · "
            f"{blocked_sites_count} site{'s' if blocked_sites_count == 1 else 's'}"
        )

        if not enabled:
            self.add_css_class("mp-banner-muted")
            self.badge_label.set_text("PAUSED")
            self.badge_label.add_css_class("mp-status-pill-open")
            self.icon.set_from_icon_name("security-low-symbolic")
            self.title_label.set_text("Prayer Blocker Paused")
            self.subtitle_label.set_text(
                "Enable Prayer Guard to pause distracting apps and sites during salah windows."
            )
        elif temporary_bypass_remaining_min > 0:
            self.add_css_class("mp-banner-gold")
            self.badge_label.set_text("BYPASS")
            self.badge_label.add_css_class("status-badge-gold")
            self.icon.set_from_icon_name("changes-allow-symbolic")
            self.title_label.set_text(
                f"Emergency Bypass Active ({temporary_bypass_remaining_min}m left)"
            )
            self.subtitle_label.set_text(
                "Friend-verified temporary access is active. Guard resumes automatically."
            )
        elif is_locked_for_day:
            self.add_css_class("mp-banner-alert")
            self.badge_label.set_text("LOCKED")
            self.badge_label.add_css_class("mp-badge-alert")
            self.icon.set_from_icon_name("dialog-warning-symbolic")
            missed = ", ".join(missed_prayer_labels) or "Prayer"
            self.title_label.set_text("Whole-Day Lock Active")
            self.subtitle_label.set_text(
                f"Missed {missed} today. {target_desc} remain locked until midnight."
            )
        elif active_window is not None:
            self.add_css_class("mp-banner-gold")
            self.badge_label.set_text("PRAYER WINDOW")
            self.badge_label.add_css_class("status-badge-gold")
            self.icon.set_from_icon_name("alarm-symbolic")
            self.title_label.set_text(f"It's {active_window.prayer_label} Time")
            self.subtitle_label.set_text(
                f"{active_window.remaining_minutes}m left in your prayer window — {target_desc} locked."
            )
        elif curfew_active:
            self.add_css_class("mp-banner-alert")
            self.badge_label.set_text("NIGHT CURFEW")
            self.badge_label.add_css_class("mp-badge-alert")
            self.icon.set_from_icon_name("weather-clear-night-symbolic")
            hrs, mins = divmod(max(1, curfew_remaining_minutes), 60)
            rem = f"{hrs}h {mins}m" if hrs else f"{mins}m"
            self.title_label.set_text(f"Night Curfew Active until {curfew_end_label}")
            self.subtitle_label.set_text(
                f"Browsers & guarded apps are paused ({rem} remaining until Fajr)."
            )
        else:
            self.badge_label.set_text("ARMED · STANDBY")
            self.badge_label.add_css_class("status-badge-success")
            self.icon.set_from_icon_name("security-high-symbolic")
            self.title_label.set_text("Protection Ready (Outside Prayer / Curfew Window)")
            curfew_state = "Curfew: ON" if curfew_enabled else "Curfew: OFF"
            shield_state = "Adult Shield: ARMED" if adult_shield_locked else "Adult Shield: OFF"
            self.subtitle_label.set_text(
                f"{target_desc} · {curfew_state} · {shield_state}. Blocks automatically at next prayer or curfew."
            )
