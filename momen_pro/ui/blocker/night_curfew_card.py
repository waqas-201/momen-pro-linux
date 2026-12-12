"""Night Curfew card: block browsers and selected apps from bedtime (default 11 PM) until Fajr."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.models import NightCurfewConfig

_CURFEW_START_PRESETS: tuple[tuple[int, int, str], ...] = (
    (22, 0, "10:00 PM"),
    (22, 30, "10:30 PM"),
    (23, 0, "11:00 PM"),
    (23, 30, "11:30 PM"),
    (0, 0, "12:00 AM"),
)


class NightCurfewCard(Gtk.Box):
    """Configures overnight browser & app curfew (default 11:00 PM -> Fajr)."""

    def __init__(
        self,
        *,
        on_toggle_enabled: Callable[[bool], None] | None = None,
        on_change_start_time: Callable[[int, int], None] | None = None,
        on_toggle_block_browsers: Callable[[bool], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("dark-card")
        self.set_name("night-curfew-card")

        self._on_toggle_enabled = on_toggle_enabled
        self._on_change_start_time = on_change_start_time
        self._on_toggle_block_browsers = on_toggle_block_browsers
        self._updating = False

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        header_col.set_hexpand(True)

        kicker = Gtk.Label(label="NIGHT CURFEW (11 PM → FAJR)")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        header_col.append(kicker)

        self.title_label = Gtk.Label(label="Pause browsers every night until Fajr")
        self.title_label.add_css_class("mp-section-title")
        self.title_label.set_xalign(0.0)
        self.title_label.set_wrap(True)
        header_col.append(self.title_label)
        header_row.append(header_col)

        self.enable_switch = Gtk.Switch()
        self.enable_switch.set_name("night-curfew-switch")
        self.enable_switch.set_valign(Gtk.Align.CENTER)
        self.enable_switch.connect("state-set", self._handle_enable_switch)
        header_row.append(self.enable_switch)
        self.append(header_row)

        self.status_label = Gtk.Label(
            label="Every night from 11:00 PM until Fajr begins, browsers and guarded apps stay locked."
        )
        self.status_label.add_css_class("mp-muted-caption")
        self.status_label.set_xalign(0.0)
        self.status_label.set_wrap(True)
        self.append(self.status_label)

        # Start time presets + Fajr end pill
        time_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._time_buttons: dict[tuple[int, int], Gtk.Button] = {}
        for hour, minute, label in _CURFEW_START_PRESETS:
            btn = Gtk.Button(label=label)
            btn.add_css_class("mp-pill-choice")
            btn.set_name(f"curfew-start-{hour:02d}{minute:02d}")
            btn.connect(
                "clicked",
                lambda _b, h=hour, m=minute: self._emit_start_time(h, m),
            )
            time_row.append(btn)
            self._time_buttons[(hour, minute)] = btn

        self.fajr_end_pill = Gtk.Label(label="Ends at Fajr")
        self.fajr_end_pill.add_css_class("gold-pill")
        self.fajr_end_pill.set_name("curfew-fajr-end-pill")
        time_row.append(self.fajr_end_pill)
        self.append(time_row)

        # Block all web browsers toggle
        browser_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        browser_row.add_css_class("mp-subrow")
        browser_row.set_valign(Gtk.Align.CENTER)

        b_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_col.set_hexpand(True)
        b_title = Gtk.Label(label="Block all web browsers during curfew")
        b_title.add_css_class("mp-card-title")
        b_title.set_xalign(0.0)
        b_col.append(b_title)

        b_desc = Gtk.Label(
            label="Automatically pauses/closes Firefox, Chrome, Chromium, Brave, Edge, Vivaldi, and Tor Browser."
        )
        b_desc.add_css_class("mp-muted-caption")
        b_desc.set_xalign(0.0)
        b_desc.set_wrap(True)
        b_col.append(b_desc)
        browser_row.append(b_col)

        self.browsers_switch = Gtk.Switch()
        self.browsers_switch.set_name("curfew-block-browsers-switch")
        self.browsers_switch.set_valign(Gtk.Align.CENTER)
        self.browsers_switch.connect("state-set", self._handle_browsers_switch)
        browser_row.append(self.browsers_switch)
        self.append(browser_row)

    def _emit_start_time(self, hour: int, minute: int) -> None:
        if self._on_change_start_time is not None:
            self._on_change_start_time(hour, minute)

    def _handle_enable_switch(self, _sw: Gtk.Switch, state: bool) -> bool:
        if self._updating:
            return False
        if self._on_toggle_enabled is not None:
            self._on_toggle_enabled(bool(state))
        return True

    def _handle_browsers_switch(self, _sw: Gtk.Switch, state: bool) -> bool:
        if self._updating:
            return False
        if self._on_toggle_block_browsers is not None:
            self._on_toggle_block_browsers(bool(state))
        return True

    def update(
        self,
        *,
        night_curfew: NightCurfewConfig,
        curfew_active: bool = False,
        curfew_remaining_minutes: int = 0,
        curfew_end_label: str = "Fajr",
    ) -> None:
        self._updating = True
        try:
            self.enable_switch.set_active(night_curfew.enabled)
            self.enable_switch.set_state(night_curfew.enabled)
            self.browsers_switch.set_active(night_curfew.block_browsers)
            self.browsers_switch.set_state(night_curfew.block_browsers)
        finally:
            self._updating = False

        cur_key = (int(night_curfew.start_hour), int(night_curfew.start_minute))
        for key, btn in self._time_buttons.items():
            if key == cur_key:
                btn.add_css_class("mp-pill-choice-active")
            else:
                btn.remove_css_class("mp-pill-choice-active")

        self.fajr_end_pill.set_text(f"→ {curfew_end_label}")

        hour12 = night_curfew.start_hour % 12 or 12
        ampm = "PM" if night_curfew.start_hour >= 12 else "AM"
        start_text = f"{hour12}:{night_curfew.start_minute:02d} {ampm}"

        if curfew_active:
            hrs, mins = divmod(max(1, curfew_remaining_minutes), 60)
            rem_text = f"{hrs}h {mins}m" if hrs else f"{mins}m"
            self.status_label.set_text(
                f"Curfew ACTIVE now ({start_text} → {curfew_end_label}, {rem_text} remaining)."
            )
        elif night_curfew.enabled:
            self.status_label.set_text(
                f"Scheduled nightly from {start_text} until {curfew_end_label}."
            )
        else:
            self.status_label.set_text(
                f"Paused. Enable to lock browsers nightly from {start_text} until {curfew_end_label}."
            )
