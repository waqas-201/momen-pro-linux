"""Daily check-in cards for Darood, Dhikr, Qur'an, and Qadha Intentions."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import ROUTINE_SHORT_LABELS
from momen_pro.models import CheckinDayState, IntentionKey, IntentionTarget

_INTENTION_GLYPHS: dict[IntentionKey, str] = {
    IntentionKey.DAROOD: "♡",
    IntentionKey.DHIKR: "✦",
    IntentionKey.QURAN: "📖",
    IntentionKey.QADHA: "↺",
    IntentionKey.PRAYER: "☀",
}


def _format_num(val: int | float) -> str:
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val))
        return f"{val:.2f}".rstrip("0").rstrip(".")
    return str(val)


class _BaseIntentionCard(Gtk.Box):
    """Shared card layout for Darood, Dhikr, Qur'an, and Qadha Intentions."""

    def __init__(self, intention: IntentionTarget) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.intention = intention
        self.set_name(f"intention-{intention.key.value}")
        self.add_css_class("intention-card")
        if intention.kept:
            self.add_css_class("intention-card-kept")

        # Top row: icon + title + Kept/Not yet pill
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        top_row.set_valign(Gtk.Align.CENTER)

        glyph = Gtk.Label(label=_INTENTION_GLYPHS.get(intention.key, "✦"))
        glyph.add_css_class("mp-gold-glyph")
        top_row.append(glyph)

        title = Gtk.Label(label=intention.title)
        title.add_css_class("mp-card-title")
        title.set_xalign(0.0)
        title.set_hexpand(True)
        top_row.append(title)

        self.status_pill = Gtk.Label()
        self.status_pill.add_css_class("mp-status-pill")
        top_row.append(self.status_pill)
        self.append(top_row)

        # Meta row: target label + numeric done/target
        meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.target_label = Gtk.Label(label=intention.target_label)
        self.target_label.add_css_class("mp-muted-caption")
        self.target_label.set_xalign(0.0)
        self.target_label.set_hexpand(True)
        meta_row.append(self.target_label)

        self.count_label = Gtk.Label()
        self.count_label.add_css_class("mp-gold-count")
        meta_row.append(self.count_label)
        self.append(meta_row)

        # Progress bar
        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.add_css_class("mp-thin-progress")
        self.progress_bar.set_hexpand(True)
        self.append(self.progress_bar)

        self.controls_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.append(self.controls_box)

        self.update_intention(intention)

    def update_intention(self, intention: IntentionTarget) -> None:
        self.intention = intention
        if intention.kept:
            self.add_css_class("intention-card-kept")
            self.status_pill.set_text("✓ Kept")
            self.status_pill.remove_css_class("mp-status-pill-open")
            self.status_pill.add_css_class("status-badge-success")
        else:
            self.remove_css_class("intention-card-kept")
            self.status_pill.set_text("Not yet")
            self.status_pill.remove_css_class("status-badge-success")
            self.status_pill.add_css_class("mp-status-pill-open")

        self.target_label.set_text(intention.target_label)
        self.count_label.set_text(
            f"{_format_num(intention.done)} / {_format_num(intention.target)}"
        )
        fraction = (
            1.0
            if intention.target <= 0
            else min(1.0, max(0.0, float(intention.done) / float(intention.target)))
        )
        self.progress_bar.set_fraction(fraction)


class _CounterIntentionCard(_BaseIntentionCard):
    """Intention card with decrement (-) and increment (+ Add N) buttons."""

    def __init__(
        self,
        intention: IntentionTarget,
        *,
        step: int,
        add_label: str,
        on_delta: Callable[[int], None],
    ) -> None:
        super().__init__(intention)
        self._step = step
        self._on_delta = on_delta

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.controls_box.append(spacer)

        self.remove_button = Gtk.Button(label="−")
        self.remove_button.add_css_class("mp-counter-minus")
        self.remove_button.set_name(f"checkin-{intention.key.value}-remove")
        self.remove_button.set_tooltip_text(f"Subtract {step}")
        self.remove_button.connect("clicked", lambda _b: self._on_delta(-self._step))
        self.controls_box.append(self.remove_button)

        self.add_button = Gtk.Button(label=f"+ {add_label}")
        self.add_button.add_css_class("mp-counter-add")
        self.add_button.set_name(f"checkin-{intention.key.value}-add")
        self.add_button.connect("clicked", lambda _b: self._on_delta(self._step))
        self.controls_box.append(self.add_button)


class DaroodIntentionCard(_CounterIntentionCard):
    """Daily Darood o Salam check-in card (+10 / -10)."""

    def __init__(
        self,
        intention: IntentionTarget,
        *,
        on_add_darood: Callable[[int], None],
    ) -> None:
        super().__init__(
            intention,
            step=10,
            add_label="Add 10",
            on_delta=on_add_darood,
        )


class QuranIntentionCard(_CounterIntentionCard):
    """Daily Qur'an recitation check-in card (+1 / -1 or +0.25 / -0.25 for Para)."""

    def __init__(
        self,
        intention: IntentionTarget,
        *,
        on_add_quran: Callable[[int | float], None],
    ) -> None:
        is_para = "para" in (intention.unit or "").lower() or "juz" in (
            intention.unit or ""
        ).lower()
        step: int | float = 0.25 if is_para else 1
        super().__init__(
            intention,
            step=step,  # type: ignore[arg-type]
            add_label=f"Add {_format_num(step)}",
            on_delta=on_add_quran,  # type: ignore[arg-type]
        )


class QadhaIntentionCard(_CounterIntentionCard):
    """Daily Qadha makeup prayer check-in card (+1 / -1)."""

    def __init__(
        self,
        intention: IntentionTarget,
        *,
        on_add_qadha: Callable[[int], None],
    ) -> None:
        super().__init__(
            intention,
            step=1,
            add_label="Add 1",
            on_delta=on_add_qadha,
        )


class DhikrIntentionCard(_BaseIntentionCard):
    """Daily Dhikr routine check-in card with toggleable routine chips."""

    def __init__(
        self,
        intention: IntentionTarget,
        checkin: CheckinDayState,
        *,
        on_toggle_routine: Callable[[str], None],
    ) -> None:
        self._on_toggle_routine = on_toggle_routine
        self._completed_routines: set[str] = set(checkin.routines)
        self._chip_buttons: dict[str, Gtk.Button] = {}
        super().__init__(intention)

        self.flow_box = Gtk.FlowBox()
        self.flow_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow_box.set_column_spacing(6)
        self.flow_box.set_row_spacing(6)
        self.flow_box.set_hexpand(True)
        self.controls_box.append(self.flow_box)

        self.sync_routines(intention, checkin)

    def sync_routines(
        self,
        intention: IntentionTarget,
        checkin: CheckinDayState,
    ) -> None:
        self.update_intention(intention)
        self._completed_routines = set(checkin.routines)

        routines = list(intention.routines)
        if list(self._chip_buttons.keys()) != routines:
            while child := self.flow_box.get_first_child():
                self.flow_box.remove(child)
            self._chip_buttons.clear()
            for routine in routines:
                short_label = ROUTINE_SHORT_LABELS.get(routine, routine)
                btn = Gtk.Button(label=short_label)
                btn.add_css_class("mp-routine-chip")
                slug = routine.lower().replace(" ", "-")
                btn.set_name(f"checkin-routine-{slug}")
                btn.connect("clicked", lambda _b, r=routine: self._on_toggle_routine(r))
                self.flow_box.append(btn)
                self._chip_buttons[routine] = btn

        for routine, btn in self._chip_buttons.items():
            short_label = ROUTINE_SHORT_LABELS.get(routine, routine)
            if routine in self._completed_routines:
                btn.set_label(f"✓ {short_label}")
                btn.add_css_class("mp-routine-chip-done")
            else:
                btn.set_label(short_label)
                btn.remove_css_class("mp-routine-chip-done")


def build_intention_card(
    intention: IntentionTarget,
    checkin: CheckinDayState,
    *,
    on_add_darood: Callable[[int], None],
    on_toggle_routine: Callable[[str], None],
    on_add_quran: Callable[[int], None],
    on_add_qadha: Callable[[int], None],
) -> Gtk.Widget:
    """Construct the matching check-in card for a non-Prayer IntentionTarget."""
    if intention.key == IntentionKey.DAROOD:
        return DaroodIntentionCard(intention, on_add_darood=on_add_darood)
    if intention.key == IntentionKey.DHIKR:
        return DhikrIntentionCard(
            intention,
            checkin,
            on_toggle_routine=on_toggle_routine,
        )
    if intention.key == IntentionKey.QADHA:
        return QadhaIntentionCard(intention, on_add_qadha=on_add_qadha)
    return QuranIntentionCard(intention, on_add_quran=on_add_quran)
