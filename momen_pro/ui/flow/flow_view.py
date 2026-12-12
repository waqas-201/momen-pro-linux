"""Onboarding Flow Shell, anchored Chrome, Stage transitions, and CompletionModal.

Ports:
- src/flow/Flow.tsx
- src/flow/Chrome.tsx
- src/flow/CompletionModal.tsx
- src/flow/motion.ts
- src/steps/index.ts
"""

from __future__ import annotations

import inspect
import time
from dataclasses import dataclass
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import (
    TOTAL_STEPS,
    BottomCTA,
    BrandHeader,
    StepProgress,
    ensure_flow_css,
)
from momen_pro.ui.flow.graphics import ArchWatermark
from momen_pro.ui.flow.splash import SplashView
from momen_pro.ui.flow.steps import (
    USERNAME_STEP,
    ArrivalStep,
    BaseStep,
    DaroodStep,
    MissedPrayersStep,
    PrayerSettingsStep,
    PrayersStep,
    RecitationStep,
    RemembranceStep,
    UsernameStep,
)

SPLASH = 0
ARRIVAL = 8

DURATION_FORWARD_MS = 460
DURATION_BACK_MS = 420
DURATION_LIFT_MS = 400
DURATION_CANCEL_MS = 240
DURATION_REDUCED_MS = 160


@dataclass(frozen=True)
class StepMeta:
    """Chrome metadata for one Step (Steps own no Chrome of their own)."""

    title: str
    count_label: str
    cta_label: str
    cta_name: str
    back_label: str = "Back"
    show_back: bool = True


STEP_META: dict[int, StepMeta] = {
    1: StepMeta(
        title="Your Prayers",
        count_label=f"1 of {TOTAL_STEPS}",
        cta_label="Continue",
        cta_name="prayers-continue-btn",
    ),
    2: StepMeta(
        title="Your Darood o Salam",
        count_label=f"2 of {TOTAL_STEPS}",
        cta_label="Continue",
        cta_name="darood-continue-btn",
    ),
    3: StepMeta(
        title="Your Remembrance",
        count_label=f"3 of {TOTAL_STEPS}",
        cta_label="Continue",
        cta_name="remembrance-continue-btn",
    ),
    4: StepMeta(
        title="Your Recitation",
        count_label=f"4 of {TOTAL_STEPS}",
        cta_label="Continue",
        cta_name="recitation-continue-btn",
    ),
    5: StepMeta(
        title="A Fresh Beginning",
        count_label=f"5 of {TOTAL_STEPS}",
        cta_label="Continue",
        cta_name="missed-prayers-continue-btn",
    ),
    USERNAME_STEP: StepMeta(
        title="Your Name",
        count_label=f"6 of {TOTAL_STEPS}",
        cta_label="Continue",
        cta_name="username-continue-btn",
    ),
    7: StepMeta(
        title="Your Tradition & Horizon",
        count_label=f"7 of {TOTAL_STEPS}",
        cta_label="Save my preferences",
        cta_name="prayer-settings-continue-btn",
    ),
    ARRIVAL: StepMeta(
        title="Your Journey Begins",
        count_label="Complete",
        back_label="Done",
        cta_label="Begin my journey",
        cta_name="journey-finish-button",
    ),
}


def meta_for(step: int) -> StepMeta:
    return STEP_META.get(step, STEP_META[1])


@dataclass
class Flight:
    """An active Stage transition in progress."""

    from_step: int
    to_step: int
    direction: int  # 1 forward, -1 back
    mode: str  # "slide" | "lift"
    duration_ms: int
    start_monotonic: float


def _cubic_bezier_ease(t: float) -> float:
    """Smooth cushioned cubic easing approximating (0.25, 0.1, 0.25, 1.0)."""
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _invoke_callback(cb: Callable[..., None] | None, state: OnboardingState) -> None:
    if cb is None:
        return
    try:
        sig = inspect.signature(cb)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.VAR_POSITIONAL,
            )
        ]
        if params:
            cb(state)
        else:
            cb()
    except (ValueError, TypeError):
        cb()


class CompletionModal(Gtk.Box):
    """Celebratory overlay modal shown after clicking 'Begin my journey' on Arrival."""

    def __init__(self, *, on_enter: Callable[[], None] | None = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        ensure_flow_css()
        self._on_enter = on_enter
        self.add_css_class("flow-completion-backdrop")
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_valign(Gtk.Align.FILL)
        self.set_halign(Gtk.Align.FILL)
        self.set_visible(False)

        center_clamp = Adw.Clamp()
        center_clamp.set_maximum_size(360)
        center_clamp.set_vexpand(True)
        center_clamp.set_valign(Gtk.Align.CENTER)
        center_clamp.set_halign(Gtk.Align.CENTER)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("flow-completion-card")
        card.set_margin_start(24)
        card.set_margin_end(24)

        seal = Gtk.Label(label="✦ ﷽ ✦")
        seal.add_css_class("arabic-header")
        seal.set_justify(Gtk.Justification.CENTER)
        card.append(seal)

        title = Gtk.Label(label="Māshā’Allāh!")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        card.append(title)

        msg = Gtk.Label(
            label=(
                "Welcome to Momen Pro. Your sacred journey has begun. "
                "May your days be filled with barakah and presence in your worship."
            )
        )
        msg.add_css_class("flow-step-subtitle")
        msg.set_justify(Gtk.Justification.CENTER)
        msg.set_wrap(True)
        card.append(msg)

        self.enter_button = Gtk.Button(label="Enter Momen Pro")
        self.enter_button.add_css_class("flow-cta-pill")
        self.enter_button.set_name("completion-enter-button")
        self.enter_button.set_margin_top(8)
        self.enter_button.connect("clicked", self._handle_enter)
        card.append(self.enter_button)

        center_clamp.set_child(card)
        self.append(center_clamp)

    def _handle_enter(self, _btn: Gtk.Button) -> None:
        if self._on_enter is not None:
            self._on_enter()


class FlowView(Gtk.Overlay):
    """Complete Splash + anchored Chrome + directional Stage Flow surface."""

    def __init__(
        self,
        state: OnboardingState | None = None,
        *,
        on_finish: Callable[..., None] | None = None,
        reduced_motion: bool = False,
    ) -> None:
        super().__init__()
        ensure_flow_css()
        self.add_css_class("flow-shell")
        self.set_hexpand(True)
        self.set_vexpand(True)

        self.state: OnboardingState = state if state is not None else OnboardingState()
        self._on_finish = on_finish
        self.reduced_motion = reduced_motion

        self._step: int = SPLASH
        self._flight: Flight | None = None
        self._tick_source_id: int | None = None

        # Root stack switches between Splash and Shell (Chrome + Stage) as one surface
        self.root_stack = Gtk.Stack()
        self.root_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.root_stack.set_transition_duration(
            DURATION_REDUCED_MS if reduced_motion else 320
        )
        self.root_stack.set_hexpand(True)
        self.root_stack.set_vexpand(True)
        self.set_child(self.root_stack)

        # 1. Splash surface
        self.splash_view = SplashView(
            on_start=lambda: self.go(1),
            on_skip=lambda: self.go(ARRIVAL),
            on_sign_in=lambda: self.go(1),
        )
        self.root_stack.add_named(self.splash_view, "splash")

        # 2. Shell surface (ArchWatermark + anchored Chrome + Stage)
        shell_overlay = Gtk.Overlay()
        shell_overlay.add_css_class("light-theme")
        shell_overlay.set_hexpand(True)
        shell_overlay.set_vexpand(True)
        shell_overlay.set_child(ArchWatermark(has_inner_dashed=False))

        chrome_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        chrome_box.set_hexpand(True)
        chrome_box.set_vexpand(True)
        shell_overlay.add_overlay(chrome_box)

        self.brand_header = BrandHeader(on_back=self.go_back)
        self.step_progress = StepProgress(total_steps=TOTAL_STEPS)

        self.stage_stack = Gtk.Stack()
        self.stage_stack.set_name("flow-stage")
        self.stage_stack.set_hexpand(True)
        self.stage_stack.set_vexpand(True)

        self.steps: dict[int, BaseStep] = {
            1: PrayersStep(self.state),
            2: DaroodStep(self.state),
            3: RemembranceStep(self.state),
            4: RecitationStep(self.state),
            5: MissedPrayersStep(self.state),
            USERNAME_STEP: UsernameStep(self.state),
            7: PrayerSettingsStep(self.state),
            ARRIVAL: ArrivalStep(self.state),
        }
        for idx, step_widget in self.steps.items():
            self.stage_stack.add_named(step_widget, f"step-{idx}")

        self.bottom_cta = BottomCTA(on_press=self.go_next)

        chrome_box.append(self.brand_header)
        chrome_box.append(self.step_progress)
        chrome_box.append(self.stage_stack)
        chrome_box.append(self.bottom_cta)

        self.root_stack.add_named(shell_overlay, "shell")
        self.root_stack.set_visible_child_name("splash")

        # 3. Completion modal overlay
        self.completion_modal = CompletionModal(on_enter=self._complete_and_exit)
        self.add_overlay(self.completion_modal)

        # Keyboard Back navigation (Escape / Alt+Left)
        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("destroy", self._on_destroy)

    @property
    def step(self) -> int:
        return self._step

    @property
    def is_in_flight(self) -> bool:
        return self._flight is not None

    @property
    def active_flight(self) -> Flight | None:
        return self._flight

    @property
    def current_step_widget(self) -> BaseStep | None:
        return self.steps.get(self._step)

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        self._stop_tick()

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        if self.completion_modal.get_visible():
            if keyval == Gdk.KEY_Escape:
                self.completion_modal.set_visible(False)
                return True
            return False

        if self._step > SPLASH:
            if keyval == Gdk.KEY_Escape or (
                keyval == Gdk.KEY_Left and (state & Gdk.ModifierType.ALT_MASK)
            ):
                self.go_back()
                return True
        return False

    def _stop_tick(self) -> None:
        if self._tick_source_id is not None:
            GLib.source_remove(self._tick_source_id)
            self._tick_source_id = None

    def _duration_for(self, direction: int, mode: str) -> int:
        if self.reduced_motion:
            return DURATION_REDUCED_MS
        if mode == "lift":
            return DURATION_LIFT_MS
        return DURATION_FORWARD_MS if direction > 0 else DURATION_BACK_MS

    def _apply_chrome_for(self, step_num: int, *, animate: bool = True) -> None:
        meta = meta_for(max(1, step_num))
        self.brand_header.set_back_state(
            back_text=meta.back_label,
            show_back=meta.show_back,
        )
        self.step_progress.set_labels(meta.title, meta.count_label, animate=animate)
        self.bottom_cta.set_label(
            meta.cta_label, button_name=meta.cta_name, animate=animate
        )

    def _commit(self, to_step: int) -> None:
        self._stop_tick()
        self._flight = None
        self._step = to_step
        if to_step == SPLASH:
            self.root_stack.set_visible_child_name("splash")
            self.step_progress.set_progress(1.0, 1.0, 1.0)
        else:
            self.step_progress.set_progress(float(to_step), float(to_step), 1.0)
            widget = self.steps.get(to_step)
            if widget is not None:
                widget.set_beat_reveal(1.0)

    def _cancel(self) -> None:
        if self._flight is None:
            return
        from_step = self._flight.from_step
        self._stop_tick()
        self._flight = None
        self._step = from_step
        if from_step == SPLASH:
            self.root_stack.set_visible_child_name("splash")
        else:
            self.stage_stack.set_visible_child_name(f"step-{from_step}")
            self._apply_chrome_for(from_step)
            self.step_progress.set_progress(float(from_step), float(from_step), 1.0)
            widget = self.steps.get(from_step)
            if widget is not None:
                widget.set_beat_reveal(1.0)

    def settle_flight(self) -> None:
        """Immediately land any active transition (useful in tests and reduced motion)."""
        if self._flight is not None:
            self._commit(self._flight.to_step)

    def go(self, target: int, *, animate: bool = True) -> bool:
        """Navigate to an absolute destination (SPLASH..ARRIVAL).

        Returns True if the move started/completed, False if dropped by the
        anti-double-advance flight guard or out of range.
        """
        if target < SPLASH or target > ARRIVAL:
            return False

        if self._flight is not None:
            # Reversing mid-flight cancels cleanly back to origin; other targets drop.
            if target == self._flight.from_step:
                self._cancel()
                return True
            return False

        if target == self._step:
            return False

        direction = 1 if target > self._step else -1
        adjacent = abs(target - self._step) == 1
        mode = "slide" if adjacent else "lift"
        duration_ms = self._duration_for(direction, mode)

        from_step = self._step

        # Update Chrome & Stage immediately so destination renders smoothly
        if animate:
            self.root_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            self.root_stack.set_transition_duration(
                DURATION_REDUCED_MS if self.reduced_motion else 320
            )
        else:
            self.root_stack.set_transition_type(Gtk.StackTransitionType.NONE)
            self.root_stack.set_transition_duration(0)

        if target == SPLASH:
            self.root_stack.set_visible_child_name("splash")
        else:
            if not animate or from_step == SPLASH:
                self.stage_stack.set_transition_type(Gtk.StackTransitionType.NONE)
                self.stage_stack.set_transition_duration(0)
            elif self.reduced_motion or mode == "lift":
                self.stage_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
                self.stage_stack.set_transition_duration(duration_ms)
            elif direction > 0:
                self.stage_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT)
                self.stage_stack.set_transition_duration(duration_ms)
            else:
                self.stage_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_RIGHT)
                self.stage_stack.set_transition_duration(duration_ms)

            dest_widget = self.steps.get(target)
            if dest_widget is not None:
                dest_widget.on_enter()
                if animate and not self.reduced_motion:
                    dest_widget.set_beat_reveal(0.0)
                else:
                    dest_widget.set_beat_reveal(1.0)

            self.stage_stack.set_visible_child_name(f"step-{target}")
            self._apply_chrome_for(target, animate=animate)
            if from_step == SPLASH:
                self.root_stack.set_visible_child_name("shell")

        if not animate or duration_ms <= 0:
            self._commit(target)
            return True

        self._flight = Flight(
            from_step=from_step,
            to_step=target,
            direction=direction,
            mode=mode,
            duration_ms=duration_ms,
            start_monotonic=time.monotonic(),
        )
        self._tick_source_id = GLib.timeout_add(16, self._on_flight_tick)
        return True

    def _on_flight_tick(self) -> bool:
        flight = self._flight
        if flight is None:
            self._tick_source_id = None
            return GLib.SOURCE_REMOVE

        elapsed_ms = (time.monotonic() - flight.start_monotonic) * 1000.0
        raw_t = min(1.0, max(0.0, elapsed_ms / max(1, flight.duration_ms)))
        eased = _cubic_bezier_ease(raw_t)

        # Scrub progress bar continuously (except Splash->Step1 starts at 1)
        from_pos = 1.0 if flight.from_step == SPLASH else float(flight.from_step)
        to_pos = 1.0 if flight.to_step == SPLASH else float(flight.to_step)
        self.step_progress.set_progress(from_pos, to_pos, eased)

        if flight.to_step != SPLASH:
            dest_widget = self.steps.get(flight.to_step)
            if dest_widget is not None:
                dest_widget.set_beat_reveal(1.0 if self.reduced_motion else eased)

        if raw_t >= 1.0:
            self._commit(flight.to_step)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def go_back(self, *, animate: bool = True) -> bool:
        """Navigate one Step backward (or return to Splash from Step 1)."""
        if self._step <= SPLASH and self._flight is None:
            return False
        if self._flight is not None:
            return self.go(self._flight.from_step, animate=animate)
        return self.go(self._step - 1, animate=animate)

    def go_next(self, *, animate: bool = True) -> bool:
        """Advance Forward if the active Step's guard allows, or show CompletionModal on Arrival."""
        if self._flight is not None:
            return False

        if self._step == ARRIVAL:
            self.completion_modal.set_visible(True)
            return True

        if self._step == SPLASH:
            return self.go(1, animate=animate)

        widget = self.steps.get(self._step)
        if widget is not None and not widget.can_continue():
            return False

        return self.go(self._step + 1, animate=animate)

    def skip_to_arrival(self, *, animate: bool = True) -> bool:
        """Jump from Splash to Arrival via a fade-lift (no lateral slide)."""
        return self.go(ARRIVAL, animate=animate)

    def _complete_and_exit(self) -> None:
        self.state.flow_completed = True
        self.completion_modal.set_visible(False)
        _invoke_callback(self._on_finish, self.state)
