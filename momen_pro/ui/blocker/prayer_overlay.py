"""Full-screen GTK4 Prayer Overlay shown during active prayer windows."""

from __future__ import annotations

import time
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from momen_pro.blocker.daemon import OverlayTriggerPayload
from momen_pro.blocker.guardian_client import verify_and_unlock
from momen_pro.models import (
    BlockerConfig,
    GuardianActionType,
    PrayerName,
)
from momen_pro.ui.flow.graphics import ArchWatermark

_HOLD_MS = 1400


class PrayerOverlayWindow(Adw.Window):
    """Full-screen sacred pause overlay with hold-to-confirm & Guardian bypass."""

    def __init__(
        self,
        *,
        application: Adw.Application | None = None,
        payload: OverlayTriggerPayload | None = None,
        blocker_config: BlockerConfig | None = None,
        on_prayer_confirmed: Callable[[PrayerName], None] | None = None,
        on_bypass_granted: Callable[[BlockerConfig], None] | None = None,
        fullscreen: bool = True,
        hold_duration_ms: int = _HOLD_MS,
    ) -> None:
        super().__init__()
        if application is not None:
            self.set_application(application)

        self.set_title("Momen Pro — Time for Prayer")
        self.set_default_size(960, 720)
        self.set_modal(True)
        self.add_css_class("blocker-overlay")
        self.set_name("prayer-overlay-window")

        self._payload = payload or OverlayTriggerPayload(
            action="show",
            title="Time for Prayer",
            message=(
                "Distracting apps and websites are paused for your prayer window. "
                "Take a quiet moment to offer Salah before returning."
            ),
            badge="PRAYER WINDOW ACTIVE",
            prayer_name=PrayerName.ZUHR.value,
            prayer_label="Dhuhr",
            remaining_minutes=30,
        )
        self._blocker_config = blocker_config or BlockerConfig()
        self._on_prayer_confirmed = on_prayer_confirmed
        self._on_bypass_granted = on_bypass_granted
        self._fullscreen_on_present = fullscreen
        self._hold_duration_ms = max(50, int(hold_duration_ms))

        self._hold_progress = 0.0
        self._holding = False
        self._completed = False
        self._hold_start = 0.0
        self._tick_id: int | None = None

        overlay_root = Gtk.Overlay()
        overlay_root.set_hexpand(True)
        overlay_root.set_vexpand(True)
        overlay_root.set_child(ArchWatermark(has_inner_dashed=True))

        center_clamp = Adw.Clamp()
        center_clamp.set_maximum_size(540)
        center_clamp.set_valign(Gtk.Align.CENTER)
        center_clamp.set_halign(Gtk.Align.CENTER)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        card.add_css_class("blocker-card")
        card.set_margin_start(24)
        card.set_margin_end(24)
        card.set_margin_top(24)
        card.set_margin_bottom(24)

        self.badge_label = Gtk.Label()
        self.badge_label.add_css_class("status-badge-gold")
        self.badge_label.set_halign(Gtk.Align.CENTER)
        card.append(self.badge_label)

        self.title_label = Gtk.Label()
        self.title_label.add_css_class("mp-overlay-title")
        self.title_label.set_justify(Gtk.Justification.CENTER)
        self.title_label.set_wrap(True)
        card.append(self.title_label)

        self.message_label = Gtk.Label()
        self.message_label.add_css_class("mp-muted-caption")
        self.message_label.set_justify(Gtk.Justification.CENTER)
        self.message_label.set_wrap(True)
        card.append(self.message_label)

        self.countdown_label = Gtk.Label()
        self.countdown_label.add_css_class("mp-gold-caption")
        self.countdown_label.set_justify(Gtk.Justification.CENTER)
        card.append(self.countdown_label)

        # Quranic reflection box
        ayah_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ayah_box.add_css_class("mp-ayah-box")

        arabic = Gtk.Label(label="أَلَمْ يَعْلَم بِأَنَّ اللَّهَ يَرَىٰ")
        arabic.add_css_class("mp-ayah-arabic")
        arabic.set_justify(Gtk.Justification.CENTER)
        arabic.set_wrap(True)
        ayah_box.append(arabic)

        translation = Gtk.Label(label="“Does he not know that Allah sees?”")
        translation.add_css_class("mp-ayah-translation")
        translation.set_justify(Gtk.Justification.CENTER)
        translation.set_wrap(True)
        ayah_box.append(translation)

        ref = Gtk.Label(label="Surah Al-‘Alaq · 96:14")
        ref.add_css_class("gold-pill")
        ref.set_halign(Gtk.Align.CENTER)
        ayah_box.append(ref)
        card.append(ayah_box)

        # Hold-to-confirm primary button
        self.hold_overlay = Gtk.Overlay()
        self.hold_overlay.add_css_class("mp-hold-container")

        self.hold_progress_bar = Gtk.ProgressBar()
        self.hold_progress_bar.add_css_class("mp-hold-progress")
        self.hold_progress_bar.set_fraction(0.0)
        self.hold_progress_bar.set_can_target(False)
        self.hold_overlay.set_child(self.hold_progress_bar)

        self.confirm_button = Gtk.Button()
        self.confirm_button.add_css_class("mp-hold-button")
        self.confirm_button.set_name("overlay-hold-prayed-btn")
        self.confirm_lbl = Gtk.Label(label="Hold: I Have Prayed")
        self.confirm_lbl.add_css_class("mp-hold-btn-title")
        self.confirm_button.set_child(self.confirm_lbl)

        gesture = Gtk.GestureClick.new()
        gesture.set_button(0)
        gesture.connect("pressed", lambda _g, _n, _x, _y: self.start_hold())
        gesture.connect("released", lambda _g, _n, _x, _y: self.cancel_hold())
        gesture.connect("cancel", lambda _g, _s: self.cancel_hold())
        self.confirm_button.add_controller(gesture)

        self.hold_overlay.add_overlay(self.confirm_button)
        card.append(self.hold_overlay)

        self.hold_hint_label = Gtk.Label(label="Press & hold to confirm prayer and unlock")
        self.hold_hint_label.add_css_class("mp-muted-caption")
        self.hold_hint_label.set_justify(Gtk.Justification.CENTER)
        card.append(self.hold_hint_label)

        # Emergency Guardian unlock section
        self.emergency_expander = Gtk.Expander(label="Emergency Guardian Unlock")
        self.emergency_expander.set_name("overlay-emergency-expander")

        em_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        em_box.set_margin_top(8)

        em_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.guardian_key_entry = Gtk.Entry()
        self.guardian_key_entry.set_hexpand(True)
        self.guardian_key_entry.set_placeholder_text("Friend Key (MP-…), Code, or PIN")
        self.guardian_key_entry.set_name("overlay-guardian-key-input")
        self.guardian_key_entry.connect("activate", lambda _e: self._attempt_emergency_unlock())
        em_row.append(self.guardian_key_entry)

        self.unlock_btn = Gtk.Button(label="Unlock 15m")
        self.unlock_btn.add_css_class("mp-gold-small-btn")
        self.unlock_btn.set_name("overlay-guardian-unlock-btn")
        self.unlock_btn.connect("clicked", lambda _b: self._attempt_emergency_unlock())
        em_row.append(self.unlock_btn)
        em_box.append(em_row)

        self.emergency_feedback = Gtk.Label(label="")
        self.emergency_feedback.add_css_class("mp-gold-caption")
        self.emergency_feedback.set_xalign(0.0)
        self.emergency_feedback.set_wrap(True)
        self.emergency_feedback.set_visible(False)
        em_box.append(self.emergency_feedback)

        # Allow dismissing preview if no Guardian lock is configured
        self.dismiss_btn = Gtk.Button(label="Dismiss Preview")
        self.dismiss_btn.add_css_class("flat")
        self.dismiss_btn.set_name("overlay-dismiss-btn")
        self.dismiss_btn.connect("clicked", lambda _b: self.close())
        em_box.append(self.dismiss_btn)

        self.emergency_expander.set_child(em_box)
        card.append(self.emergency_expander)

        center_clamp.set_child(card)
        overlay_root.add_overlay(center_clamp)
        self.set_content(overlay_root)

        self.connect("close-request", self._on_close_request)
        self.update_payload(self._payload, self._blocker_config)

    @property
    def payload(self) -> OverlayTriggerPayload:
        return self._payload

    def update_payload(
        self,
        payload: OverlayTriggerPayload,
        blocker_config: BlockerConfig | None = None,
    ) -> None:
        self._payload = payload
        if blocker_config is not None:
            self._blocker_config = blocker_config
        self._completed = False
        self._holding = False
        self._hold_progress = 0.0
        self.hold_progress_bar.set_fraction(0.0)
        self.confirm_button.remove_css_class("mp-hold-button-complete")

        self.badge_label.set_text(payload.badge or "PRAYER WINDOW ACTIVE")
        self.title_label.set_text(payload.title or "Time for Prayer")
        self.message_label.set_text(
            payload.message
            or "Take a peaceful moment to offer Salah before resuming your desktop."
        )

        prayer_label = payload.prayer_label or "Prayer"
        self.confirm_lbl.set_text(f"Hold: I have prayed {prayer_label}")

        allow_prayer_checkin = not payload.is_missed_lock and not (
            payload.badge or ""
        ).startswith("NIGHT CURFEW")
        self.hold_overlay.set_visible(allow_prayer_checkin)
        self.hold_hint_label.set_visible(allow_prayer_checkin)

        if payload.is_missed_lock:
            self.countdown_label.set_text("Whole-day accountability lock active until midnight")
        elif (payload.badge or "").startswith("NIGHT CURFEW"):
            hrs, mins = divmod(max(1, payload.remaining_minutes), 60)
            rem_txt = f"{hrs}h {mins}m" if hrs else f"{mins}m"
            self.countdown_label.set_text(f"Night Curfew active — {rem_txt} until Fajr")
        elif payload.remaining_minutes > 0:
            self.countdown_label.set_text(
                f"{payload.remaining_minutes} minutes remaining in this prayer window"
            )
        else:
            self.countdown_label.set_text("")

        has_lock = bool(self._blocker_config.guardian.secret_key_hash)
        self.dismiss_btn.set_visible(not has_lock)

    def show_overlay(self) -> None:
        """Present the overlay (fullscreen when enabled)."""
        if self._fullscreen_on_present:
            self.fullscreen()
        self.present()

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        return False

    def start_hold(self) -> None:
        if self._completed or self._holding:
            return
        self._holding = True
        self._hold_start = time.monotonic()
        self._tick_id = GLib.timeout_add(16, self._on_hold_tick)

    def _on_hold_tick(self) -> bool:
        if not self._holding or self._completed:
            self._tick_id = None
            return GLib.SOURCE_REMOVE
        elapsed_ms = (time.monotonic() - self._hold_start) * 1000.0
        self._hold_progress = min(1.0, max(0.0, elapsed_ms / self._hold_duration_ms))
        self.hold_progress_bar.set_fraction(self._hold_progress)
        self.confirm_lbl.set_text(f"Holding… {round(self._hold_progress * 100)}%")
        if self._hold_progress >= 1.0:
            self._tick_id = None
            self.complete_hold()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def cancel_hold(self) -> None:
        if self._completed:
            return
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        self._holding = False
        self._hold_progress = 0.0
        self.hold_progress_bar.set_fraction(0.0)
        prayer_label = self._payload.prayer_label or "Prayer"
        self.confirm_lbl.set_text(f"Hold: I have prayed {prayer_label}")
        self.hold_hint_label.set_text("Hold until full to confirm")

    def complete_hold(self) -> None:
        if self._completed:
            return
        self._holding = False
        self._completed = True
        self._hold_progress = 1.0
        self.hold_progress_bar.set_fraction(1.0)
        self.confirm_button.add_css_class("mp-hold-button-complete")
        self.confirm_lbl.set_text("✓ Alhamdulillah · Prayer Recorded")

        prayer_name = self._resolve_prayer_name()
        if self._on_prayer_confirmed is not None and prayer_name is not None:
            self._on_prayer_confirmed(prayer_name)
        self.close()

    def _resolve_prayer_name(self) -> PrayerName | None:
        raw = self._payload.prayer_name
        if not raw:
            return PrayerName.ZUHR
        try:
            return PrayerName(raw)
        except ValueError:
            return PrayerName.ZUHR

    def _attempt_emergency_unlock(self) -> bool:
        code = self.guardian_key_entry.get_text().strip()
        ok, msg = verify_and_unlock(
            self._blocker_config,
            code,
            action=GuardianActionType.EMERGENCY_BYPASS,
            duration_minutes=15,
        )
        self.emergency_feedback.set_text(msg)
        self.emergency_feedback.set_visible(True)
        if ok:
            self.guardian_key_entry.set_text("")
            if self._on_bypass_granted is not None:
                self._on_bypass_granted(self._blocker_config)
            self.close()
        return ok
