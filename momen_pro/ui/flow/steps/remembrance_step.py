"""Step 3: Daily Dhikr & Azkar Intention (RemembranceStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Pango

from momen_pro.core.dhikr_data import (
    QUICK_DHIKR_PILLS,
    QURANIC_REFLECTIONS,
    ROUTINE_STATIONS,
)
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep

_STATION_ICONS: dict[str, str] = {
    "Morning azkar": "☀",
    "Evening azkar": "☾",
    "After prayer": "✦",
    "Daily Istighfar": "♡",
}


class RemembranceStep(BaseStep):
    """Step 3 of 7: Choose adhkar routine stations and daily dhikr count target."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._updating = False
        self._station_cards: dict[str, tuple[Gtk.Button, Gtk.Box, Gtk.Label]] = {}
        self._pill_buttons: dict[int, Gtk.Button] = {}

        refl = QURANIC_REFLECTIONS["remembrance"]
        self.content_box.append(
            QuranicReflection(
                arabic_text=refl.arabic_text,
                reference=refl.reference,
                translation=refl.translation,
            )
        )

        q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        q_box.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="Set your daily Dhikr intention")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(
            label="Select core routine stations and choose your daily count target."
        )
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        q_box.append(title)
        q_box.append(sub)
        self.content_box.append(q_box)

        beat = self.register_beat(StageBeat(beat=2, spacing=10))

        # 2x2 Grid of routine stations
        grid = Gtk.Grid()
        grid.set_row_spacing(8)
        grid.set_column_spacing(8)
        grid.set_row_homogeneous(True)
        grid.set_column_homogeneous(True)

        for idx, station in enumerate(ROUTINE_STATIONS):
            btn = Gtk.Button()
            slug = station.id.lower().replace(" ", "-")
            btn.set_name(f"dhikr-station-{slug}")
            btn.connect("clicked", self._on_toggle_station, station.id)

            card_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            icon_lbl = Gtk.Label(label=_STATION_ICONS.get(station.id, "✦"))
            icon_lbl.set_hexpand(True)
            icon_lbl.set_halign(Gtk.Align.START)

            circle = Gtk.Box()
            circle.set_valign(Gtk.Align.CENTER)
            check_lbl = Gtk.Label(label="✓")
            check_lbl.set_visible(False)
            circle.append(check_lbl)

            top_row.append(icon_lbl)
            top_row.append(circle)

            st_title = Gtk.Label(label=station.title)
            st_title.add_css_class("card-option-label")
            st_title.set_halign(Gtk.Align.START)
            st_title.set_ellipsize(Pango.EllipsizeMode.END)

            st_sub = Gtk.Label(label=station.subtitle)
            st_sub.add_css_class("subheading")
            st_sub.set_halign(Gtk.Align.START)
            st_sub.set_ellipsize(Pango.EllipsizeMode.END)

            card_box.append(top_row)
            card_box.append(st_title)
            card_box.append(st_sub)
            btn.set_child(card_box)

            grid.attach(btn, idx % 2, idx // 2, 1, 1)
            self._station_cards[station.id] = (btn, circle, check_lbl)

        beat.append(grid)

        # Daily Dhikr Count Stepper & Pills
        self.counter_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.counter_card.add_css_class("flow-input-card")

        counter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        c_lbl = Gtk.Label(label="Daily Count Target")
        c_lbl.add_css_class("card-option-label")
        c_lbl.set_hexpand(True)
        c_lbl.set_halign(Gtk.Align.START)

        stepper_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.minus_btn = Gtk.Button(label="−")
        self.minus_btn.add_css_class("flow-stepper-btn")
        self.minus_btn.set_name("dhikr-minus-btn")
        self.minus_btn.connect("clicked", self._on_decrement)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("flow-clean-entry")
        self.entry.set_name("dhikr-count-input")
        self.entry.set_max_length(5)
        self.entry.set_width_chars(4)
        self.entry.set_alignment(0.5)
        self.entry.set_placeholder_text("100")
        self.entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.entry.connect("changed", self._on_entry_changed)

        per_day = Gtk.Label(label="/ day")
        per_day.add_css_class("subheading")

        self.plus_btn = Gtk.Button(label="+")
        self.plus_btn.add_css_class("flow-stepper-btn")
        self.plus_btn.set_name("dhikr-plus-btn")
        self.plus_btn.connect("clicked", self._on_increment)

        stepper_box.append(self.minus_btn)
        stepper_box.append(self.entry)
        stepper_box.append(per_day)
        stepper_box.append(self.plus_btn)

        counter_row.append(c_lbl)
        counter_row.append(stepper_box)
        self.counter_card.append(counter_row)

        pills_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pills_row.set_homogeneous(True)
        for pill in QUICK_DHIKR_PILLS:
            p_btn = Gtk.Button(label=str(pill))
            p_btn.set_name(f"dhikr-pill-{pill}")
            p_btn.connect("clicked", self._on_quick_pill, pill)
            pills_row.append(p_btn)
            self._pill_buttons[pill] = p_btn
        self.counter_card.append(pills_row)

        beat.append(self.counter_card)

        # Starting fresh toggle card
        self.none_btn = Gtk.Button()
        self.none_btn.set_name("remembrance-option-none")
        self.none_btn.connect("clicked", self._on_toggle_none)

        none_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        none_lbl = Gtk.Label(label="I am starting fresh with Dhikr")
        none_lbl.set_hexpand(True)
        none_lbl.set_halign(Gtk.Align.START)

        self._none_circle = Gtk.Box()
        self._none_circle.set_valign(Gtk.Align.CENTER)
        self._none_check = Gtk.Label(label="✓")
        self._none_check.set_visible(False)
        self._none_circle.append(self._none_check)

        none_row.append(none_lbl)
        none_row.append(self._none_circle)
        self.none_btn.set_child(none_row)
        beat.append(self.none_btn)

        self.content_box.append(beat)
        self.on_enter()

    @property
    def is_none_selected(self) -> bool:
        return self.state.adhkar_routines == ["No current routine"]

    def toggle_station(self, station_id: str) -> None:
        self.state.toggle_adhkar_routine(station_id)
        if not self.is_none_selected and self.state.target_dhikr == 0:
            self.state.target_dhikr = 100
        self._refresh()

    def _on_toggle_station(self, _btn: Gtk.Button, station_id: str) -> None:
        self.toggle_station(station_id)

    def _on_toggle_none(self, _btn: Gtk.Button) -> None:
        if self.is_none_selected:
            self.state.adhkar_routines = ["Morning azkar", "Evening azkar"]
            self.state.target_dhikr = 100
        else:
            self.state.adhkar_routines = ["No current routine"]
            self.state.target_dhikr = 0
        self._refresh()

    def _on_decrement(self, _btn: Gtk.Button) -> None:
        self.state.target_dhikr = max(0, self.state.target_dhikr - 25)
        self._refresh()

    def _on_increment(self, _btn: Gtk.Button) -> None:
        prev = self.state.target_dhikr
        self.state.target_dhikr = 33 if prev == 0 else prev + 25
        self._refresh()

    def _on_quick_pill(self, _btn: Gtk.Button, val: int) -> None:
        self.state.target_dhikr = val
        self._refresh()

    def _on_entry_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        digits = "".join(ch for ch in entry.get_text() if ch.isdigit())
        self.state.target_dhikr = int(digits) if digits else 0
        self._refresh_visuals_only()

    def on_enter(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        self._updating = True
        try:
            self.entry.set_text(
                str(self.state.target_dhikr) if self.state.target_dhikr > 0 else ""
            )
        finally:
            self._updating = False
        self._refresh_visuals_only()

    def _refresh_visuals_only(self) -> None:
        none_selected = self.is_none_selected
        self.counter_card.set_visible(not none_selected)

        for st_id, (btn, circle, check_lbl) in self._station_cards.items():
            active = st_id in self.state.adhkar_routines
            btn.remove_css_class("flow-option-card")
            btn.remove_css_class("flow-option-card-active")
            btn.add_css_class(
                "flow-option-card-active" if active else "flow-option-card"
            )
            circle.remove_css_class("flow-check-circle")
            circle.remove_css_class("flow-check-circle-active")
            circle.add_css_class(
                "flow-check-circle-active" if active else "flow-check-circle"
            )
            check_lbl.set_visible(active)

        for pill, btn in self._pill_buttons.items():
            active = self.state.target_dhikr == pill
            btn.remove_css_class("flow-quick-pill")
            btn.remove_css_class("flow-quick-pill-dark-active")
            btn.add_css_class(
                "flow-quick-pill-dark-active" if active else "flow-quick-pill"
            )

        self.none_btn.remove_css_class("flow-option-card")
        self.none_btn.remove_css_class("flow-option-card-active")
        self.none_btn.add_css_class(
            "flow-option-card-active" if none_selected else "flow-option-card"
        )
        self._none_circle.remove_css_class("flow-check-circle")
        self._none_circle.remove_css_class("flow-check-circle-active")
        self._none_circle.add_css_class(
            "flow-check-circle-active" if none_selected else "flow-check-circle"
        )
        self._none_check.set_visible(none_selected)
