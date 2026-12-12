"""Step 5: Missed Prayers / Qadha Intention (MissedPrayersStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import MISSED_PRAYERS_QUICK_PILLS as QUICK_PILLS
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep


class MissedPrayersStep(BaseStep):
    """Step 5 of 7: Missed prayers count and gentle daily Qadha intention."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._updating = False
        self._pill_buttons: dict[str, Gtk.Button] = {}

        self.content_box.append(
            QuranicReflection(
                arabic_text="لَا تَقْنَطُوا مِن رَّحْمَةِ اللَّهِ",
                reference="Surah Az-Zumar · 39:53 · excerpt",
                translation="“Do not despair of the mercy of Allah.”",
            )
        )

        q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        q_box.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="Do you have prayers to make up?")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(label="A fresh beginning with gentle intentions.")
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        q_box.append(title)
        q_box.append(sub)
        self.content_box.append(q_box)

        beat = self.register_beat(StageBeat(beat=2, spacing=8))

        input_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        input_card.add_css_class("flow-input-card")

        self.entry = Gtk.Entry()
        self.entry.add_css_class("flow-clean-entry")
        self.entry.set_name("missed-prayers-input")
        self.entry.set_hexpand(True)
        self.entry.set_max_length(5)
        self.entry.set_placeholder_text("0")
        self.entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.entry.connect("changed", self._on_entry_changed)

        suffix = Gtk.Label(label="prayers")
        suffix.add_css_class("subheading")

        input_card.append(self.entry)
        input_card.append(suffix)
        beat.append(input_card)

        pills_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pills_row.set_homogeneous(True)
        for pill in QUICK_PILLS:
            btn = Gtk.Button(label=pill)
            btn.connect("clicked", self._on_quick_pill, pill)
            pills_row.append(btn)
            self._pill_buttons[pill] = btn
        beat.append(pills_row)

        self.not_sure_btn = Gtk.Button()
        self.not_sure_btn.set_name("missed-not-sure-btn")
        self.not_sure_btn.connect("clicked", self._on_toggle_not_sure)

        ns_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ns_icon = Gtk.Label(label="♡")
        ns_lbl = Gtk.Label(label="I'm not sure / Starting fresh")
        ns_lbl.set_hexpand(True)
        ns_lbl.set_halign(Gtk.Align.START)

        self._ns_circle = Gtk.Box()
        self._ns_circle.set_valign(Gtk.Align.CENTER)
        self._ns_check = Gtk.Label(label="✓")
        self._ns_check.set_visible(False)
        self._ns_circle.append(self._ns_check)

        ns_row.append(ns_icon)
        ns_row.append(ns_lbl)
        ns_row.append(self._ns_circle)
        self.not_sure_btn.set_child(ns_row)
        beat.append(self.not_sure_btn)

        banner = Gtk.Label(
            label="Every prayer completed is barakah. Take it one day at a time."
        )
        banner.add_css_class("flow-guidance-banner")
        banner.set_justify(Gtk.Justification.CENTER)
        banner.set_wrap(True)
        beat.append(banner)

        self.content_box.append(beat)
        self.on_enter()

    def _apply_missed(self, count: int) -> None:
        self.state.missed_prayers = max(0, count)
        self.state.missed_not_sure = False
        if self.state.missed_prayers > 0:
            self.state.target_qadha = max(1, self.state.target_qadha)
        else:
            self.state.target_qadha = 0

    def _on_quick_pill(self, _btn: Gtk.Button, pill: str) -> None:
        num = int("".join(ch for ch in pill if ch.isdigit()) or "0")
        self._apply_missed(num)
        self._refresh()

    def _on_toggle_not_sure(self, _btn: Gtk.Button) -> None:
        nxt = not self.state.missed_not_sure
        self.state.missed_not_sure = nxt
        if nxt:
            self.state.target_qadha = 0
        elif self.state.missed_prayers > 0:
            self.state.target_qadha = max(1, self.state.target_qadha)
        self._refresh()

    def _on_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        raw = entry.get_text()
        digits = "".join(ch for ch in raw if ch.isdigit())
        val = int(digits) if digits else 0
        self._apply_missed(val)
        self._refresh_visuals_only()

    def on_enter(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._updating = True
        try:
            if self.state.missed_not_sure:
                self.entry.set_text("")
                self.entry.set_placeholder_text("Starting fresh")
            elif self.state.missed_prayers > 0:
                self.entry.set_text(str(self.state.missed_prayers))
                self.entry.set_placeholder_text("0")
            else:
                self.entry.set_text("")
                self.entry.set_placeholder_text("0")
        finally:
            self._updating = False
        self._refresh_visuals_only()

    def _refresh_visuals_only(self) -> None:
        not_sure = self.state.missed_not_sure
        missed = self.state.missed_prayers

        for pill, btn in self._pill_buttons.items():
            pill_num = int("".join(ch for ch in pill if ch.isdigit()) or "0")
            active = not not_sure and missed == pill_num
            btn.remove_css_class("flow-quick-pill")
            btn.remove_css_class("flow-quick-pill-active")
            btn.add_css_class(
                "flow-quick-pill-active" if active else "flow-quick-pill"
            )

        self.not_sure_btn.remove_css_class("flow-option-card")
        self.not_sure_btn.remove_css_class("flow-option-card-active")
        self.not_sure_btn.add_css_class(
            "flow-option-card-active" if not_sure else "flow-option-card"
        )
        self._ns_circle.remove_css_class("flow-check-circle")
        self._ns_circle.remove_css_class("flow-check-circle-active")
        self._ns_circle.add_css_class(
            "flow-check-circle-active" if not_sure else "flow-check-circle"
        )
        self._ns_check.set_visible(not_sure)
