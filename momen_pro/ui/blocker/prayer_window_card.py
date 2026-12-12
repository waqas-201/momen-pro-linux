"""Prayer window duration and whole-day missed-prayer lock card."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.models import WINDOW_PRESETS, DailyPrayerWindow, PrayerName


def _format_ms_time(ms: int) -> str:
    dt = datetime.fromtimestamp(ms / 1000.0)
    hour = dt.hour % 12 or 12
    ampm = "PM" if dt.hour >= 12 else "AM"
    return f"{hour}:{dt.minute:02d} {ampm}"


class PrayerWindowCard(Gtk.Box):
    """Configures blocking window minutes (15/30/40/60 or custom) and missed-prayer lock."""

    def __init__(
        self,
        *,
        on_change_window_minutes: Callable[[int], None] | None = None,
        on_toggle_block_on_missed: Callable[[bool], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("dark-card")
        self.set_name("prayer-window-card")

        self._on_change_window_minutes = on_change_window_minutes
        self._on_toggle_block_on_missed = on_toggle_block_on_missed
        self._updating_switch = False

        kicker = Gtk.Label(label="PRAYER WINDOW & MISSED-PRAYER LOCK")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        self.append(kicker)

        self.title_label = Gtk.Label(
            label="Block apps for 30 minutes at prayer start"
        )
        self.title_label.add_css_class("mp-section-title")
        self.title_label.set_xalign(0.0)
        self.title_label.set_wrap(True)
        self.append(self.title_label)

        subtitle = Gtk.Label(
            label=(
                "Once a prayer begins, distracting apps and sites stay locked for your "
                "chosen window until you offer & mark that prayer."
            )
        )
        subtitle.add_css_class("mp-muted-caption")
        subtitle.set_xalign(0.0)
        subtitle.set_wrap(True)
        self.append(subtitle)

        # Presets + custom minute entry
        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._preset_buttons: dict[int, Gtk.Button] = {}
        for preset in WINDOW_PRESETS:
            btn = Gtk.Button(label=f"{preset}m")
            btn.add_css_class("mp-pill-choice")
            btn.set_name(f"window-preset-{preset}")
            btn.connect("clicked", lambda _b, m=preset: self._emit_minutes(m))
            preset_row.append(btn)
            self._preset_buttons[preset] = btn

        custom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        custom_box.add_css_class("mp-custom-minutes-box")
        self.custom_entry = Gtk.Entry()
        self.custom_entry.set_width_chars(4)
        self.custom_entry.set_max_length(3)
        self.custom_entry.set_placeholder_text("Min")
        self.custom_entry.set_name("window-custom-input")
        self.custom_entry.connect("activate", lambda _e: self._apply_custom())
        custom_box.append(self.custom_entry)

        apply_btn = Gtk.Button(label="Set")
        apply_btn.add_css_class("mp-outline-pill-btn")
        apply_btn.set_name("window-custom-apply")
        apply_btn.connect("clicked", lambda _b: self._apply_custom())
        custom_box.append(apply_btn)
        preset_row.append(custom_box)
        self.append(preset_row)

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.add_css_class("mp-divider")
        self.append(sep)

        # Whole-day lock on missed prayer row
        missed_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        missed_row.set_valign(Gtk.Align.CENTER)

        missed_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        missed_text.set_hexpand(True)
        missed_title = Gtk.Label(label="Whole-day lock if a prayer is missed")
        missed_title.add_css_class("mp-card-title")
        missed_title.set_xalign(0.0)
        missed_text.append(missed_title)

        self.missed_desc_label = Gtk.Label(
            label="If any prayer passes its window unoffered, chosen apps remain locked all day."
        )
        self.missed_desc_label.add_css_class("mp-muted-caption")
        self.missed_desc_label.set_xalign(0.0)
        self.missed_desc_label.set_wrap(True)
        missed_text.append(self.missed_desc_label)
        missed_row.append(missed_text)

        self.missed_switch = Gtk.Switch()
        self.missed_switch.set_name("missed-prayer-lock-switch")
        self.missed_switch.set_valign(Gtk.Align.CENTER)
        self.missed_switch.connect("state-set", self._handle_missed_switch)
        missed_row.append(self.missed_switch)
        self.append(missed_row)

        # 5-prayer daily schedule strip
        self.schedule_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.schedule_strip.set_homogeneous(True)
        self.append(self.schedule_strip)

    def _emit_minutes(self, minutes: int) -> None:
        if self._on_change_window_minutes is not None:
            self._on_change_window_minutes(minutes)

    def _apply_custom(self) -> None:
        raw = "".join(ch for ch in self.custom_entry.get_text() if ch.isdigit())
        if not raw:
            return
        parsed = int(raw)
        if 1 <= parsed <= 240:
            self._emit_minutes(parsed)

    def _handle_missed_switch(self, _sw: Gtk.Switch, state: bool) -> bool:
        if self._updating_switch:
            return False
        if self._on_toggle_block_on_missed is not None:
            self._on_toggle_block_on_missed(bool(state))
        return True

    def update(
        self,
        *,
        window_minutes: int,
        block_on_missed_prayer: bool,
        daily_windows: Sequence[DailyPrayerWindow],
        missed_prayers: Sequence[PrayerName],
        missed_prayer_labels: Sequence[str],
    ) -> None:
        self.title_label.set_text(
            f"Block apps for {window_minutes} minutes at prayer start"
        )
        self.custom_entry.set_text(str(window_minutes))

        for preset, btn in self._preset_buttons.items():
            if preset == window_minutes:
                btn.add_css_class("mp-pill-choice-active")
            else:
                btn.remove_css_class("mp-pill-choice-active")

        self._updating_switch = True
        self.missed_switch.set_active(block_on_missed_prayer)
        self.missed_switch.set_state(block_on_missed_prayer)
        self._updating_switch = False

        if missed_prayer_labels:
            self.missed_desc_label.set_text(
                f"Missed today: {', '.join(missed_prayer_labels)}. Selected apps stay locked until midnight."
            )
        else:
            self.missed_desc_label.set_text(
                "If any prayer passes its window unoffered, chosen social apps remain locked all day."
            )

        while child := self.schedule_strip.get_first_child():
            self.schedule_strip.remove(child)

        missed_set = set(missed_prayers)
        for window in daily_windows:
            chip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            chip.add_css_class("mp-window-chip")
            if window.offered:
                chip.add_css_class("mp-window-chip-offered")
            elif window.prayer_name in missed_set:
                chip.add_css_class("mp-window-chip-missed")

            name_lbl = Gtk.Label(label=window.prayer_label)
            name_lbl.add_css_class("mp-window-chip-name")
            chip.append(name_lbl)

            time_lbl = Gtk.Label(label=_format_ms_time(window.start_ms))
            time_lbl.add_css_class("mp-window-chip-time")
            chip.append(time_lbl)
            self.schedule_strip.append(chip)
