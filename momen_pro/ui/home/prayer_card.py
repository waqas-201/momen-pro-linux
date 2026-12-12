"""Interactive 5-prayer skyline card and Sacred Witness hold-to-confirm dialog."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Callable, Sequence

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from momen_pro.core.prayer_times import get_prayer_states
from momen_pro.models import (
    CalculationMethodName,
    Coordinates,
    Fiqh,
    PrayerItemState,
    PrayerName,
    PrayerSchedule,
    PrayerStatus,
)
from momen_pro.theme import COLORS
from momen_pro.ui.flow.graphics import CelestialSkyline

HOLD_DURATION_MS = 1400

_PRAYER_DISPLAY_NAMES: dict[PrayerName, str] = {
    PrayerName.FAJR: "Fajr",
    PrayerName.ZUHR: "Dhuhr",
    PrayerName.ASR: "Asr",
    PrayerName.MAGHRIB: "Maghrib",
    PrayerName.ISHA: "Isha",
}


def _format_short_time(time_str: str) -> str:
    cleaned = time_str.strip()
    if cleaned.startswith("0"):
        cleaned = cleaned[1:]
    for suffix in (" AM", " PM", " am", " pm"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
            break
    return cleaned.strip()


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


def is_prayer_in_window(item: PrayerItemState, now: datetime | None = None) -> bool:
    """Return True only when *now* falls inside *item.schedule* [start, end)."""
    dt = now or datetime.now()
    current_minutes = dt.hour * 60 + dt.minute
    return int(item.schedule.start_minutes) <= current_minutes < int(item.schedule.end_minutes)


class PrayerHoldDialog(Adw.Dialog):
    """Sacred Witness hold-to-confirm dialog with Quranic Ayah (Surah Al-'Alaq 96:14)."""

    def __init__(
        self,
        prayer: PrayerSchedule,
        *,
        is_already_offered: bool = False,
        on_confirm: Callable[[PrayerName], None] | None = None,
        on_undo: Callable[[PrayerName], None] | None = None,
        hold_duration_ms: int = HOLD_DURATION_MS,
        auto_close_ms: int = 600,
    ) -> None:
        super().__init__()
        self.prayer = prayer
        self.is_already_offered = is_already_offered
        self._on_confirm = on_confirm
        self._on_undo = on_undo
        self._hold_duration_ms = max(50, int(hold_duration_ms))
        self._auto_close_ms = max(0, int(auto_close_ms))

        self._progress: float = 0.0
        self._is_holding: bool = False
        self._is_complete: bool = False
        self._was_presented: bool = False
        self._start_mono: float = 0.0
        self._tick_id: int | None = None
        self._close_id: int | None = None

        display_name = _PRAYER_DISPLAY_NAMES.get(prayer.name, prayer.label)
        self.set_title(f"Confirming {display_name}")
        self.set_content_width(390)
        self.add_css_class("mp-hold-dialog")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.add_css_class("mp-hold-sheet")
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(20)
        root.set_margin_end(20)

        # Header row with close button
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        kicker = Gtk.Label(label="SACRED WITNESS")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_hexpand(True)
        kicker.set_xalign(0.5)
        top_bar.append(kicker)

        self.close_button = Gtk.Button.new_from_icon_name("window-close-symbolic")
        self.close_button.add_css_class("flat")
        self.close_button.add_css_class("circular")
        self.close_button.set_name("prayer-modal-close")
        self.close_button.connect("clicked", lambda _b: self.close())
        top_bar.append(self.close_button)
        root.append(top_bar)

        title = Gtk.Label(label=f"Confirming {display_name}")
        title.add_css_class("mp-dialog-title")
        title.set_justify(Gtk.Justification.CENTER)
        root.append(title)

        badge_text = f"{prayer.arabic} · {prayer.time}"
        time_badge = Gtk.Label(label=badge_text)
        time_badge.add_css_class("mp-muted-caption")
        time_badge.set_justify(Gtk.Justification.CENTER)
        root.append(time_badge)

        # Quranic Ayah reflection card
        ayah_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ayah_box.add_css_class("mp-ayah-box")

        arabic_verse = Gtk.Label(label="أَلَمْ يَعْلَم بِأَنَّ اللَّهَ يَرَىٰ")
        arabic_verse.add_css_class("mp-ayah-arabic")
        arabic_verse.set_justify(Gtk.Justification.CENTER)
        arabic_verse.set_wrap(True)
        ayah_box.append(arabic_verse)

        phonetic = Gtk.Label(label="“Alam ya‘lam bi-anna Allāha yarā”")
        phonetic.add_css_class("mp-ayah-phonetic")
        phonetic.set_justify(Gtk.Justification.CENTER)
        phonetic.set_wrap(True)
        ayah_box.append(phonetic)

        translation = Gtk.Label(label="“Does he not know that Allah sees?”")
        translation.add_css_class("mp-ayah-translation")
        translation.set_justify(Gtk.Justification.CENTER)
        translation.set_wrap(True)
        ayah_box.append(translation)

        ref_pill = Gtk.Label(label="Surah Al-‘Alaq · 96:14")
        ref_pill.add_css_class("gold-pill")
        ref_pill.set_halign(Gtk.Align.CENTER)
        ayah_box.append(ref_pill)

        reminder = Gtk.Label(
            label="Prayer is a sacred covenant with your Creator. Bear honest witness before Him."
        )
        reminder.add_css_class("mp-muted-caption")
        reminder.set_justify(Gtk.Justification.CENTER)
        reminder.set_wrap(True)
        ayah_box.append(reminder)
        root.append(ayah_box)

        # Hold-to-Confirm interactive area with animated progress fill
        hold_overlay = Gtk.Overlay()
        hold_overlay.add_css_class("mp-hold-container")
        hold_overlay.set_hexpand(True)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.add_css_class("mp-hold-progress")
        self.progress_bar.set_fraction(0.0)
        self.progress_bar.set_hexpand(True)
        self.progress_bar.set_vexpand(True)
        self.progress_bar.set_can_target(False)
        hold_overlay.set_child(self.progress_bar)

        self.hold_button = Gtk.Button()
        self.hold_button.add_css_class("mp-hold-button")
        self.hold_button.set_name("hold-i-have-prayed-button")
        self.hold_button.set_hexpand(True)

        btn_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        btn_content.set_halign(Gtk.Align.CENTER)
        btn_content.set_valign(Gtk.Align.CENTER)

        self.hold_title = Gtk.Label(label=f"Hold: I have prayed {display_name}")
        self.hold_title.add_css_class("mp-hold-btn-title")
        btn_content.append(self.hold_title)

        self.hold_subtitle = Gtk.Label(label="Press & hold to record honestly")
        self.hold_subtitle.add_css_class("mp-muted-caption")
        btn_content.append(self.hold_subtitle)

        self.hold_button.set_child(btn_content)

        gesture = Gtk.GestureClick.new()
        gesture.set_button(0)
        gesture.connect("pressed", self._on_gesture_pressed)
        gesture.connect("released", self._on_gesture_released)
        gesture.connect("cancel", self._on_gesture_cancel)
        self.hold_button.add_controller(gesture)

        hold_overlay.add_overlay(self.hold_button)
        root.append(hold_overlay)

        self.hint_label = Gtk.Label(label="")
        self.hint_label.add_css_class("mp-gold-caption")
        self.hint_label.set_justify(Gtk.Justification.CENTER)
        self.hint_label.set_visible(False)
        root.append(self.hint_label)

        self.undo_button: Gtk.Button | None = None
        if is_already_offered and on_undo is not None:
            undo_btn = Gtk.Button(label=f"Mark {display_name} as not offered")
            undo_btn.add_css_class("flat")
            undo_btn.add_css_class("mp-undo-link")
            undo_btn.set_name("prayer-modal-undo")
            undo_btn.connect("clicked", self._on_undo_clicked)
            root.append(undo_btn)
            self.undo_button = undo_btn

        self.set_child(root)
        self.connect("closed", self._on_closed)

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def is_complete(self) -> bool:
        return self._is_complete

    def _stop_timers(self) -> None:
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        if self._close_id is not None:
            GLib.source_remove(self._close_id)
            self._close_id = None

    def present(self, parent: Gtk.Widget | None = None) -> None:
        self._was_presented = True
        super().present(parent)

    def _safe_close(self) -> None:
        if self._was_presented:
            self._was_presented = False
            self.close()

    def _on_closed(self, _dialog: Adw.Dialog) -> None:
        self._was_presented = False
        self._stop_timers()

    def _on_undo_clicked(self, _btn: Gtk.Button) -> None:
        if self._on_undo is not None:
            self._on_undo(self.prayer.name)
        self._safe_close()

    def _on_gesture_pressed(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        _x: float,
        _y: float,
    ) -> None:
        self.start_hold()

    def _on_gesture_released(
        self,
        _gesture: Gtk.GestureClick,
        _n_press: int,
        _x: float,
        _y: float,
    ) -> None:
        self.cancel_hold()

    def _on_gesture_cancel(
        self,
        _gesture: Gtk.GestureClick,
        _sequence: object,
    ) -> None:
        self.cancel_hold()

    def start_hold(self) -> None:
        """Begin the press-and-hold progression."""
        if self._is_complete or self._is_holding:
            return
        self._is_holding = True
        self._start_mono = time.monotonic()
        self.hint_label.set_visible(False)
        self._tick_id = GLib.timeout_add(16, self._on_tick)

    def _on_tick(self) -> bool:
        if not self._is_holding or self._is_complete:
            self._tick_id = None
            return GLib.SOURCE_REMOVE
        elapsed_ms = (time.monotonic() - self._start_mono) * 1000.0
        self._progress = min(1.0, max(0.0, elapsed_ms / self._hold_duration_ms))
        self.progress_bar.set_fraction(self._progress)
        pct = round(self._progress * 100)
        self.hold_title.set_text(f"Holding… {pct}%")
        if self._progress >= 1.0:
            self._tick_id = None
            self.complete_hold()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def cancel_hold(self) -> None:
        """Cancel an incomplete hold and reset progress."""
        if self._is_complete:
            return
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        self._is_holding = False
        if self._progress < 1.0:
            self._progress = 0.0
            self.progress_bar.set_fraction(0.0)
            display_name = _PRAYER_DISPLAY_NAMES.get(self.prayer.name, self.prayer.label)
            self.hold_title.set_text(f"Hold: I have prayed {display_name}")
            self.hint_label.set_text("Hold until full to confirm")
            self.hint_label.set_visible(True)

    def complete_hold(self) -> None:
        """Mark the prayer confirmed and close after a brief beat."""
        if self._is_complete:
            return
        self._is_holding = False
        self._is_complete = True
        self._progress = 1.0
        self.progress_bar.set_fraction(1.0)
        self.hold_button.add_css_class("mp-hold-button-complete")
        self.hold_title.set_text("✓ Alhamdulillah · Prayer Recorded")
        self.hold_subtitle.set_visible(False)
        self.hint_label.set_visible(False)
        if self._on_confirm is not None:
            self._on_confirm(self.prayer.name)
        if self._auto_close_ms == 0:
            self._safe_close()
        else:
            self._close_id = GLib.timeout_add(
                self._auto_close_ms,
                lambda: (self._safe_close(), GLib.SOURCE_REMOVE)[1],
            )


class _TimelineLines(Gtk.DrawingArea):
    """Draws the 4 connecting segments between the 5 prayer node circles."""

    def __init__(self) -> None:
        super().__init__()
        self._segments: list[bool] = [False, False, False, False]
        self.set_hexpand(True)
        self.set_vexpand(False)
        self.set_size_request(-1, 34)
        self.set_can_target(False)
        self.set_draw_func(self._on_draw)

    def set_segments(self, segments: Sequence[bool]) -> None:
        self._segments = list(segments[:4])
        while len(self._segments) < 4:
            self._segments.append(False)
        self.queue_draw()

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        if width <= 40:
            return
        col_w = width / 5.0
        y = 16.0
        gold_r, gold_g, gold_b = _hex_to_rgb(COLORS.dark_gold)

        for idx in range(4):
            x1 = (idx + 0.5) * col_w + 18.0
            x2 = (idx + 1.5) * col_w - 18.0
            if x2 <= x1:
                continue
            cr.save()
            cr.set_line_width(2.0)
            if self._segments[idx]:
                cr.set_source_rgba(gold_r, gold_g, gold_b, 0.95)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.22)
                cr.set_dash([4.0, 4.0])
            cr.move_to(x1, y)
            cr.line_to(x2, y)
            cr.stroke()
            cr.restore()


class InteractivePrayerCard(Gtk.Box):
    """Home prayer card with CelestialSkyline, gold pill CTA, and 5-prayer timeline."""

    def __init__(
        self,
        offered_prayers: Sequence[PrayerName] = (),
        *,
        coordinates: Coordinates | None = None,
        fiqh: Fiqh = Fiqh.HANAFI,
        calculation_method: CalculationMethodName = CalculationMethodName.MWL,
        on_toggle_prayer: Callable[[PrayerName], None] | None = None,
        now: datetime | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add_css_class("dark-card")
        self.add_css_class("mp-prayer-card")
        self.set_name("intention-prayer")

        self._offered_prayers: list[PrayerName] = list(offered_prayers)
        self._coordinates = coordinates
        self._fiqh = fiqh
        self._method = calculation_method
        self._on_toggle_prayer = on_toggle_prayer
        self._custom_now = now
        self._prayer_states: list[PrayerItemState] = []
        self._active_item: PrayerItemState | None = None

        # 1. Celestial Skyline illustration
        self.skyline = CelestialSkyline(
            active_prayer=PrayerName.ZUHR,
            height=165,
            on_select_prayer=self._on_prayer_selected,
        )
        self.skyline.add_css_class("mp-skyline-top")
        self.append(self.skyline)

        content_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content_wrap.set_margin_top(14)
        content_wrap.set_margin_bottom(14)
        content_wrap.set_margin_start(14)
        content_wrap.set_margin_end(14)

        # 2. Prominent gold pill CTA
        self.main_cta = Gtk.Button()
        self.main_cta.add_css_class("mp-prayer-pill-cta")
        self.main_cta.set_name("ive-prayed-button")
        self.main_cta.connect("clicked", self._on_main_cta_clicked)
        content_wrap.append(self.main_cta)

        self.window_hint_label = Gtk.Label(label="")
        self.window_hint_label.add_css_class("mp-muted-caption")
        self.window_hint_label.set_justify(Gtk.Justification.CENTER)
        self.window_hint_label.set_wrap(True)
        self.window_hint_label.set_visible(False)
        self.window_hint_label.set_name("prayer-checkin-window-hint")
        content_wrap.append(self.window_hint_label)

        # 3. Connected 5-prayer timeline
        timeline_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        timeline_card.add_css_class("mp-timeline-card")

        timeline_overlay = Gtk.Overlay()
        self._lines = _TimelineLines()
        timeline_overlay.set_child(self._lines)

        self._nodes_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._nodes_row.set_homogeneous(True)
        self._node_widgets: dict[
            PrayerName, tuple[Gtk.Button, Gtk.Label, Gtk.Label, Gtk.Label]
        ] = {}

        for pname in (
            PrayerName.FAJR,
            PrayerName.ZUHR,
            PrayerName.ASR,
            PrayerName.MAGHRIB,
            PrayerName.ISHA,
        ):
            col_btn = Gtk.Button()
            col_btn.add_css_class("flat")
            col_btn.add_css_class("mp-prayer-node-btn")
            col_btn.set_name(f"checkin-prayer-{pname.value}")
            col_btn.connect("clicked", lambda _b, p=pname: self._on_prayer_selected(p))

            col_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col_box.set_halign(Gtk.Align.CENTER)

            circle_lbl = Gtk.Label(label="")
            circle_lbl.add_css_class("mp-node-circle")
            circle_lbl.set_halign(Gtk.Align.CENTER)
            col_box.append(circle_lbl)

            name_lbl = Gtk.Label(label=_PRAYER_DISPLAY_NAMES[pname])
            name_lbl.add_css_class("mp-node-name")
            name_lbl.set_halign(Gtk.Align.CENTER)
            col_box.append(name_lbl)

            sub_lbl = Gtk.Label(label="")
            sub_lbl.add_css_class("mp-node-sub")
            sub_lbl.set_halign(Gtk.Align.CENTER)
            col_box.append(sub_lbl)

            col_btn.set_child(col_box)
            self._nodes_row.append(col_btn)
            self._node_widgets[pname] = (col_btn, circle_lbl, name_lbl, sub_lbl)

        timeline_overlay.add_overlay(self._nodes_row)
        timeline_card.append(timeline_overlay)
        content_wrap.append(timeline_card)
        self.append(content_wrap)

        self.refresh(
            offered_prayers=self._offered_prayers,
            coordinates=self._coordinates,
            fiqh=self._fiqh,
            calculation_method=self._method,
            now=self._custom_now,
        )

        # Real-time clock refresh every 30s
        self._timer_id: int | None = GLib.timeout_add_seconds(
            30, self._on_periodic_refresh
        )
        self.connect("destroy", self._on_destroy)

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def _on_periodic_refresh(self) -> bool:
        if self._custom_now is None:
            self.refresh(
                offered_prayers=self._offered_prayers,
                coordinates=self._coordinates,
                fiqh=self._fiqh,
                calculation_method=self._method,
            )
        return GLib.SOURCE_CONTINUE

    @property
    def prayer_states(self) -> list[PrayerItemState]:
        return list(self._prayer_states)

    @property
    def active_prayer_name(self) -> PrayerName:
        return self._active_item.schedule.name if self._active_item else PrayerName.ZUHR

    def refresh(
        self,
        offered_prayers: Sequence[PrayerName] | None = None,
        *,
        coordinates: Coordinates | None = None,
        fiqh: Fiqh | None = None,
        calculation_method: CalculationMethodName | None = None,
        now: datetime | None = None,
    ) -> None:
        if offered_prayers is not None:
            self._offered_prayers = list(offered_prayers)
        if coordinates is not None:
            self._coordinates = coordinates
        if fiqh is not None:
            self._fiqh = fiqh
        if calculation_method is not None:
            self._method = calculation_method

        effective_now = now or self._custom_now or datetime.now()
        self._last_refresh_now = effective_now
        states = get_prayer_states(
            self._offered_prayers,
            now=effective_now,
            coordinates=self._coordinates,
            fiqh=self._fiqh,
            method=self._method,
        )
        self._prayer_states = states

        current_window_item = next(
            (p for p in states if is_prayer_in_window(p, effective_now)),
            None,
        )
        active_item = (
            current_window_item
            or next((p for p in states if p.status == PrayerStatus.UPCOMING), None)
            or next((p for p in states if p.status == PrayerStatus.FUTURE), None)
            or (states[0] if states else None)
        )
        self._active_item = current_window_item

        skyline_name = active_item.schedule.name if active_item else PrayerName.ZUHR
        self.skyline.set_active_prayer(skyline_name)

        self.main_cta.remove_css_class("mp-prayer-pill-cta-offered")
        self.main_cta.remove_css_class("mp-prayer-pill-cta-disabled")
        if current_window_item is not None:
            display_name = _PRAYER_DISPLAY_NAMES.get(
                current_window_item.schedule.name, "Prayer"
            )
            self.main_cta.set_sensitive(True)
            self.window_hint_label.set_visible(False)
            if current_window_item.is_offered:
                self.main_cta.set_label(f"✓  {display_name} Recorded")
                self.main_cta.add_css_class("mp-prayer-pill-cta-offered")
            else:
                self.main_cta.set_label(f"✓  I've prayed {display_name}")
        else:
            self.main_cta.set_sensitive(False)
            self.main_cta.add_css_class("mp-prayer-pill-cta-disabled")
            next_item = next(
                (
                    p
                    for p in states
                    if p.status in (PrayerStatus.UPCOMING, PrayerStatus.FUTURE)
                ),
                None,
            )
            if next_item is not None:
                next_name = _PRAYER_DISPLAY_NAMES.get(
                    next_item.schedule.name, next_item.schedule.label
                )
                self.main_cta.set_label(
                    f"Check-in opens at {next_name} ({next_item.schedule.time})"
                )
            else:
                self.main_cta.set_label("No active prayer window right now")

        # Update connecting lines
        segments = [
            bool(states[i].is_offered and states[i + 1].is_offered)
            for i in range(min(4, max(0, len(states) - 1)))
        ]
        self._lines.set_segments(segments)

        # Update 5 prayer nodes
        for item in states:
            pname = item.schedule.name
            widgets = self._node_widgets.get(pname)
            if widgets is None:
                continue
            col_btn, circle_lbl, name_lbl, sub_lbl = widgets

            for cls in (
                "mp-prayer-node-missed",
                "mp-prayer-node-future",
            ):
                col_btn.remove_css_class(cls)
            for cls in (
                "mp-node-circle-completed",
                "mp-node-circle-active",
                "mp-node-circle-past",
                "mp-node-circle-future",
            ):
                circle_lbl.remove_css_class(cls)
            for cls in (
                "mp-node-name-active",
                "mp-node-name-past",
            ):
                name_lbl.remove_css_class(cls)
            for cls in (
                "mp-node-sub-active",
                "mp-node-sub-past",
            ):
                sub_lbl.remove_css_class(cls)

            in_window = is_prayer_in_window(item, effective_now)
            col_btn.set_sensitive(in_window)
            display_name = _PRAYER_DISPLAY_NAMES.get(pname, item.schedule.label)
            short_time = _format_short_time(item.schedule.time)

            if item.is_offered:
                circle_lbl.set_text("✓")
                circle_lbl.add_css_class("mp-node-circle-completed")
                sub_lbl.set_text(short_time)
                col_btn.set_tooltip_text(f"{display_name} recorded ({item.schedule.time})")
            elif item.status == PrayerStatus.ACTIVE:
                circle_lbl.set_text("●")
                circle_lbl.add_css_class("mp-node-circle-active")
                name_lbl.add_css_class("mp-node-name-active")
                sub_lbl.set_text(short_time)
                sub_lbl.add_css_class("mp-node-sub-active")
                col_btn.set_tooltip_text(
                    f"Active now — click to record {display_name}"
                )
            elif item.status == PrayerStatus.PAST:
                col_btn.add_css_class("mp-prayer-node-missed")
                circle_lbl.set_text("✕")
                circle_lbl.add_css_class("mp-node-circle-past")
                name_lbl.add_css_class("mp-node-name-past")
                sub_lbl.set_text("missed")
                sub_lbl.add_css_class("mp-node-sub-past")
                col_btn.set_tooltip_text(
                    f"{display_name} missed — check-in only allowed during {display_name} time"
                )
            else:
                col_btn.add_css_class("mp-prayer-node-future")
                circle_lbl.set_text("")
                circle_lbl.add_css_class("mp-node-circle-future")
                sub_lbl.set_text(short_time)
                col_btn.set_tooltip_text(
                    f"{display_name} check-in opens at {item.schedule.time}"
                )

    def _on_main_cta_clicked(self, _btn: Gtk.Button) -> None:
        if self._active_item is not None:
            self.open_hold_dialog(self._active_item.schedule.name)

    def _on_prayer_selected(self, prayer_name: PrayerName) -> None:
        self.open_hold_dialog(prayer_name)

    def open_hold_dialog(self, prayer_name: PrayerName) -> PrayerHoldDialog | None:
        """Open the Sacred Witness hold-to-confirm dialog ONLY during that prayer's time."""
        target = next(
            (p for p in self._prayer_states if p.schedule.name == prayer_name),
            None,
        )
        if target is None:
            return None

        effective_now = self._custom_now or getattr(self, "_last_refresh_now", None) or datetime.now()
        if not is_prayer_in_window(target, effective_now):
            display_name = _PRAYER_DISPLAY_NAMES.get(prayer_name, target.schedule.label)
            if target.status == PrayerStatus.PAST and not target.is_offered:
                self.window_hint_label.set_text(
                    f"{display_name} time has passed (missed) — you can only check in during {display_name} time."
                )
            elif target.is_offered:
                self.window_hint_label.set_text(
                    f"{display_name} was already recorded during its window."
                )
            else:
                self.window_hint_label.set_text(
                    f"{display_name} check-in opens at {target.schedule.time}."
                )
            self.window_hint_label.set_visible(True)
            return None

        self.window_hint_label.set_visible(False)

        def _confirm(p: PrayerName) -> None:
            if p not in self._offered_prayers and self._on_toggle_prayer is not None:
                self._on_toggle_prayer(p)

        def _undo(p: PrayerName) -> None:
            if p in self._offered_prayers and self._on_toggle_prayer is not None:
                self._on_toggle_prayer(p)

        dialog = PrayerHoldDialog(
            target.schedule,
            is_already_offered=target.is_offered,
            on_confirm=_confirm,
            on_undo=_undo,
        )
        if self.get_root() is not None:
            dialog.present(self)
        return dialog
