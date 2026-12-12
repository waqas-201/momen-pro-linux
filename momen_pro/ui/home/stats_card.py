"""Weekly prayer streak and progress ring card for Home."""

from __future__ import annotations

import math
from typing import Sequence

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.checkins import WeeklyDaySummary
from momen_pro.theme import COLORS

_RING_SIZE = 36
_STROKE_WIDTH = 2.8


def _hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (
        int(h[0:2], 16) / 255.0,
        int(h[2:4], 16) / 255.0,
        int(h[4:6], 16) / 255.0,
    )


class _DayProgressRing(Gtk.DrawingArea):
    """Circular Cairo progress ring for one day (0..5 prayers)."""

    def __init__(self, offered_count: int = 0, is_today: bool = False) -> None:
        super().__init__()
        self._offered_count = max(0, min(5, int(offered_count)))
        self._is_today = bool(is_today)
        self.set_size_request(_RING_SIZE, _RING_SIZE)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.set_draw_func(self._on_draw)

    def update(self, offered_count: int, is_today: bool) -> None:
        self._offered_count = max(0, min(5, int(offered_count)))
        self._is_today = bool(is_today)
        self.queue_draw()

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        cx = width / 2.0
        cy = height / 2.0
        radius = (min(width, height) - _STROKE_WIDTH) / 2.0 - 1.0
        if radius <= 2.0:
            return

        # Background track
        cr.set_line_width(_STROKE_WIDTH)
        if self._is_today:
            r, g, b = _hex_to_rgb(COLORS.dark_gold)
            cr.set_source_rgba(r, g, b, 0.22)
        else:
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.10)
        cr.arc(cx, cy, radius, 0.0, 2.0 * math.pi)
        cr.stroke()

        all_done = self._offered_count >= 5
        if self._offered_count > 0:
            progress = min(1.0, self._offered_count / 5.0)
            start_angle = -math.pi / 2.0
            end_angle = start_angle + 2.0 * math.pi * progress
            if all_done:
                r, g, b = _hex_to_rgb(COLORS.dark_success)
            else:
                r, g, b = _hex_to_rgb(COLORS.dark_gold)
            cr.set_source_rgba(r, g, b, 1.0)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.arc(cx, cy, radius, start_angle, end_angle)
            cr.stroke()

        # Inner marker: checkmark if 5/5, dot if partial
        if all_done:
            r, g, b = _hex_to_rgb(COLORS.dark_success)
            cr.set_source_rgba(r, g, b, 1.0)
            cr.set_line_width(2.0)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.move_to(cx - 4.5, cy + 0.5)
            cr.line_to(cx - 1.2, cy + 3.8)
            cr.line_to(cx + 5.0, cy - 3.5)
            cr.stroke()
        elif self._offered_count > 0:
            r, g, b = _hex_to_rgb(COLORS.dark_gold)
            cr.set_source_rgba(r, g, b, 1.0)
            cr.arc(cx, cy, 3.0, 0.0, 2.0 * math.pi)
            cr.fill()


class PrayerStatsCard(Gtk.Box):
    """Displays prayer streak and Sat..Jumu'ah 7-day circular progress rings."""

    def __init__(
        self,
        *,
        streak_days: int = 0,
        weekly_progress: Sequence[WeeklyDaySummary] = (),
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.add_css_class("dark-card")
        self.set_name("prayer-stats-card")

        # Top header: crescent badge + streak count
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header_row.set_valign(Gtk.Align.CENTER)

        crescent_badge = Gtk.Box()
        crescent_badge.add_css_class("mp-crescent-badge")
        crescent_badge.set_valign(Gtk.Align.CENTER)
        crescent_label = Gtk.Label(label="☾")
        crescent_label.add_css_class("mp-crescent-glyph")
        crescent_label.set_halign(Gtk.Align.CENTER)
        crescent_label.set_valign(Gtk.Align.CENTER)
        crescent_label.set_hexpand(True)
        crescent_label.set_vexpand(True)
        crescent_badge.append(crescent_label)
        header_row.append(crescent_badge)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_col.set_hexpand(True)
        self.streak_label = Gtk.Label(label=f"{streak_days} days")
        self.streak_label.add_css_class("mp-streak-value")
        self.streak_label.set_xalign(0.0)
        text_col.append(self.streak_label)

        subtitle = Gtk.Label(label="All five on time keeps it growing.")
        subtitle.add_css_class("mp-muted-caption")
        subtitle.set_xalign(0.0)
        subtitle.set_wrap(True)
        text_col.append(subtitle)
        header_row.append(text_col)
        self.append(header_row)

        # 7-day weekly ring row
        self.week_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.week_row.set_homogeneous(True)
        self.week_row.set_name("weekly-ring-row")
        self.append(self.week_row)

        self._day_rings: list[tuple[_DayProgressRing, Gtk.Label]] = []
        self.update_stats(streak_days=streak_days, weekly_progress=weekly_progress)

    def update_stats(
        self,
        *,
        streak_days: int,
        weekly_progress: Sequence[WeeklyDaySummary],
    ) -> None:
        unit = "day" if streak_days == 1 else "days"
        self.streak_label.set_text(f"{streak_days} {unit}")

        items = list(weekly_progress)
        if not items:
            items = [
                WeeklyDaySummary(
                    day_key="",
                    label=lbl,
                    weekday=idx,
                    is_today=False,
                    offered_count=0,
                    target_count=5,
                    all_done=False,
                )
                for idx, lbl in enumerate(("Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Jumu'ah"))
            ]

        if len(self._day_rings) != len(items):
            while child := self.week_row.get_first_child():
                self.week_row.remove(child)
            self._day_rings.clear()
            for day in items:
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                col.set_halign(Gtk.Align.CENTER)
                col.set_name(f"day-ring-{day.label.lower()}")
                ring = _DayProgressRing(day.offered_count, day.is_today)
                col.append(ring)

                pill = Gtk.Label(label=day.label)
                pill.add_css_class("mp-day-pill")
                if day.is_today:
                    pill.add_css_class("mp-day-pill-today")
                col.append(pill)
                self.week_row.append(col)
                self._day_rings.append((ring, pill))
        else:
            for (ring, pill), day in zip(self._day_rings, items):
                ring.update(day.offered_count, day.is_today)
                pill.set_text(day.label)
                if day.is_today:
                    pill.add_css_class("mp-day-pill-today")
                else:
                    pill.remove_css_class("mp-day-pill-today")
