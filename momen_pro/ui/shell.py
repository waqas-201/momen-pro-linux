"""Main GTK4 + libadwaita ApplicationWindow, AppShell, Navigation, and Daemon Hook."""

from __future__ import annotations

import asyncio
import math
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from momen_pro import APP_NAME
from momen_pro.blocker.daemon import (
    DaemonTickResult,
    GuardDaemon,
    OverlayIpcServer,
    OverlayTriggerPayload,
    build_overlay_payload,
)
from momen_pro.blocker.guardian_client import (
    GuardianApiError,
    poll_and_apply_approvals,
    sync_guardian_status,
)
from momen_pro.blocker.hosts_blocker import HostsBlocker
from momen_pro.blocker.schedule import evaluate_enforcement
from momen_pro.core.checkins import CheckinManager
from momen_pro.core.dhikr_data import (
    DAROOD_PRESETS,
    DHIKR_CATEGORIES,
    FIQH_OPTIONS,
    QURANIC_REFLECTIONS,
)
from momen_pro.core.location import (
    POPULAR_CITIES,
    detect_location,
    manual_city_location,
)
from momen_pro.core.notifications import NotificationService
from momen_pro.core.prayer_times import calculate_schedules, qibla_direction
from momen_pro.core.storage import Storage, get_storage
from momen_pro.models import (
    BlockerConfig,
    CalculationMethodName,
    Coordinates,
    Fiqh,
    OnboardingState,
    PrayerName,
)
from momen_pro.theme import COLORS, ICON_PATH, apply_theme, load_css
from momen_pro.ui.blocker.blocker_view import BlockerView
from momen_pro.ui.blocker.prayer_overlay import PrayerOverlayWindow
from momen_pro.ui.flow.flow_view import FlowView
from momen_pro.ui.home.home_view import HomeView

_SHELL_CSS_LOADED = False

_SHELL_CSS = """
.mp-gold-kicker {
  font-weight: 700;
  font-size: 10.5px;
  letter-spacing: 1.2px;
  color: #D4AF37;
}
.mp-home-greeting {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 27px;
  color: #FBF9F5;
  letter-spacing: -0.3px;
}
.mp-section-title {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 20px;
  color: #FBF9F5;
}
.mp-banner-title {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 22px;
  color: #FBF9F5;
}
.mp-dialog-title {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 24px;
  color: #FBF9F5;
}
.mp-overlay-title {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 30px;
  color: #FBF9F5;
}
.mp-summary-value {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 23px;
  color: #FBF9F5;
}
.mp-streak-value {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-style: italic;
  font-weight: 600;
  font-size: 23px;
  color: #FBF9F5;
}
.mp-card-title {
  font-weight: 700;
  font-size: 14px;
  color: #FBF9F5;
}
.mp-muted-caption {
  font-size: 12px;
  color: #94A8A0;
}
.mp-gold-caption {
  font-size: 11.5px;
  font-weight: 600;
  color: #D4AF37;
}
.mp-gold-glyph {
  font-size: 16px;
  color: #D4AF37;
}
.mp-gold-count {
  font-weight: 700;
  font-size: 13px;
  color: #D4AF37;
}
.mp-footnote-quote {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-style: italic;
  font-size: 13px;
  color: #D4AF37;
}
.mp-status-pill {
  border-radius: 999px;
  padding: 3px 10px;
  font-size: 10.5px;
  font-weight: 600;
}
.mp-status-pill-open {
  background-color: rgba(255, 255, 255, 0.06);
  border: 1px solid #163E32;
  border-radius: 999px;
  padding: 3px 10px;
  color: #94A8A0;
  font-size: 10.5px;
  font-weight: 600;
}
.mp-badge-alert {
  background-color: rgba(245, 158, 11, 0.16);
  border: 1px solid rgba(245, 158, 11, 0.50);
  border-radius: 999px;
  padding: 3px 10px;
  color: #FBBF24;
  font-size: 11px;
  font-weight: 700;
}
.mp-thin-progress trough,
.mp-summary-progress trough {
  min-height: 5px;
  border-radius: 999px;
  background-color: rgba(255, 255, 255, 0.08);
}
.mp-thin-progress progress,
.mp-summary-progress progress {
  min-height: 5px;
  border-radius: 999px;
  background-color: #D4AF37;
}
.mp-counter-minus {
  background-color: #11352A;
  border: 1px solid #163E32;
  border-radius: 999px;
  color: #D4AF37;
  font-weight: 700;
  min-width: 32px;
  min-height: 30px;
  padding: 2px 10px;
}
.mp-counter-add {
  background-color: #D4AF37;
  border: none;
  border-radius: 999px;
  color: #061612;
  font-weight: 700;
  font-size: 12px;
  padding: 4px 14px;
}
.mp-counter-add:hover {
  background-color: #E5C88E;
}
.mp-routine-chip {
  background-color: #0A2019;
  border: 1px solid #163E32;
  border-radius: 10px;
  color: #94A8A0;
  font-size: 11.5px;
  font-weight: 500;
  padding: 5px 11px;
}
.mp-routine-chip-done {
  background-color: rgba(34, 197, 94, 0.14);
  border-color: rgba(34, 197, 94, 0.45);
  color: #22C55E;
  font-weight: 700;
}
.mp-guard-strip {
  background-color: #0A2019;
  border: 1px solid #163E32;
  border-radius: 14px;
  padding: 10px 14px;
}
.mp-guard-strip:hover {
  border-color: rgba(212, 175, 55, 0.45);
}
.mp-guard-strip-gold {
  border-color: rgba(212, 175, 55, 0.45);
  background-color: rgba(212, 175, 55, 0.08);
}
.mp-guard-strip-alert {
  border-color: rgba(245, 158, 11, 0.50);
  background-color: rgba(245, 158, 11, 0.10);
}
.mp-crescent-badge {
  min-width: 40px;
  min-height: 40px;
  border-radius: 20px;
  background-color: rgba(212, 175, 55, 0.12);
  border: 1px solid rgba(212, 175, 55, 0.25);
}
.mp-crescent-glyph {
  color: #D4AF37;
  font-size: 18px;
}
.mp-day-pill {
  font-size: 10.5px;
  color: #637A71;
  padding: 2px 7px;
  border-radius: 999px;
}
.mp-day-pill-today {
  background-color: rgba(212, 175, 55, 0.16);
  border: 1px solid #D4AF37;
  color: #D4AF37;
  font-weight: 700;
}
.mp-prayer-card {
  padding: 0px;
}
.mp-skyline-top {
  background-color: #071E19;
  border-top-left-radius: 15px;
  border-top-right-radius: 15px;
  border-bottom: 1px solid rgba(212, 175, 55, 0.16);
}
.mp-prayer-pill-cta {
  background-color: #D4AF37;
  color: #061612;
  border-radius: 999px;
  border: none;
  font-weight: 700;
  font-size: 14.5px;
  padding: 12px 20px;
}
.mp-prayer-pill-cta:hover {
  background-color: #E5C88E;
}
.mp-prayer-pill-cta-offered {
  background-color: rgba(34, 197, 94, 0.15);
  border: 1px solid rgba(34, 197, 94, 0.45);
  color: #22C55E;
}
.mp-prayer-pill-cta-disabled,
.mp-prayer-pill-cta:disabled {
  background-color: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: #7D8E87;
  opacity: 0.72;
}
.mp-timeline-card {
  background-color: #0A2019;
  border: 1px solid #112E25;
  border-radius: 16px;
  padding: 14px 8px;
}
.mp-prayer-node-btn {
  padding: 2px;
  border-radius: 10px;
}
.mp-prayer-node-missed {
  opacity: 0.42;
}
.mp-prayer-node-future {
  opacity: 0.72;
}
.mp-node-circle {
  min-width: 30px;
  min-height: 30px;
  border-radius: 15px;
  font-size: 13px;
  font-weight: 700;
}
.mp-node-circle-completed {
  background-color: #22C55E;
  color: #FFFFFF;
}
.mp-node-circle-active {
  background-color: rgba(212, 175, 55, 0.22);
  border: 2px solid #D4AF37;
  color: #D4AF37;
}
.mp-node-circle-past {
  background-color: rgba(100, 116, 139, 0.16);
  border: 1px solid rgba(148, 163, 184, 0.24);
  color: #6B7280;
}
.mp-node-circle-future {
  background-color: #0C271F;
  border: 1.5px solid rgba(255, 255, 255, 0.24);
}
.mp-node-name {
  font-size: 11.5px;
  font-weight: 600;
  color: #FBF9F5;
}
.mp-node-name-active {
  color: #D4AF37;
  font-weight: 700;
}
.mp-node-name-past {
  color: #6B7280;
}
.mp-node-sub {
  font-size: 10px;
  color: #94A8A0;
}
.mp-node-sub-active {
  color: #D4AF37;
  font-weight: 700;
}
.mp-node-sub-past {
  color: #6B7280;
}
.mp-hold-sheet {
  background-color: #0A2019;
  color: #FBF9F5;
}
.mp-ayah-box {
  background-color: rgba(5, 20, 16, 0.88);
  border: 1px solid rgba(212, 175, 55, 0.28);
  border-radius: 16px;
  padding: 16px;
}
.mp-ayah-arabic {
  font-family: "Amiri", "Noto Naskh Arabic", serif;
  font-weight: 700;
  font-size: 26px;
  color: #FFF4DE;
}
.mp-ayah-phonetic {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-style: italic;
  font-size: 13px;
  color: #D4AF37;
}
.mp-ayah-translation {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-style: italic;
  font-size: 16px;
  color: #FBF9F5;
}
.mp-hold-container {
  border-radius: 16px;
  border: 1.2px solid rgba(212, 175, 55, 0.45);
  background-color: #11352A;
  min-height: 58px;
}
.mp-hold-progress trough {
  min-height: 58px;
  border-radius: 15px;
  background-color: transparent;
}
.mp-hold-progress progress {
  min-height: 58px;
  border-radius: 15px;
  background-color: rgba(212, 175, 55, 0.45);
}
.mp-hold-button {
  background-color: transparent;
  border: none;
  min-height: 58px;
  border-radius: 15px;
}
.mp-hold-button-complete {
  background-color: #0F382B;
}
.mp-hold-btn-title {
  font-weight: 700;
  font-size: 14.5px;
  color: #FBF9F5;
}
.mp-undo-link {
  color: #94A8A0;
  font-size: 11.5px;
}
.mp-banner-gold {
  border-color: rgba(212, 175, 55, 0.45);
}
.mp-banner-alert {
  border-color: rgba(245, 158, 11, 0.55);
  background-color: rgba(245, 158, 11, 0.08);
}
.mp-banner-muted {
  border-color: #163E32;
}
.mp-outline-pill-btn {
  background-color: #11352A;
  border: 1px solid rgba(212, 175, 55, 0.35);
  border-radius: 999px;
  color: #D4AF37;
  font-size: 11.5px;
  font-weight: 600;
  padding: 5px 12px;
}
.mp-gold-small-btn {
  background-color: #D4AF37;
  border: none;
  border-radius: 10px;
  color: #061612;
  font-size: 12px;
  font-weight: 700;
  padding: 6px 14px;
}
.mp-subrow {
  background-color: #0A2019;
  border: 1px solid #112E25;
  border-radius: 12px;
  padding: 10px 12px;
}
.mp-subrow-selected {
  border-color: rgba(212, 175, 55, 0.45);
  background-color: rgba(212, 175, 55, 0.08);
}
.mp-pill-choice {
  background-color: #0A2019;
  border: 1px solid #163E32;
  border-radius: 999px;
  color: #94A8A0;
  font-size: 11.5px;
  font-weight: 600;
  padding: 5px 12px;
}
.mp-pill-choice-active {
  background-color: rgba(212, 175, 55, 0.18);
  border-color: #D4AF37;
  color: #D4AF37;
  font-weight: 700;
}
.mp-custom-minutes-box {
  background-color: #0A2019;
  border: 1px solid #163E32;
  border-radius: 999px;
  padding: 2px 4px 2px 8px;
}
.mp-divider {
  background-color: #112E25;
}
.mp-window-chip {
  background-color: #0A2019;
  border: 1px solid #112E25;
  border-radius: 10px;
  padding: 6px 4px;
}
.mp-window-chip-offered {
  background-color: rgba(34, 197, 94, 0.14);
  border-color: rgba(34, 197, 94, 0.45);
}
.mp-window-chip-missed {
  background-color: rgba(245, 158, 11, 0.14);
  border-color: rgba(245, 158, 11, 0.45);
}
.mp-window-chip-name {
  font-size: 11px;
  font-weight: 700;
  color: #FBF9F5;
}
.mp-window-chip-time {
  font-size: 9.5px;
  color: #94A8A0;
}
.mp-app-checkbox {
  min-width: 22px;
  min-height: 22px;
  border-radius: 6px;
  border: 1.5px solid #163E32;
  color: #061612;
  font-weight: 700;
}
.mp-app-checkbox-selected {
  background-color: #D4AF37;
  border-color: #D4AF37;
}
.mp-feedback-banner {
  border-radius: 12px;
  padding: 10px 14px;
  font-size: 12px;
  font-weight: 600;
}
.mp-feedback-success {
  background-color: rgba(34, 197, 94, 0.14);
  border: 1px solid rgba(34, 197, 94, 0.45);
  color: #22C55E;
}
.mp-feedback-error {
  background-color: rgba(239, 68, 68, 0.14);
  border: 1px solid rgba(239, 68, 68, 0.45);
  color: #FCA5A5;
}
.mp-headerbar {
  background-color: #051410;
  border-bottom: 1px solid #112E25;
}
.mp-daemon-pill {
  border-radius: 999px;
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 600;
  background-color: #0C271F;
  border: 1px solid #163E32;
  color: #94A8A0;
}
.mp-daemon-pill-active {
  border-color: rgba(34, 197, 94, 0.45);
  background-color: rgba(34, 197, 94, 0.14);
  color: #22C55E;
}
.mp-daemon-pill-alert {
  border-color: rgba(212, 175, 55, 0.50);
  background-color: rgba(212, 175, 55, 0.18);
  color: #D4AF37;
}
"""


def ensure_shell_css() -> None:
    """Register Momen Pro base + shell CSS into the default GTK display once."""
    global _SHELL_CSS_LOADED
    load_css()
    if _SHELL_CSS_LOADED:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_SHELL_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _SHELL_CSS_LOADED = True


class _QiblaCompass(Gtk.DrawingArea):
    """Cairo Qibla compass bearing rose pointing toward Makkah."""

    def __init__(self, bearing_deg: float = 0.0) -> None:
        super().__init__()
        self._bearing_deg = bearing_deg
        self.set_size_request(180, 180)
        self.set_halign(Gtk.Align.CENTER)
        self.set_draw_func(self._on_draw)

    def set_bearing(self, bearing_deg: float) -> None:
        self._bearing_deg = float(bearing_deg)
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
        radius = min(width, height) / 2.0 - 14.0
        if radius <= 10.0:
            return

        # Outer bezel
        cr.set_source_rgba(12 / 255.0, 39 / 255.0, 31 / 255.0, 1.0)
        cr.arc(cx, cy, radius, 0.0, 2.0 * math.pi)
        cr.fill_preserve()
        cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.45)
        cr.set_line_width(1.6)
        cr.stroke()

        # Inner dashed circle
        cr.save()
        cr.set_dash([3.0, 4.0])
        cr.set_source_rgba(255 / 255.0, 255 / 255.0, 255 / 255.0, 0.16)
        cr.set_line_width(1.0)
        cr.arc(cx, cy, radius * 0.72, 0.0, 2.0 * math.pi)
        cr.stroke()
        cr.restore()

        # Cardinal letters N / E / S / W
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.0)
        for lbl, ang in (("N", -math.pi / 2), ("E", 0.0), ("S", math.pi / 2), ("W", math.pi)):
            tx = cx + math.cos(ang) * (radius - 13.0) - 4.0
            ty = cy + math.sin(ang) * (radius - 13.0) + 4.0
            cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.9 if lbl == "N" else 0.5)
            cr.move_to(tx, ty)
            cr.show_text(lbl)

        # Qibla pointer needle
        rad = math.radians(self._bearing_deg - 90.0)
        tip_x = cx + math.cos(rad) * (radius * 0.65)
        tip_y = cy + math.sin(rad) * (radius * 0.65)
        perp = rad + math.pi / 2.0
        base_x1 = cx + math.cos(perp) * 7.0
        base_y1 = cy + math.sin(perp) * 7.0
        base_x2 = cx - math.cos(perp) * 7.0
        base_y2 = cy - math.sin(perp) * 7.0

        cr.set_source_rgba(212 / 255.0, 175 / 255.0, 55 / 255.0, 0.95)
        cr.move_to(tip_x, tip_y)
        cr.line_to(base_x1, base_y1)
        cr.line_to(base_x2, base_y2)
        cr.close_path()
        cr.fill()

        # Center hub
        cr.set_source_rgba(251 / 255.0, 249 / 255.0, 245 / 255.0, 1.0)
        cr.arc(cx, cy, 4.5, 0.0, 2.0 * math.pi)
        cr.fill()


class QiblaTimesView(Gtk.ScrolledWindow):
    """Qibla bearing compass and full daily astronomical prayer schedule."""

    def __init__(self, onboarding: OnboardingState) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("home-surface")
        self.set_name("qibla-screen")
        self.onboarding = onboarding

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        body.set_margin_top(20)
        body.set_margin_bottom(32)
        body.set_margin_start(20)
        body.set_margin_end(20)

        kicker = Gtk.Label(label="QIBLA & HORIZON")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        body.append(kicker)

        title = Gtk.Label(label="Prayer Times & Qibla Direction")
        title.add_css_class("mp-home-greeting")
        title.set_xalign(0.0)
        body.append(title)

        # Qibla Compass Card
        compass_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        compass_card.add_css_class("dark-card-elevated")
        self.compass = _QiblaCompass()
        compass_card.append(self.compass)

        self.bearing_label = Gtk.Label(label="")
        self.bearing_label.add_css_class("mp-section-title")
        self.bearing_label.set_justify(Gtk.Justification.CENTER)
        compass_card.append(self.bearing_label)

        self.location_label = Gtk.Label(label="")
        self.location_label.add_css_class("mp-muted-caption")
        self.location_label.set_justify(Gtk.Justification.CENTER)
        compass_card.append(self.location_label)
        body.append(compass_card)

        # Daily Prayer Schedule Card
        sched_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sched_card.add_css_class("dark-card")
        sched_title = Gtk.Label(label="Today’s Five Prayers")
        sched_title.add_css_class("mp-section-title")
        sched_title.set_xalign(0.0)
        sched_card.append(sched_title)

        self.sched_rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sched_card.append(self.sched_rows_box)
        body.append(sched_card)

        clamp.set_child(body)
        self.set_child(clamp)
        self.refresh(onboarding)

    def refresh(self, onboarding: OnboardingState) -> None:
        self.onboarding = onboarding
        coords = onboarding.coordinates or Coordinates(21.4225, 39.8262)
        bearing = qibla_direction(coords)
        self.compass.set_bearing(bearing)
        self.bearing_label.set_text(f"{bearing:.1f}° from True North toward Ka‘bah")

        loc_name = onboarding.location_name.strip() or "Default Horizon (Makkah)"
        self.location_label.set_text(
            f"{loc_name} · {onboarding.fiqh.value.title()} Fiqh · "
            f"{onboarding.calculation_method.value.replace('_', ' ').title()}"
        )

        while child := self.sched_rows_box.get_first_child():
            self.sched_rows_box.remove(child)

        schedules = calculate_schedules(
            coordinates=onboarding.coordinates,
            fiqh=onboarding.fiqh,
            method=onboarding.calculation_method,
        )
        for sched in schedules:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("mp-subrow")
            lbl = Gtk.Label(label=f"{sched.label}  ({sched.arabic})")
            lbl.add_css_class("mp-card-title")
            lbl.set_xalign(0.0)
            lbl.set_hexpand(True)
            row.append(lbl)

            time_lbl = Gtk.Label(label=sched.time)
            time_lbl.add_css_class("mp-gold-count")
            row.append(time_lbl)
            self.sched_rows_box.append(row)


class QuranDhikrView(Gtk.ScrolledWindow):
    """Curated Qur'an reflections, Sunnah adhkar collections, and Darood presets."""

    def __init__(self) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("home-surface")
        self.set_name("quran-dhikr-screen")

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        body.set_margin_top(20)
        body.set_margin_bottom(32)
        body.set_margin_start(20)
        body.set_margin_end(20)

        kicker = Gtk.Label(label="REMEMBRANCE & RECITATION")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        body.append(kicker)

        title = Gtk.Label(label="Qur’an & Sunnah Adhkar")
        title.add_css_class("mp-home-greeting")
        title.set_xalign(0.0)
        body.append(title)

        # Featured Verse
        splash_ref = QURANIC_REFLECTIONS["splash"]
        ayah_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ayah_card.add_css_class("mp-ayah-box")
        ar = Gtk.Label(label=splash_ref.arabic_text)
        ar.add_css_class("mp-ayah-arabic")
        ar.set_justify(Gtk.Justification.CENTER)
        ar.set_wrap(True)
        ayah_card.append(ar)
        tr = Gtk.Label(label=splash_ref.translation)
        tr.add_css_class("mp-ayah-translation")
        tr.set_justify(Gtk.Justification.CENTER)
        tr.set_wrap(True)
        ayah_card.append(tr)
        rf = Gtk.Label(label=splash_ref.reference)
        rf.add_css_class("gold-pill")
        rf.set_halign(Gtk.Align.CENTER)
        ayah_card.append(rf)
        body.append(ayah_card)

        # Darood presets
        darood_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        darood_card.add_css_class("dark-card")
        d_title = Gtk.Label(label="Darood o Salam Presets")
        d_title.add_css_class("mp-section-title")
        d_title.set_xalign(0.0)
        darood_card.append(d_title)

        d_sub = Gtk.Label(
            label="اللَّهُمَّ صَلِّ عَلَى مُحَمَّدٍ وَعَلَى آلِ مُحَمَّدٍ — Daily salawat milestones"
        )
        d_sub.add_css_class("mp-muted-caption")
        d_sub.set_xalign(0.0)
        d_sub.set_wrap(True)
        darood_card.append(d_sub)

        d_flow = Gtk.FlowBox()
        d_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        d_flow.set_column_spacing(8)
        d_flow.set_row_spacing(8)
        for target_count in DAROOD_PRESETS:
            pill = Gtk.Label(label=f"{target_count} salawat / day")
            pill.add_css_class("gold-pill")
            d_flow.append(pill)
        darood_card.append(d_flow)
        body.append(darood_card)

        # Authentic Dhikr Categories
        for cat in DHIKR_CATEGORIES:
            cat_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            cat_card.add_css_class("dark-card")

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            c_title = Gtk.Label(label=f"{cat.title} · {cat.arabic_title}")
            c_title.add_css_class("mp-section-title")
            c_title.set_xalign(0.0)
            c_title.set_hexpand(True)
            top.append(c_title)

            t_pill = Gtk.Label(label=cat.time_label)
            t_pill.add_css_class("gold-pill")
            top.append(t_pill)
            cat_card.append(top)

            desc = Gtk.Label(label=cat.description)
            desc.add_css_class("mp-muted-caption")
            desc.set_xalign(0.0)
            desc.set_wrap(True)
            cat_card.append(desc)

            for item in cat.items:
                item_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                item_box.add_css_class("mp-subrow")
                i_name = Gtk.Label(label=item.name)
                i_name.add_css_class("mp-card-title")
                i_name.set_xalign(0.0)
                i_name.set_wrap(True)
                item_box.append(i_name)

                i_ar = Gtk.Label(label=item.arabic_snippet)
                i_ar.add_css_class("mp-ayah-arabic")
                i_ar.set_xalign(1.0)
                i_ar.set_wrap(True)
                item_box.append(i_ar)

                i_note = Gtk.Label(label=item.hadith_note)
                i_note.add_css_class("mp-muted-caption")
                i_note.set_xalign(0.0)
                i_note.set_wrap(True)
                item_box.append(i_note)
                cat_card.append(item_box)

            body.append(cat_card)

        clamp.set_child(body)
        self.set_child(clamp)


class SettingsView(Gtk.ScrolledWindow):
    """Believer profile, Fiqh, Calculation Method, Location, and Onboarding reset."""

    def __init__(
        self,
        *,
        onboarding: OnboardingState,
        on_save_onboarding: Callable[[OnboardingState], None] | None = None,
        on_restart_onboarding: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.add_css_class("home-surface")
        self.set_name("settings-screen")

        self.onboarding = onboarding
        self._on_save_onboarding = on_save_onboarding
        self._on_restart_onboarding = on_restart_onboarding
        self._updating = False

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        body.set_margin_top(20)
        body.set_margin_bottom(32)
        body.set_margin_start(20)
        body.set_margin_end(20)

        kicker = Gtk.Label(label="PREFERENCES")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        body.append(kicker)

        title = Gtk.Label(label="Tradition, Location & Intentions")
        title.add_css_class("mp-home-greeting")
        title.set_xalign(0.0)
        body.append(title)

        # Profile card
        profile_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        profile_card.add_css_class("dark-card")
        n_lbl = Gtk.Label(label="Your Name")
        n_lbl.add_css_class("mp-card-title")
        n_lbl.set_xalign(0.0)
        profile_card.append(n_lbl)

        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.name_entry = Gtk.Entry()
        self.name_entry.set_hexpand(True)
        self.name_entry.set_text(onboarding.user_name)
        self.name_entry.set_name("settings-name-input")
        name_row.append(self.name_entry)

        save_name_btn = Gtk.Button(label="Save")
        save_name_btn.add_css_class("mp-gold-small-btn")
        save_name_btn.connect("clicked", lambda _b: self._save_name())
        name_row.append(save_name_btn)
        profile_card.append(name_row)

        # Fiqh selector
        f_lbl = Gtk.Label(label="Fiqh School (Asr Timing)")
        f_lbl.add_css_class("mp-card-title")
        f_lbl.set_xalign(0.0)
        profile_card.append(f_lbl)

        fiqh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        fiqh_row.set_homogeneous(True)
        self._fiqh_buttons: dict[Fiqh, Gtk.Button] = {}
        for opt in FIQH_OPTIONS:
            btn = Gtk.Button(label=opt.label)
            btn.add_css_class("mp-pill-choice")
            btn.connect("clicked", lambda _b, f=opt.key: self._set_fiqh(f))
            fiqh_row.append(btn)
            self._fiqh_buttons[opt.key] = btn
        profile_card.append(fiqh_row)

        # Calculation Method selector
        m_lbl = Gtk.Label(label="Calculation Method")
        m_lbl.add_css_class("mp-card-title")
        m_lbl.set_xalign(0.0)
        profile_card.append(m_lbl)

        methods = list(CalculationMethodName)
        self._methods = methods
        method_model = Gtk.StringList.new(
            [m.value.replace("_", " ").title() for m in methods]
        )
        self.method_dropdown = Gtk.DropDown(model=method_model)
        self.method_dropdown.set_name("settings-method-dropdown")
        self.method_dropdown.connect("notify::selected", self._on_method_selected)
        profile_card.append(self.method_dropdown)

        # City / Location selector
        l_lbl = Gtk.Label(label="Horizon / City")
        l_lbl.add_css_class("mp-card-title")
        l_lbl.set_xalign(0.0)
        profile_card.append(l_lbl)

        city_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        city_model = Gtk.StringList.new([c.display_name for c in POPULAR_CITIES])
        self.city_dropdown = Gtk.DropDown(model=city_model)
        self.city_dropdown.set_hexpand(True)
        city_row.append(self.city_dropdown)

        apply_city_btn = Gtk.Button(label="Use City")
        apply_city_btn.add_css_class("mp-outline-pill-btn")
        apply_city_btn.connect("clicked", lambda _b: self._apply_selected_city())
        city_row.append(apply_city_btn)

        detect_btn = Gtk.Button(label="Detect")
        detect_btn.add_css_class("mp-gold-small-btn")
        detect_btn.connect("clicked", lambda _b: self._detect_location())
        city_row.append(detect_btn)
        profile_card.append(city_row)

        self.loc_status_label = Gtk.Label(label="")
        self.loc_status_label.add_css_class("mp-muted-caption")
        self.loc_status_label.set_xalign(0.0)
        profile_card.append(self.loc_status_label)
        body.append(profile_card)

        # Revisit Onboarding Flow card
        flow_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        flow_card.add_css_class("dark-card")
        fl_title = Gtk.Label(label="Onboarding Flow & Intentions")
        fl_title.add_css_class("mp-section-title")
        fl_title.set_xalign(0.0)
        flow_card.append(fl_title)

        fl_desc = Gtk.Label(
            label="Revisit the guided Splash and 7-step Flow to adjust your daily targets."
        )
        fl_desc.add_css_class("mp-muted-caption")
        fl_desc.set_xalign(0.0)
        fl_desc.set_wrap(True)
        flow_card.append(fl_desc)

        restart_btn = Gtk.Button(label="Open Onboarding Flow")
        restart_btn.add_css_class("mp-outline-pill-btn")
        restart_btn.set_name("settings-revisit-flow-btn")
        restart_btn.set_halign(Gtk.Align.START)
        restart_btn.connect(
            "clicked",
            lambda _b: self._on_restart_onboarding()
            if self._on_restart_onboarding
            else None,
        )
        flow_card.append(restart_btn)
        body.append(flow_card)

        clamp.set_child(body)
        self.set_child(clamp)
        self.refresh(onboarding)

    def refresh(self, onboarding: OnboardingState) -> None:
        self.onboarding = onboarding
        self._updating = True
        try:
            self.name_entry.set_text(onboarding.user_name)
            for f, btn in self._fiqh_buttons.items():
                if f == onboarding.fiqh:
                    btn.add_css_class("mp-pill-choice-active")
                else:
                    btn.remove_css_class("mp-pill-choice-active")
            if onboarding.calculation_method in self._methods:
                self.method_dropdown.set_selected(
                    self._methods.index(onboarding.calculation_method)
                )
            loc = onboarding.location_name or "Default"
            if onboarding.coordinates is not None:
                self.loc_status_label.set_text(
                    f"Active: {loc} ({onboarding.coordinates.latitude:.3f}, {onboarding.coordinates.longitude:.3f})"
                )
            else:
                self.loc_status_label.set_text(f"Active: {loc}")
        finally:
            self._updating = False

    def _emit_save(self) -> None:
        if self._on_save_onboarding is not None:
            self._on_save_onboarding(self.onboarding)

    def _save_name(self) -> None:
        self.onboarding.user_name = self.name_entry.get_text().strip()
        self._emit_save()

    def _set_fiqh(self, fiqh: Fiqh) -> None:
        self.onboarding.fiqh = fiqh
        self.refresh(self.onboarding)
        self._emit_save()

    def _on_method_selected(self, dropdown: Gtk.DropDown, _pspec: object) -> None:
        if self._updating:
            return
        idx = dropdown.get_selected()
        if 0 <= idx < len(self._methods):
            self.onboarding.calculation_method = self._methods[idx]
            self._emit_save()

    def _apply_selected_city(self) -> None:
        idx = self.city_dropdown.get_selected()
        if 0 <= idx < len(POPULAR_CITIES):
            city = POPULAR_CITIES[idx]
            res = manual_city_location(city.name)
            if res is not None:
                self.onboarding.location_name = res.location_name
                self.onboarding.coordinates = res.coordinates
                self.refresh(self.onboarding)
                self._emit_save()

    def _detect_location(self) -> None:
        res = detect_location(allow_ip_fallback=False)
        if res is not None:
            self.onboarding.location_name = res.location_name
            self.onboarding.coordinates = res.coordinates
            self.refresh(self.onboarding)
            self._emit_save()
        else:
            self.loc_status_label.set_text(
                "GeoClue2 unavailable — pick a city above or configure in Flow."
            )


class DaemonStatusController:
    """Connects GuardDaemon, OverlayIpcServer, and desktop notifications to the UI."""

    def __init__(
        self,
        *,
        storage: Storage,
        checkin_manager: CheckinManager,
        notifier: NotificationService | None = None,
        on_tick_result: Callable[[DaemonTickResult], None] | None = None,
        on_guardian_updated: Callable[[BlockerConfig], None] | None = None,
        on_overlay_trigger: Callable[[OverlayTriggerPayload], None] | None = None,
        on_overlay_dismiss: Callable[[OverlayTriggerPayload], None] | None = None,
        ipc_socket_path: Path | str | None = None,
    ) -> None:
        self.storage = storage
        self.checkin_manager = checkin_manager
        self.notifier = notifier
        self._on_tick_result = on_tick_result
        self._on_guardian_updated = on_guardian_updated
        self._on_overlay_trigger = on_overlay_trigger
        self._on_overlay_dismiss = on_overlay_dismiss
        self._last_notified_window_key: str | None = None
        self._tick_counter = 0
        self._guardian_sync_inflight = False

        self.daemon = GuardDaemon(
            config_loader=self.storage.load_blocker_config,
            offered_loader=lambda: self.checkin_manager.state.prayers,
            onboarding_loader=self.storage.load_onboarding,
            on_overlay_trigger=self._handle_overlay_trigger,
            on_overlay_dismiss=self._handle_overlay_dismiss,
            on_tick=self._handle_tick,
            ipc_socket_path=ipc_socket_path,
            use_ipc=False,
        )
        self._ipc_server = OverlayIpcServer(
            self._handle_ipc_payload,
            socket_path=ipc_socket_path,
        )
        self._ipc_thread: threading.Thread | None = None
        self._ipc_loop: asyncio.AbstractEventLoop | None = None

    def _handle_overlay_trigger(self, payload: OverlayTriggerPayload) -> None:
        win_key = f"{payload.day_key}|{payload.prayer_name}|{payload.is_missed_lock}"
        if (
            self.notifier is not None
            and win_key != self._last_notified_window_key
            and payload.prayer_name
        ):
            self._last_notified_window_key = win_key
            try:
                self.notifier.send_prayer_notification(
                    payload.prayer_name,
                    play_sound=True,
                )
            except Exception:
                pass
        if self._on_overlay_trigger is not None:
            self._on_overlay_trigger(payload)

    def _handle_overlay_dismiss(self, payload: OverlayTriggerPayload) -> None:
        if self._on_overlay_dismiss is not None:
            self._on_overlay_dismiss(payload)

    def _handle_tick(self, result: DaemonTickResult) -> None:
        if self._on_tick_result is not None:
            self._on_tick_result(result)
        self._tick_counter += 1
        if self._tick_counter % 2 == 1:
            self._maybe_sync_guardian(result)

    def _maybe_sync_guardian(self, result: DaemonTickResult) -> None:
        if self._guardian_sync_inflight:
            return
        cfg = self.storage.load_blocker_config()
        if not cfg.guardian.profile_id:
            return
        self._guardian_sync_inflight = True

        def _worker() -> None:
            try:
                sync_guardian_status(cfg, result.status.evaluation)
                approvals, _requests = poll_and_apply_approvals(cfg)
                if approvals:
                    self.storage.save_blocker_config(cfg)
                    if self._on_guardian_updated is not None:
                        GLib.idle_add(lambda: (self._on_guardian_updated(cfg), False)[1])
            except (GuardianApiError, OSError):
                pass
            finally:
                self._guardian_sync_inflight = False

        threading.Thread(target=_worker, name="momen-guardian-sync", daemon=True).start()

    def _handle_ipc_payload(self, payload: OverlayTriggerPayload) -> None:
        if payload.action == "show":
            GLib.idle_add(lambda: (self._handle_overlay_trigger(payload), False)[1])
        else:
            GLib.idle_add(lambda: (self._handle_overlay_dismiss(payload), False)[1])

    def start(self, *, interval_seconds: int = 15, start_ipc: bool = True) -> None:
        self.daemon.start_glib(interval_seconds=interval_seconds)
        if start_ipc and self._ipc_thread is None:
            def _run_ipc() -> None:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                self._ipc_loop = loop
                try:
                    loop.run_until_complete(self._ipc_server.start())
                    loop.run_forever()
                except Exception:
                    pass
                finally:
                    try:
                        loop.run_until_complete(self._ipc_server.stop())
                    except Exception:
                        pass
                    loop.close()

            self._ipc_thread = threading.Thread(
                target=_run_ipc,
                name="momen-overlay-ipc",
                daemon=True,
            )
            self._ipc_thread.start()

    def stop(self) -> None:
        self.daemon.stop()
        if self._ipc_loop is not None:
            try:
                self._ipc_loop.call_soon_threadsafe(self._ipc_loop.stop)
            except Exception:
                pass
            self._ipc_loop = None
        self._ipc_thread = None


class AppShell(Adw.Bin):
    """Main desktop navigation shell: Adw.HeaderBar + Adw.ViewSwitcher + Adw.ViewStack."""

    def __init__(
        self,
        *,
        storage: Storage | None = None,
        checkin_manager: CheckinManager | None = None,
        onboarding: OnboardingState | None = None,
        blocker_config: BlockerConfig | None = None,
        hosts_blocker: HostsBlocker | None = None,
        on_restart_onboarding: Callable[[], None] | None = None,
        on_preview_overlay: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        ensure_shell_css()
        self.add_css_class("dark-theme")
        self.set_name("app-shell")

        self.toolbar_view = Adw.ToolbarView()
        self.set_child(self.toolbar_view)

        self.storage = storage or get_storage()
        self.checkin_manager = checkin_manager or CheckinManager(storage=self.storage)
        self.checkin_manager.load()
        self.onboarding = (
            onboarding if onboarding is not None else self.storage.load_onboarding()
        )
        self.blocker_config = (
            blocker_config
            if blocker_config is not None
            else self.storage.load_blocker_config()
        )
        self.hosts_blocker = hosts_blocker or HostsBlocker()
        self._on_restart_onboarding = on_restart_onboarding
        self._on_preview_overlay = on_preview_overlay

        # Top Adw.HeaderBar with centered Adw.ViewSwitcher
        self.header_bar = Adw.HeaderBar()
        self.header_bar.add_css_class("mp-headerbar")

        brand_title = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        brand_title.set_valign(Gtk.Align.CENTER)
        if ICON_PATH.exists():
            logo = Gtk.Image.new_from_file(str(ICON_PATH))
            logo.set_pixel_size(20)
            brand_title.append(logo)
        lbl = Gtk.Label(label=APP_NAME)
        lbl.add_css_class("mp-card-title")
        brand_title.append(lbl)
        self.header_bar.pack_start(brand_title)

        self.view_stack = Adw.ViewStack()
        self.view_stack.set_hexpand(True)
        self.view_stack.set_vexpand(True)

        self.view_switcher = Adw.ViewSwitcher()
        self.view_switcher.set_stack(self.view_stack)
        self.view_switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        self.header_bar.set_title_widget(self.view_switcher)

        self.daemon_status_btn = Gtk.Button(label="Guard: Paused")
        self.daemon_status_btn.add_css_class("mp-daemon-pill")
        self.daemon_status_btn.set_name("header-daemon-status-btn")
        self.daemon_status_btn.set_tooltip_text("Prayer Guard background status")
        self.daemon_status_btn.connect(
            "clicked", lambda _b: self.select_tab("blocker")
        )
        self.header_bar.pack_end(self.daemon_status_btn)
        self.toolbar_view.add_top_bar(self.header_bar)

        # Bottom Adw.ViewSwitcherBar for narrow/compact window widths
        self.switcher_bar = Adw.ViewSwitcherBar()
        self.switcher_bar.set_stack(self.view_stack)
        self.toolbar_view.add_bottom_bar(self.switcher_bar)

        # 5 Views in Adw.ViewStack
        self.home_view = HomeView(
            onboarding=self.onboarding,
            checkin_manager=self.checkin_manager,
            blocker_config=self.blocker_config,
            on_open_guard=lambda: self.select_tab("blocker"),
            on_state_changed=self._on_home_state_changed,
        )
        self.blocker_view = BlockerView(
            storage=self.storage,
            config=self.blocker_config,
            onboarding=self.onboarding,
            offered_prayers=self.checkin_manager.state.prayers,
            hosts_blocker=self.hosts_blocker,
            on_config_changed=self._on_blocker_config_changed,
            on_preview_overlay=self._handle_preview_overlay,
        )
        self.qibla_view = QiblaTimesView(self.onboarding)
        self.quran_view = QuranDhikrView()
        self.settings_view = SettingsView(
            onboarding=self.onboarding,
            on_save_onboarding=self._on_onboarding_updated,
            on_restart_onboarding=self._on_restart_onboarding,
        )

        self.view_stack.add_titled_with_icon(
            self.home_view, "home", "Home", "go-home-symbolic"
        )
        self.view_stack.add_titled_with_icon(
            self.blocker_view, "blocker", "Guard", "security-high-symbolic"
        )
        self.view_stack.add_titled_with_icon(
            self.qibla_view, "qibla", "Qibla", "find-location-symbolic"
        )
        self.view_stack.add_titled_with_icon(
            self.quran_view, "quran", "Qur’an", "accessories-dictionary-symbolic"
        )
        self.view_stack.add_titled_with_icon(
            self.settings_view, "settings", "Settings", "emblem-system-symbolic"
        )

        self.toolbar_view.set_content(self.view_stack)
        self.refresh_all()

    @property
    def active_tab(self) -> str:
        return self.view_stack.get_visible_child_name() or "home"

    def select_tab(self, name: str) -> None:
        """Switch the active Adw.ViewStack page ('home', 'blocker', 'qibla', 'quran', 'settings')."""
        self.view_stack.set_visible_child_name(name)

    def _handle_preview_overlay(self) -> None:
        if self._on_preview_overlay is not None:
            self._on_preview_overlay()

    def _on_home_state_changed(self) -> None:
        self.refresh_all()

    def _on_blocker_config_changed(self, config: BlockerConfig) -> None:
        self.blocker_config = config
        self.refresh_all()

    def _on_onboarding_updated(self, onboarding: OnboardingState) -> None:
        self.onboarding = onboarding
        self.storage.save_onboarding(onboarding)
        self.refresh_all()

    def refresh_all(self, now: datetime | None = None) -> None:
        """Synchronize Home, Blocker, Qibla, Settings, and the HeaderBar Guard pill."""
        offered = self.checkin_manager.state.prayers
        status = evaluate_enforcement(
            self.blocker_config,
            offered,
            coordinates=self.onboarding.coordinates,
            fiqh=self.onboarding.fiqh,
            calculation_method=self.onboarding.calculation_method,
            now=now,
        )
        self.home_view.refresh(
            onboarding=self.onboarding,
            blocker_config=self.blocker_config,
            evaluation=status.evaluation,
            now=now,
        )
        self.blocker_view.refresh(
            config=self.blocker_config,
            onboarding=self.onboarding,
            offered_prayers=offered,
            now=now,
        )
        self.qibla_view.refresh(self.onboarding)
        self.settings_view.refresh(self.onboarding)
        self._update_daemon_pill(status)

    def _update_daemon_pill(self, status: object) -> None:
        for cls in ("mp-daemon-pill-active", "mp-daemon-pill-alert"):
            self.daemon_status_btn.remove_css_class(cls)
        if not self.blocker_config.enabled:
            self.daemon_status_btn.set_label("Guard: Paused")
            return
        if getattr(status, "active_window", None) is not None:
            aw = getattr(status, "active_window")
            self.daemon_status_btn.set_label(
                f"{aw.prayer_label} ({aw.remaining_minutes}m)"
            )
            self.daemon_status_btn.add_css_class("mp-daemon-pill-alert")
        elif getattr(status, "is_locked_for_day", False):
            self.daemon_status_btn.set_label("Guard: Day Lock")
            self.daemon_status_btn.add_css_class("mp-daemon-pill-alert")
        elif getattr(status, "curfew_active", False):
            self.daemon_status_btn.set_label("Guard: Night Curfew")
            self.daemon_status_btn.add_css_class("mp-daemon-pill-alert")
        elif getattr(status, "bypass_active", False):
            self.daemon_status_btn.set_label("Guard: Bypass")
            self.daemon_status_btn.add_css_class("mp-daemon-pill-alert")
        else:
            self.daemon_status_btn.set_label("Guard: Armed")
            self.daemon_status_btn.add_css_class("mp-daemon-pill-active")


class MomenWindow(Adw.ApplicationWindow):
    """Top-level libadwaita ApplicationWindow hosting Flow -> AppShell + PrayerOverlay."""

    def __init__(
        self,
        *,
        application: Adw.Application | None = None,
        storage: Storage | None = None,
        start_daemon: bool = True,
        start_ipc: bool = True,
        reduced_motion: bool = False,
    ) -> None:
        super().__init__()
        if application is not None:
            self.set_application(application)

        ensure_shell_css()
        self.set_title(APP_NAME)
        self.set_default_size(980, 740)
        self.set_size_request(420, 620)
        self.set_name("momen-main-window")

        self.storage = storage or get_storage()
        self.onboarding = self.storage.load_onboarding()
        self.checkin_manager = CheckinManager(storage=self.storage)
        self.checkin_manager.load()
        self.blocker_config = self.storage.load_blocker_config()

        self.root_stack = Gtk.Stack()
        self.root_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.root_stack.set_transition_duration(250)
        self.root_stack.set_hexpand(True)
        self.root_stack.set_vexpand(True)

        # 1. Onboarding Flow surface (light theme)
        self.flow_view = FlowView(
            state=self.onboarding,
            on_finish=self._on_flow_finished,
            reduced_motion=reduced_motion,
        )
        self.root_stack.add_named(self.flow_view, "flow")

        # 2. Main Desktop AppShell surface (dark theme)
        self.app_shell = AppShell(
            storage=self.storage,
            checkin_manager=self.checkin_manager,
            onboarding=self.onboarding,
            blocker_config=self.blocker_config,
            on_restart_onboarding=self.show_flow,
            on_preview_overlay=self.show_prayer_overlay,
        )
        self.root_stack.add_named(self.app_shell, "shell")
        self.set_content(self.root_stack)

        # Responsive narrow-window breakpoint for ViewSwitcherBar
        breakpoint_cond = Adw.BreakpointCondition.parse("max-width: 680sp")
        bp = Adw.Breakpoint.new(breakpoint_cond)
        bp.add_setter(self.app_shell.switcher_bar, "reveal", True)
        bp.add_setter(self.app_shell.view_switcher, "visible", False)
        self.add_breakpoint(bp)

        # Background daemon + IPC + desktop notification hook
        notifier = NotificationService(gio_app=application)
        self.daemon_controller = DaemonStatusController(
            storage=self.storage,
            checkin_manager=self.checkin_manager,
            notifier=notifier,
            on_tick_result=self._on_daemon_tick,
            on_guardian_updated=self._on_daemon_guardian_updated,
            on_overlay_trigger=self._on_daemon_overlay_trigger,
            on_overlay_dismiss=self._on_daemon_overlay_dismiss,
        )
        self._overlay_window: PrayerOverlayWindow | None = None

        if self.onboarding.flow_completed:
            self.show_shell()
        else:
            self.show_flow()

        if start_daemon:
            self.daemon_controller.start(interval_seconds=15, start_ipc=start_ipc)

        self.connect("close-request", self._on_close_request)

    @property
    def current_surface(self) -> str:
        return self.root_stack.get_visible_child_name() or "flow"

    def show_flow(self) -> None:
        """Display the Splash / Onboarding Flow in light theme."""
        apply_theme(self, dark=False)
        self.root_stack.set_visible_child_name("flow")

    def show_shell(self) -> None:
        """Display the main Home / Blocker AppShell in dark theme."""
        apply_theme(self, dark=True)
        self.app_shell.refresh_all()
        self.root_stack.set_visible_child_name("shell")

    def _on_flow_finished(self, state: OnboardingState) -> None:
        state.flow_completed = True
        self.onboarding = state
        self.storage.save_onboarding(state)
        self.app_shell.onboarding = state
        self.show_shell()

    def _on_daemon_tick(self, result: DaemonTickResult) -> None:
        self.app_shell._update_daemon_pill(result.status)

    def _on_daemon_guardian_updated(self, cfg: BlockerConfig) -> None:
        self.blocker_config = cfg
        self.app_shell.blocker_config = cfg
        self.app_shell.refresh_all()

    def _on_daemon_overlay_trigger(self, payload: OverlayTriggerPayload) -> None:
        self.show_prayer_overlay(payload=payload)

    def _on_daemon_overlay_dismiss(self, _payload: OverlayTriggerPayload) -> None:
        if self._overlay_window is not None:
            self._overlay_window.close()
            self._overlay_window = None

    def show_prayer_overlay(
        self,
        *,
        payload: OverlayTriggerPayload | None = None,
        fullscreen: bool = True,
    ) -> PrayerOverlayWindow:
        """Open (or update) the full-screen Prayer Overlay window."""
        cfg = self.storage.load_blocker_config()
        if payload is None:
            status = evaluate_enforcement(
                cfg,
                self.checkin_manager.state.prayers,
                coordinates=self.onboarding.coordinates,
                fiqh=self.onboarding.fiqh,
                calculation_method=self.onboarding.calculation_method,
            )
            built = build_overlay_payload(status)
            if built.action == "show":
                payload = built
            else:
                payload = OverlayTriggerPayload(
                    action="show",
                    title="Prayer Pause Preview",
                    message=(
                        "During an active prayer window, Momen Pro gently pauses "
                        "distracting apps and invites you to offer Salah."
                    ),
                    badge="PRAYER GUARD • PREVIEW",
                    prayer_name=PrayerName.ZUHR.value,
                    prayer_label="Dhuhr",
                    remaining_minutes=cfg.window_minutes,
                )

        if self._overlay_window is None:
            self._overlay_window = PrayerOverlayWindow(
                application=self.get_application(),  # type: ignore[arg-type]
                payload=payload,
                blocker_config=cfg,
                on_prayer_confirmed=self._on_overlay_prayer_confirmed,
                on_bypass_granted=self._on_overlay_bypass_granted,
                fullscreen=fullscreen,
            )
            self._overlay_window.set_transient_for(self)
            self._overlay_window.connect(
                "close-request", lambda _w: self._clear_overlay_ref()
            )
        else:
            self._overlay_window.update_payload(payload, cfg)

        self._overlay_window.show_overlay()
        return self._overlay_window

    def _clear_overlay_ref(self) -> bool:
        self._overlay_window = None
        return False

    def _on_overlay_prayer_confirmed(self, prayer_name: PrayerName) -> None:
        self.checkin_manager.mark_prayer_offered(prayer_name)
        self.app_shell.refresh_all()

    def _on_overlay_bypass_granted(self, updated_cfg: BlockerConfig) -> None:
        self.blocker_config = updated_cfg
        self.storage.save_blocker_config(updated_cfg)
        self.app_shell.blocker_config = updated_cfg
        self.app_shell.refresh_all()

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        self.daemon_controller.stop()
        return False
