"""Step 1: Daily Prayer Intention (PrayersStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import (
    PRAYER_TARGET_OPTIONS,
    QURANIC_REFLECTIONS,
    PrayerTargetOption,
)
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep


class PrayersStep(BaseStep):
    """Step 1 of 7: Select daily prayer intention floor."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._cards: dict[int, tuple[Gtk.Button, Gtk.Box, Gtk.Label]] = {}

        refl = QURANIC_REFLECTIONS["prayers"]
        self.content_box.append(
            QuranicReflection(
                arabic_text=refl.arabic_text,
                reference=refl.reference,
                translation=refl.translation,
            )
        )

        q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        q_box.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="Set your daily prayer intention")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(
            label="Commit to a daily foundation. Aim for all five, or begin at your pace."
        )
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        q_box.append(title)
        q_box.append(sub)
        self.content_box.append(q_box)

        beat = self.register_beat(StageBeat(beat=2, spacing=8))
        for opt in PRAYER_TARGET_OPTIONS:
            btn = Gtk.Button()
            btn.set_name(f"prayer-option-{opt.count_key}")
            btn.connect("clicked", self._on_select, opt)

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_hexpand(True)

            badge = Gtk.Label(label=str(opt.target))
            badge.add_css_class("flow-target-badge")
            badge.set_valign(Gtk.Align.CENTER)
            badge.set_halign(Gtk.Align.CENTER)

            text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text_col.set_hexpand(True)
            text_col.set_valign(Gtk.Align.CENTER)

            lbl = Gtk.Label(label=opt.label)
            lbl.add_css_class("card-option-label")
            lbl.set_halign(Gtk.Align.START)
            sub_lbl = Gtk.Label(label=opt.sublabel)
            sub_lbl.add_css_class("subheading")
            sub_lbl.set_halign(Gtk.Align.START)
            text_col.append(lbl)
            text_col.append(sub_lbl)

            check_circle = Gtk.Box()
            check_circle.set_valign(Gtk.Align.CENTER)
            check_circle.set_halign(Gtk.Align.CENTER)
            check_lbl = Gtk.Label(label="✓")
            check_lbl.set_visible(False)
            check_circle.append(check_lbl)

            row.append(badge)
            row.append(text_col)
            row.append(check_circle)
            btn.set_child(row)

            beat.append(btn)
            self._cards[opt.target] = (btn, check_circle, check_lbl)

        self.content_box.append(beat)
        self.on_enter()

    def _on_select(self, _btn: Gtk.Button, opt: PrayerTargetOption) -> None:
        self.select_option(opt.target)

    def select_option(self, target: int) -> None:
        for opt in PRAYER_TARGET_OPTIONS:
            if opt.target == target:
                self.state.target_prayers = opt.target
                self.state.daily_prayers_count = opt.count_key
                break
        self._refresh()

    def on_enter(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        selected = self.state.target_prayers
        for target, (btn, circle, check_lbl) in self._cards.items():
            is_active = selected == target
            btn.remove_css_class("flow-option-card")
            btn.remove_css_class("flow-option-card-active")
            btn.add_css_class(
                "flow-option-card-active" if is_active else "flow-option-card"
            )
            circle.remove_css_class("flow-check-circle")
            circle.remove_css_class("flow-check-circle-active")
            circle.add_css_class(
                "flow-check-circle-active" if is_active else "flow-check-circle"
            )
            check_lbl.set_visible(is_active)
