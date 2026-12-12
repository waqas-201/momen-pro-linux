"""Home screen surface displaying today's Intentions, Prayer Timeline, and Streak."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from momen_pro.blocker.schedule import remaining_bypass_minutes
from momen_pro.core.checkins import CheckinManager, format_day
from momen_pro.models import (
    BlockerConfig,
    IntentionKey,
    OnboardingState,
    PrayerName,
    ScheduleEvaluation,
)
from momen_pro.ui.home.intention_cards import build_intention_card
from momen_pro.ui.home.prayer_card import InteractivePrayerCard
from momen_pro.ui.home.stats_card import PrayerStatsCard


class HomeView(Gtk.ScrolledWindow):
    """Daily living surface showing Intentions, InteractivePrayerCard, and stats."""

    def __init__(
        self,
        *,
        onboarding: OnboardingState,
        checkin_manager: CheckinManager,
        blocker_config: BlockerConfig | None = None,
        evaluation: ScheduleEvaluation | None = None,
        on_open_guard: Callable[[], None] | None = None,
        on_state_changed: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_css_class("home-surface")
        self.set_name("home-screen")

        self.onboarding = onboarding
        self.checkin_manager = checkin_manager
        self.blocker_config = blocker_config or BlockerConfig()
        self.evaluation = evaluation
        self._on_open_guard = on_open_guard
        self._on_state_changed = on_state_changed

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        clamp.set_tightening_threshold(460)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.body.set_margin_top(20)
        self.body.set_margin_bottom(32)
        self.body.set_margin_start(20)
        self.body.set_margin_end(20)

        # Header: date kicker + Assalamu 'alaykum greeting
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.date_label = Gtk.Label(label=format_day().upper())
        self.date_label.add_css_class("mp-gold-kicker")
        self.date_label.set_xalign(0.0)
        header.append(self.date_label)

        self.greeting_label = Gtk.Label()
        self.greeting_label.add_css_class("mp-home-greeting")
        self.greeting_label.set_xalign(0.0)
        self.greeting_label.set_wrap(True)
        header.append(self.greeting_label)
        self.body.append(header)

        # Guard status strip (clickable -> switches to Prayer Guard tab)
        self.guard_strip_btn = Gtk.Button()
        self.guard_strip_btn.add_css_class("mp-guard-strip")
        self.guard_strip_btn.set_name("home-guard-strip")
        self.guard_strip_btn.connect("clicked", self._handle_open_guard)

        strip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        strip_row.set_valign(Gtk.Align.CENTER)
        self.guard_icon = Gtk.Image.new_from_icon_name("security-high-symbolic")
        self.guard_icon.set_pixel_size(18)
        strip_row.append(self.guard_icon)

        strip_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        strip_col.set_hexpand(True)
        self.guard_title_label = Gtk.Label()
        self.guard_title_label.add_css_class("mp-card-title")
        self.guard_title_label.set_xalign(0.0)
        strip_col.append(self.guard_title_label)

        self.guard_detail_label = Gtk.Label()
        self.guard_detail_label.add_css_class("mp-muted-caption")
        self.guard_detail_label.set_xalign(0.0)
        strip_col.append(self.guard_detail_label)
        strip_row.append(strip_col)

        chevron = Gtk.Image.new_from_icon_name("go-next-symbolic")
        chevron.set_pixel_size(16)
        strip_row.append(chevron)
        self.guard_strip_btn.set_child(strip_row)
        self.body.append(self.guard_strip_btn)

        # Today's Intentions summary card
        summary_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        summary_card.add_css_class("dark-card-elevated")
        summary_card.set_name("home-summary-card")

        summary_kicker = Gtk.Label(label="TODAY’S INTENTIONS")
        summary_kicker.add_css_class("mp-gold-kicker")
        summary_kicker.set_xalign(0.0)
        summary_card.append(summary_kicker)

        self.summary_value_label = Gtk.Label()
        self.summary_value_label.add_css_class("mp-summary-value")
        self.summary_value_label.set_xalign(0.0)
        summary_card.append(self.summary_value_label)

        self.summary_progress = Gtk.ProgressBar()
        self.summary_progress.add_css_class("mp-summary-progress")
        summary_card.append(self.summary_progress)

        self.summary_note_label = Gtk.Label()
        self.summary_note_label.add_css_class("mp-muted-caption")
        self.summary_note_label.set_xalign(0.0)
        self.summary_note_label.set_wrap(True)
        summary_card.append(self.summary_note_label)
        self.body.append(summary_card)

        # Interactive Prayer Card
        self.prayer_card = InteractivePrayerCard(
            offered_prayers=self.checkin_manager.state.prayers,
            coordinates=self.onboarding.coordinates,
            fiqh=self.onboarding.fiqh,
            calculation_method=self.onboarding.calculation_method,
            on_toggle_prayer=self._on_toggle_prayer,
        )
        self.body.append(self.prayer_card)

        # Container for Darood, Dhikr, Qur'an, Qadha intention cards
        self.intentions_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.body.append(self.intentions_box)

        # Weekly stats & streak card
        self.stats_card = PrayerStatsCard()
        self.body.append(self.stats_card)

        # Footnote quote
        footnote = Gtk.Label(
            label="“Every deed done consistently, even if small, is beloved to Allah.”"
        )
        footnote.add_css_class("mp-footnote-quote")
        footnote.set_justify(Gtk.Justification.CENTER)
        footnote.set_wrap(True)
        footnote.set_margin_top(6)
        self.body.append(footnote)

        clamp.set_child(self.body)
        self.set_child(clamp)

        self.refresh()

    def _handle_open_guard(self, _btn: Gtk.Button) -> None:
        if self._on_open_guard is not None:
            self._on_open_guard()

    def _on_toggle_prayer(self, prayer: PrayerName) -> None:
        self.checkin_manager.toggle_prayer(prayer)
        self.refresh()
        if self._on_state_changed is not None:
            self._on_state_changed()

    def _on_add_darood(self, delta: int) -> None:
        self.checkin_manager.add_darood(delta)
        self.refresh()
        if self._on_state_changed is not None:
            self._on_state_changed()

    def _on_toggle_routine(self, routine: str) -> None:
        self.checkin_manager.toggle_routine(routine)
        self.refresh()
        if self._on_state_changed is not None:
            self._on_state_changed()

    def _on_add_quran(self, delta: int) -> None:
        self.checkin_manager.add_quran(delta)
        self.refresh()
        if self._on_state_changed is not None:
            self._on_state_changed()

    def _on_add_qadha(self, delta: int) -> None:
        self.checkin_manager.add_qadha(delta)
        self.refresh()
        if self._on_state_changed is not None:
            self._on_state_changed()

    def refresh(
        self,
        *,
        onboarding: OnboardingState | None = None,
        blocker_config: BlockerConfig | None = None,
        evaluation: ScheduleEvaluation | None = None,
        now: datetime | None = None,
    ) -> None:
        """Recompute Intentions, Prayer Card, Guard Strip, and Weekly Stats."""
        if onboarding is not None:
            self.onboarding = onboarding
        if blocker_config is not None:
            self.blocker_config = blocker_config
        if evaluation is not None:
            self.evaluation = evaluation

        self.date_label.set_text(format_day(now).upper())
        name = self.onboarding.user_name.strip()
        self.greeting_label.set_text(
            f"Assalāmu ‘alaykum, {name}" if name else "Assalāmu ‘alaykum"
        )

        self._update_guard_strip()

        intentions = self.checkin_manager.evaluate_intentions(self.onboarding, now=now)
        kept = sum(1 for item in intentions if item.kept)
        total = len(intentions)
        self.summary_value_label.set_text(f"{kept} of {total} kept")
        self.summary_progress.set_fraction(kept / float(total) if total > 0 else 0.0)
        complete = total > 0 and kept == total
        self.summary_note_label.set_text(
            "Every Intention kept today. Alhamdulillah."
            if complete
            else "A Day ends at local midnight, so this begins again tomorrow."
        )

        checkin = self.checkin_manager.state
        self.prayer_card.refresh(
            offered_prayers=checkin.prayers,
            coordinates=self.onboarding.coordinates,
            fiqh=self.onboarding.fiqh,
            calculation_method=self.onboarding.calculation_method,
            now=now,
        )

        # Rebuild intention cards (other than Prayer)
        while child := self.intentions_box.get_first_child():
            self.intentions_box.remove(child)

        for intention in intentions:
            if intention.key == IntentionKey.PRAYER:
                continue
            card = build_intention_card(
                intention,
                checkin,
                on_add_darood=self._on_add_darood,
                on_toggle_routine=self._on_toggle_routine,
                on_add_quran=self._on_add_quran,
                on_add_qadha=self._on_add_qadha,
            )
            self.intentions_box.append(card)

        stats = self.checkin_manager.get_stats(
            self.onboarding,
            streak_threshold=max(1, self.onboarding.target_prayers),
            now=now,
        )
        self.stats_card.update_stats(
            streak_days=stats.streak_days,
            weekly_progress=stats.weekly_progress,
        )

    def _update_guard_strip(self) -> None:
        cfg = self.blocker_config
        ev = self.evaluation
        bypass_min = remaining_bypass_minutes(cfg.guardian.temporary_bypass_until_ms)
        apps_count = len(cfg.blocked_apps)
        sites_count = sum(1 for s in cfg.blocked_websites if s.enabled)
        target_summary = f"{apps_count} apps · {sites_count} sites"

        self.guard_strip_btn.remove_css_class("mp-guard-strip-gold")
        self.guard_strip_btn.remove_css_class("mp-guard-strip-alert")

        if not cfg.enabled:
            self.guard_title_label.set_text("Prayer Guard is paused")
            self.guard_detail_label.set_text(f"{target_summary} · Click to arm")
            self.guard_icon.set_from_icon_name("security-low-symbolic")
            return

        if bypass_min > 0:
            self.guard_strip_btn.add_css_class("mp-guard-strip-gold")
            self.guard_title_label.set_text(f"Emergency bypass ({bypass_min}m left)")
            self.guard_detail_label.set_text("Friend-verified temporary access active")
            self.guard_icon.set_from_icon_name("changes-allow-symbolic")
            return

        if ev is not None and ev.is_locked_for_day:
            self.guard_strip_btn.add_css_class("mp-guard-strip-alert")
            missed = ", ".join(ev.missed_prayer_labels) or "Prayer"
            self.guard_title_label.set_text(f"Whole-day lock ({missed} missed)")
            self.guard_detail_label.set_text(f"{target_summary} locked until midnight")
            self.guard_icon.set_from_icon_name("dialog-warning-symbolic")
            return

        if ev is not None and ev.active_window is not None:
            self.guard_strip_btn.add_css_class("mp-guard-strip-gold")
            aw = ev.active_window
            self.guard_title_label.set_text(
                f"{aw.prayer_label} window active ({aw.remaining_minutes}m left)"
            )
            self.guard_detail_label.set_text(f"{target_summary} locked during prayer")
            self.guard_icon.set_from_icon_name("alarm-symbolic")
            return

        self.guard_title_label.set_text(
            f"Prayer Guard active · {cfg.window_minutes}m window"
        )
        self.guard_detail_label.set_text(f"{target_summary} guarded")
        self.guard_icon.set_from_icon_name("security-high-symbolic")
