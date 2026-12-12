"""Step 8 (Arrival): Daily Intentions Summary & Confirmation (ArrivalStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import ROUTINE_SHORT_LABELS as _ROUTINE_SHORT_LABELS
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep


class ArrivalStep(BaseStep):
    """Arrival screen confirming all set daily intentions under the believer's name."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)

        self.content_box.append(
            QuranicReflection(
                arabic_text="أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ",
                reference="Surah Ar-Ra‘d · 13:28 · excerpt",
                translation="“Surely, in the remembrance of Allah do hearts find rest.”",
            )
        )

        beat1 = self.register_beat(StageBeat(beat=1, spacing=6))
        beat1.set_halign(Gtk.Align.CENTER)

        seal = Gtk.Label(label="✓")
        seal.add_css_class("flow-success-seal")
        seal.set_size_request(40, 40)
        seal.set_halign(Gtk.Align.CENTER)
        seal.set_valign(Gtk.Align.CENTER)
        beat1.append(seal)

        self.heading_lbl = Gtk.Label(label="Your intentions are set.")
        self.heading_lbl.add_css_class("flow-step-title")
        self.heading_lbl.set_justify(Gtk.Justification.CENTER)
        self.heading_lbl.set_wrap(True)
        beat1.append(self.heading_lbl)

        sub = Gtk.Label(
            label="May Allah grant barakah in every step of your journey."
        )
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        beat1.append(sub)
        self.content_box.append(beat1)

        beat2 = self.register_beat(StageBeat(beat=2, spacing=0))
        self.summary_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        self.summary_card.add_css_class("flow-summary-card")

        card_title = Gtk.Label(label="DAILY INTENTIONS SUMMARY")
        card_title.add_css_class("flow-summary-header")
        card_title.set_halign(Gtk.Align.START)
        self.summary_card.append(card_title)

        self._rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.summary_card.append(self._rows_box)

        beat2.append(self.summary_card)
        self.content_box.append(beat2)
        self.on_enter()

    @staticmethod
    def _make_row(icon: str, name: str, value: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        icon_lbl = Gtk.Label(label=icon)
        name_lbl = Gtk.Label(label=name)
        name_lbl.add_css_class("card-option-label")
        left.append(icon_lbl)
        left.append(name_lbl)

        val_lbl = Gtk.Label(label=value)
        val_lbl.add_css_class("card-option-label-selected")
        val_lbl.set_hexpand(True)
        val_lbl.set_halign(Gtk.Align.END)
        val_lbl.set_wrap(True)
        val_lbl.set_justify(Gtk.Justification.RIGHT)

        row.append(left)
        row.append(val_lbl)
        return row

    def on_enter(self) -> None:
        name = self.state.user_name.strip()
        if name:
            self.heading_lbl.set_text(f"{name}, your intentions are set.")
        else:
            self.heading_lbl.set_text("Your intentions are set.")

        while child := self._rows_box.get_first_child():
            self._rows_box.remove(child)

        prayers_display = f"{self.state.target_prayers or 5} prayers"
        darood_display = (
            f"{self.state.target_darood} salawat / day"
            if self.state.target_darood > 0
            else "Starting fresh"
        )

        active_dhikr = self.state.active_routines()
        count_suffix = (
            f" ({self.state.target_dhikr}/day)" if self.state.target_dhikr > 0 else ""
        )
        if not active_dhikr:
            dhikr_display = "Starting fresh"
        elif len(active_dhikr) == 4:
            dhikr_display = f"All daily azkar{count_suffix}"
        else:
            joined = ", ".join(_ROUTINE_SHORT_LABELS.get(r, r) for r in active_dhikr)
            dhikr_display = f"{joined}{count_suffix}"

        unit = (self.state.recitation_unit or "ayahs").lower()
        amt = self.state.target_recitation
        if amt > 0:
            amt_str = str(int(amt)) if isinstance(amt, float) and amt.is_integer() else str(amt)
            recitation_display = f"{amt_str} {unit}"
        else:
            recitation_display = "Starting fresh"

        self._rows_box.append(self._make_row("☀", "Prayer", prayers_display))
        self._rows_box.append(self._make_row("♡", "Darood", darood_display))
        self._rows_box.append(self._make_row("✦", "Dhikr", dhikr_display))
        self._rows_box.append(self._make_row("📖", "Qur’an", recitation_display))

        if self.state.target_qadha > 0:
            self._rows_box.append(
                self._make_row("↺", "Qadha", f"{self.state.target_qadha} makeup / day")
            )
