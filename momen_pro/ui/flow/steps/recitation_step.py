"""Step 4: Daily Qur'an Recitation Intention (RecitationStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import (
    RECITATION_QUICK_PILLS as QUICK_RECITATION_PILLS,
    RECITATION_UNITS as UNIT_OPTIONS,
)
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep


def _fmt_num(val: int | float) -> str:
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val)


class RecitationStep(BaseStep):
    """Step 4 of 7: Daily Qur'an recitation target and unit."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._unit_buttons: dict[str, Gtk.Button] = {}
        self._pill_buttons: list[tuple[int | float, Gtk.Button]] = []

        self.content_box.append(
            QuranicReflection(
                arabic_text="وَرَتِّلِ الْقُرْآنَ تَرْتِيلًا",
                reference="Surah Al-Muzzammil · 73:4 · excerpt",
                translation="“Recite the Qur’an with measured recitation.”",
            )
        )

        q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        q_box.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="Set your daily Qur’an intention")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(
            label="Choose your daily recitation target. Even a single ayah brings light."
        )
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        q_box.append(title)
        q_box.append(sub)
        self.content_box.append(q_box)

        beat = self.register_beat(StageBeat(beat=2, spacing=10))

        # Stepper Card
        self.stepper_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.stepper_card.add_css_class("flow-input-card")

        stepper_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.minus_btn = Gtk.Button(label="−")
        self.minus_btn.add_css_class("flow-stepper-btn")
        self.minus_btn.set_name("recitation-decrease-btn")
        self.minus_btn.connect("clicked", self._on_decrease)

        val_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        val_col.set_hexpand(True)
        val_col.set_halign(Gtk.Align.CENTER)
        self.value_lbl = Gtk.Label(label="10")
        self.value_lbl.add_css_class("numeric-display")
        self.unit_lbl = Gtk.Label(label="ayahs / day")
        self.unit_lbl.add_css_class("subheading")
        val_col.append(self.value_lbl)
        val_col.append(self.unit_lbl)

        self.plus_btn = Gtk.Button(label="+")
        self.plus_btn.add_css_class("flow-stepper-btn")
        self.plus_btn.set_name("recitation-increase-btn")
        self.plus_btn.connect("clicked", self._on_increase)

        stepper_row.append(self.minus_btn)
        stepper_row.append(val_col)
        stepper_row.append(self.plus_btn)
        self.stepper_card.append(stepper_row)

        self.quick_pills_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.quick_pills_box.set_halign(Gtk.Align.CENTER)
        self.stepper_card.append(self.quick_pills_box)

        beat.append(self.stepper_card)

        # Unit Selector Row
        unit_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        unit_row.set_homogeneous(True)
        for unit in UNIT_OPTIONS:
            btn = Gtk.Button(label=unit)
            slug = "".join(c if c.isalnum() else "-" for c in unit.lower())
            btn.set_name(f"unit-pill-{slug}")
            btn.connect("clicked", self._on_select_unit, unit)
            unit_row.append(btn)
            self._unit_buttons[unit] = btn
        beat.append(unit_row)

        # Start Fresh toggle card
        self.fresh_btn = Gtk.Button()
        self.fresh_btn.set_name("recitation-not-yet-btn")
        self.fresh_btn.connect("clicked", self._on_toggle_fresh)

        fresh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        fresh_icon = Gtk.Label(label="📖")
        fresh_lbl = Gtk.Label(label="I am starting fresh with Qur’an")
        fresh_lbl.set_hexpand(True)
        fresh_lbl.set_halign(Gtk.Align.START)

        self._fresh_circle = Gtk.Box()
        self._fresh_circle.set_valign(Gtk.Align.CENTER)
        self._fresh_check = Gtk.Label(label="✓")
        self._fresh_check.set_visible(False)
        self._fresh_circle.append(self._fresh_check)

        fresh_row.append(fresh_icon)
        fresh_row.append(fresh_lbl)
        fresh_row.append(self._fresh_circle)
        self.fresh_btn.set_child(fresh_row)
        beat.append(self.fresh_btn)

        self.content_box.append(beat)
        self.on_enter()

    @property
    def is_starting_fresh(self) -> bool:
        return self.state.recites_every_day == "Not yet" or self.state.target_recitation == 0

    def _step_delta(self, sign: int) -> None:
        unit = self.state.recitation_unit or "Ayahs"
        nxt: int | float
        if unit == "Para (Juz)":
            raw = round(float(self.state.recitation_amount) + sign * 0.25, 2)
            clamped = max(0.25, raw)
            nxt = int(clamped) if clamped.is_integer() else clamped
        else:
            nxt = max(1, int(round(float(self.state.recitation_amount))) + sign)
        self.state.recitation_amount = nxt
        self.state.target_recitation = nxt
        self.state.recites_every_day = "Yes"
        self._refresh()

    def _on_decrease(self, _btn: Gtk.Button) -> None:
        self._step_delta(-1)

    def _on_increase(self, _btn: Gtk.Button) -> None:
        self._step_delta(1)

    def _on_select_unit(self, _btn: Gtk.Button, unit: str) -> None:
        was_fresh = self.is_starting_fresh
        self.state.recitation_unit = unit
        if was_fresh:
            self.state.recites_every_day = "Yes"
            default_amt = 2 if unit in ("Pages", "Ruku") else (1 if unit == "Para (Juz)" else 10)
            self.state.recitation_amount = default_amt
            self.state.target_recitation = default_amt
        self._refresh()

    def _on_quick_pill(self, _btn: Gtk.Button, val: int | float) -> None:
        self.state.recitation_amount = val
        self.state.target_recitation = val
        self.state.recites_every_day = "Yes"
        self._refresh()

    def _on_toggle_fresh(self, _btn: Gtk.Button) -> None:
        if self.is_starting_fresh:
            self.state.recites_every_day = "Yes"
            self.state.recitation_amount = 10
            self.state.target_recitation = 10
        else:
            self.state.recites_every_day = "Not yet"
            self.state.target_recitation = 0
        self._refresh()

    def on_enter(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        fresh = self.is_starting_fresh
        self.stepper_card.set_visible(not fresh)

        unit = self.state.recitation_unit or "Ayahs"
        self.value_lbl.set_text(_fmt_num(self.state.recitation_amount))
        self.unit_lbl.set_text(f"{unit.lower()} / day")

        # Rebuild unit-specific quick pills
        while child := self.quick_pills_box.get_first_child():
            self.quick_pills_box.remove(child)
        self._pill_buttons.clear()

        for val in QUICK_RECITATION_PILLS.get(unit, QUICK_RECITATION_PILLS["Ayahs"]):
            btn = Gtk.Button(label=_fmt_num(val))
            btn.set_name(f"recitation-pill-{val}")
            active = self.state.recitation_amount == val
            btn.add_css_class(
                "flow-quick-pill-dark-active" if active else "flow-quick-pill"
            )
            btn.connect("clicked", self._on_quick_pill, val)
            self.quick_pills_box.append(btn)
            self._pill_buttons.append((val, btn))

        for u_name, btn in self._unit_buttons.items():
            active = unit == u_name
            btn.remove_css_class("flow-quick-pill")
            btn.remove_css_class("flow-quick-pill-active")
            btn.add_css_class(
                "flow-quick-pill-active" if active else "flow-quick-pill"
            )

        self.fresh_btn.remove_css_class("flow-option-card")
        self.fresh_btn.remove_css_class("flow-option-card-active")
        self.fresh_btn.add_css_class(
            "flow-option-card-active" if fresh else "flow-option-card"
        )
        self._fresh_circle.remove_css_class("flow-check-circle")
        self._fresh_circle.remove_css_class("flow-check-circle-active")
        self._fresh_circle.add_css_class(
            "flow-check-circle-active" if fresh else "flow-check-circle"
        )
        self._fresh_check.set_visible(fresh)
