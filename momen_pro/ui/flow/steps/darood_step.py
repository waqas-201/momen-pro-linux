"""Step 2: Daily Darood Intention (DaroodStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import DAROOD_QUICK_PILLS as QUICK_PILLS
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep


class DaroodStep(BaseStep):
    """Step 2 of 7: Daily Darood o Salam recitation target."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._updating = False
        self._pill_buttons: dict[str, Gtk.Button] = {}

        self.content_box.append(
            QuranicReflection(
                arabic_text="إِنَّ اللَّهَ وَمَلَائِكَتَهُ يُصَلُّونَ عَلَى النَّبِيِّ",
                reference="Surah Al-Ahzab · 33:56 · excerpt",
                translation="“Indeed, Allah confers blessing upon the Prophet, and His angels [ask Him to do so].”",
            )
        )

        q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        q_box.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="Set your daily Darood intention")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(label="Choose your daily recitation target or begin fresh.")
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        q_box.append(title)
        q_box.append(sub)
        self.content_box.append(q_box)

        beat = self.register_beat(StageBeat(beat=2, spacing=10))

        # Stepper + Entry Card
        input_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        input_card.add_css_class("flow-input-card")

        self.minus_btn = Gtk.Button(label="−")
        self.minus_btn.add_css_class("flow-stepper-btn")
        self.minus_btn.set_name("darood-minus-btn")
        self.minus_btn.connect("clicked", self._on_decrement)

        center_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        center_box.set_hexpand(True)
        center_box.set_halign(Gtk.Align.CENTER)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("flow-clean-entry")
        self.entry.set_name("darood-number-input")
        self.entry.set_max_length(5)
        self.entry.set_width_chars(5)
        self.entry.set_alignment(0.5)
        self.entry.set_placeholder_text("10")
        self.entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.entry.connect("changed", self._on_entry_changed)

        suffix = Gtk.Label(label="times / day")
        suffix.add_css_class("subheading")

        center_box.append(self.entry)
        center_box.append(suffix)

        self.plus_btn = Gtk.Button(label="+")
        self.plus_btn.add_css_class("flow-stepper-btn")
        self.plus_btn.set_name("darood-plus-btn")
        self.plus_btn.connect("clicked", self._on_increment)

        input_card.append(self.minus_btn)
        input_card.append(center_box)
        input_card.append(self.plus_btn)
        beat.append(input_card)

        # Quick Pills
        pills_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pills_row.set_homogeneous(True)
        for pill in QUICK_PILLS:
            pill_btn = Gtk.Button(label=pill)
            pill_num = int("".join(ch for ch in pill if ch.isdigit()) or "0")
            pill_btn.set_name(f"darood-pill-{pill_num}")
            pill_btn.connect("clicked", self._on_quick_pill, pill)
            pills_row.append(pill_btn)
            self._pill_buttons[pill] = pill_btn
        beat.append(pills_row)

        # "Not yet" option card
        self.not_yet_btn = Gtk.Button()
        self.not_yet_btn.set_name("darood-not-yet-btn")
        self.not_yet_btn.connect("clicked", self._on_toggle_not_yet)

        ny_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        ny_icon = Gtk.Label(label="♡")
        self._ny_label = Gtk.Label(label="Not yet — I'd like to start")
        self._ny_label.set_hexpand(True)
        self._ny_label.set_halign(Gtk.Align.START)

        self._ny_circle = Gtk.Box()
        self._ny_circle.set_valign(Gtk.Align.CENTER)
        self._ny_check = Gtk.Label(label="✓")
        self._ny_check.set_visible(False)
        self._ny_circle.append(self._ny_check)

        ny_row.append(ny_icon)
        ny_row.append(self._ny_label)
        ny_row.append(self._ny_circle)
        self.not_yet_btn.set_child(ny_row)
        beat.append(self.not_yet_btn)

        self.content_box.append(beat)
        self.on_enter()

    def _set_target(self, value: int) -> None:
        val = max(0, int(value))
        self.state.target_darood = val
        self.state.darood_frequency = f"{val} / day" if val > 0 else "Not yet"
        self._refresh()

    def _on_decrement(self, _btn: Gtk.Button) -> None:
        self._set_target(max(0, self.state.target_darood - 10))

    def _on_increment(self, _btn: Gtk.Button) -> None:
        prev = self.state.target_darood
        self._set_target(10 if prev == 0 else prev + 10)

    def _on_quick_pill(self, _btn: Gtk.Button, pill: str) -> None:
        num = int("".join(ch for ch in pill if ch.isdigit()) or "0")
        self._set_target(num)

    def _on_toggle_not_yet(self, _btn: Gtk.Button) -> None:
        if self.state.target_darood == 0:
            self._set_target(10)
        else:
            self._set_target(0)

    def _on_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        raw = entry.get_text()
        digits = "".join(ch for ch in raw if ch.isdigit())
        val = int(digits) if digits else 0
        self.state.target_darood = val
        self.state.darood_frequency = f"{val} / day" if val > 0 else "Not yet"
        self._refresh_visuals_only()

    def on_enter(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._updating = True
        try:
            val = self.state.target_darood
            if val == 0:
                self.entry.set_text("")
                self.entry.set_placeholder_text("Not yet")
            else:
                self.entry.set_text(str(val))
                self.entry.set_placeholder_text("10")
        finally:
            self._updating = False
        self._refresh_visuals_only()

    def _refresh_visuals_only(self) -> None:
        val = self.state.target_darood
        is_not_yet = val == 0

        for pill, btn in self._pill_buttons.items():
            pill_num = int("".join(ch for ch in pill if ch.isdigit()) or "0")
            active = not is_not_yet and (
                val >= pill_num if pill.endswith("+") else val == pill_num
            )
            btn.remove_css_class("flow-quick-pill")
            btn.remove_css_class("flow-quick-pill-active")
            btn.add_css_class(
                "flow-quick-pill-active" if active else "flow-quick-pill"
            )

        self.not_yet_btn.remove_css_class("flow-option-card")
        self.not_yet_btn.remove_css_class("flow-option-card-active")
        self.not_yet_btn.add_css_class(
            "flow-option-card-active" if is_not_yet else "flow-option-card"
        )
        self._ny_circle.remove_css_class("flow-check-circle")
        self._ny_circle.remove_css_class("flow-check-circle-active")
        self._ny_circle.add_css_class(
            "flow-check-circle-active" if is_not_yet else "flow-check-circle"
        )
        self._ny_check.set_visible(is_not_yet)
