"""Headless GTK4 + libadwaita tests for momen_pro.ui.flow."""

from __future__ import annotations

import unittest

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from momen_pro.models import Fiqh, OnboardingState, PrayerName
from momen_pro.theme import apply_theme
from momen_pro.ui.flow import (
    ARRIVAL,
    POPULAR_CITIES,
    SPLASH,
    TOTAL_STEPS,
    USERNAME_STEP,
    ArchWatermark,
    ArrivalStep,
    CelestialSkyline,
    FlowView,
    SplashView,
    StageBeat,
    validate_username,
)


def _pump_events(iterations: int = 20) -> None:
    ctx = GLib.MainContext.default()
    for _ in range(iterations):
        if ctx.pending():
            ctx.iteration(False)
        else:
            break


class TestGraphicsWidgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        apply_theme(dark=False)

    def test_arch_watermark_draws_on_cairo_surface(self) -> None:
        for dashed in (False, True):
            arch = ArchWatermark(has_inner_dashed=dashed)
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 420, 720)
            cr = cairo.Context(surface)
            arch._on_draw(arch, cr, 420, 720)
            # Also verify zero/tiny allocation safety
            arch._on_draw(arch, cr, 0, 0)

    def test_celestial_skyline_draws_and_handles_clicks(self) -> None:
        selected: list[PrayerName] = []
        skyline = CelestialSkyline(
            active_prayer="dhuhr",
            height=175,
            on_select_prayer=selected.append,
        )
        self.assertEqual(skyline.active_prayer, PrayerName.ZUHR)

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 360, 175)
        cr = cairo.Context(surface)
        for prayer in (
            PrayerName.FAJR,
            PrayerName.ZUHR,
            PrayerName.ASR,
            PrayerName.MAGHRIB,
            PrayerName.ISHA,
        ):
            skyline.set_active_prayer(prayer)
            skyline._on_draw(skyline, cr, 360, 175)

        # Simulate click near Fajr node (60, 104) in 360x175 widget
        skyline.set_size_request(360, 175)
        # Mock get_width/get_height on headless unmapped widget for hit-test verification
        skyline.get_width = lambda: 360  # type: ignore[method-assign]
        skyline.get_height = lambda: 175  # type: ignore[method-assign]
        skyline._on_click(None, 1, 60.0, 104.0)  # type: ignore[arg-type]
        skyline._on_click(None, 1, 318.0, 120.0)  # type: ignore[arg-type]
        self.assertEqual(selected, [PrayerName.FAJR, PrayerName.ISHA])


class TestSplashAndFlowTransitions(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        apply_theme(dark=False)

    def test_splash_callbacks(self) -> None:
        events: list[str] = []
        splash = SplashView(
            on_start=lambda: events.append("start"),
            on_skip=lambda: events.append("skip"),
            on_sign_in=lambda: events.append("signin"),
        )
        splash.begin_button.emit("clicked")
        splash.skip_button.emit("clicked")
        splash.sign_in_button.emit("clicked")
        self.assertEqual(events, ["start", "skip", "signin"])

    def test_flow_directional_transitions_and_flight_guards(self) -> None:
        flow = FlowView(OnboardingState())
        self.addCleanup(flow._stop_tick)
        self.assertEqual(flow.step, SPLASH)
        self.assertEqual(flow.root_stack.get_visible_child_name(), "splash")

        # Enter Step 1 from Splash
        flow.splash_view.begin_button.emit("clicked")
        self.assertTrue(flow.is_in_flight)
        # Anti-double-advance: calling go(2) mid-flight is dropped
        self.assertFalse(flow.go(2))
        # Reversing mid-flight back to SPLASH cancels cleanly
        self.assertTrue(flow.go(SPLASH))
        self.assertFalse(flow.is_in_flight)
        self.assertEqual(flow.step, SPLASH)

        # Enter Step 1 and settle
        flow.go(1, animate=False)
        self.assertEqual(flow.step, 1)
        self.assertEqual(flow.root_stack.get_visible_child_name(), "shell")
        self.assertEqual(flow.stage_stack.get_visible_child_name(), "step-1")
        self.assertAlmostEqual(flow.step_progress.position, 1.0)

        # Forward Step 1 -> Step 2 uses SLIDE_LEFT
        self.assertTrue(flow.go(2, animate=True))
        self.assertEqual(
            flow.stage_stack.get_transition_type(),
            Gtk.StackTransitionType.SLIDE_LEFT,
        )
        flow.settle_flight()
        self.assertEqual(flow.step, 2)
        self.assertAlmostEqual(flow.step_progress.position, 2.0)

        # Back Step 2 -> Step 1 uses SLIDE_RIGHT
        self.assertTrue(flow.go_back(animate=True))
        self.assertEqual(
            flow.stage_stack.get_transition_type(),
            Gtk.StackTransitionType.SLIDE_RIGHT,
        )
        flow.settle_flight()
        self.assertEqual(flow.step, 1)

        # Skip Splash -> Arrival fades the Shell via root_stack (no stage double-fade)
        flow.go(SPLASH, animate=False)
        self.assertTrue(flow.skip_to_arrival(animate=True))
        self.assertEqual(
            flow.root_stack.get_transition_type(),
            Gtk.StackTransitionType.CROSSFADE,
        )
        self.assertEqual(
            flow.stage_stack.get_transition_type(),
            Gtk.StackTransitionType.NONE,
        )
        flow.settle_flight()
        self.assertEqual(flow.step, ARRIVAL)
        self.assertEqual(flow.bottom_cta.current_label, "Begin my journey")

        # Non-adjacent jump inside Shell uses CROSSFADE lift on stage_stack
        flow.go(1, animate=False)
        self.assertTrue(flow.go(ARRIVAL, animate=True))
        self.assertEqual(
            flow.stage_stack.get_transition_type(),
            Gtk.StackTransitionType.CROSSFADE,
        )
        flow.settle_flight()

    def test_stage_beat_stagger_reveal(self) -> None:
        b1 = StageBeat(beat=1)
        b2 = StageBeat(beat=2)
        b1.set_reveal(0.05)
        b2.set_reveal(0.05)
        self.assertEqual(b1.get_opacity(), 1.0)
        self.assertEqual(b2.get_opacity(), 0.0)
        b2.set_reveal(0.59)
        self.assertGreater(b2.get_opacity(), 0.4)
        self.assertLess(b2.get_opacity(), 0.6)
        b2.set_reveal(1.0)
        self.assertEqual(b2.get_opacity(), 1.0)


class TestStepsAndCompletion(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        apply_theme(dark=False)

    def test_username_validation_rules(self) -> None:
        self.assertFalse(validate_username("")[0])
        self.assertFalse(validate_username("   ")[0])
        self.assertFalse(validate_username("A")[0])
        self.assertFalse(validate_username("Ali2")[0])
        self.assertFalse(validate_username("Ali!")[0])
        self.assertFalse(validate_username("A" * 33)[0])

        self.assertTrue(validate_username("Amina")[0])
        self.assertTrue(validate_username("أمينة")[0])
        self.assertTrue(validate_username("Al-Mansoor")[0])
        self.assertTrue(validate_username("O'Connor")[0])

    def test_full_onboarding_walkthrough_and_username_gate(self) -> None:
        finished: list[OnboardingState] = []
        state = OnboardingState()
        flow = FlowView(state, on_finish=finished.append)
        self.addCleanup(flow._stop_tick)

        # 1. PrayersStep
        flow.go(1, animate=False)
        prayers_step = flow.steps[1]
        prayers_step.select_option(4)  # type: ignore[attr-defined]
        self.assertEqual(state.target_prayers, 4)
        self.assertEqual(state.daily_prayers_count, "4")
        self.assertTrue(flow.go_next(animate=False))

        # 2. DaroodStep
        self.assertEqual(flow.step, 2)
        darood_step = flow.steps[2]
        darood_step.plus_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_darood, 20)
        darood_step.not_yet_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_darood, 0)
        self.assertEqual(state.darood_frequency, "Not yet")
        darood_step.not_yet_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_darood, 10)
        self.assertTrue(flow.go_next(animate=False))

        # 3. RemembranceStep
        self.assertEqual(flow.step, 3)
        rem_step = flow.steps[3]
        rem_step.toggle_station("After prayer")  # type: ignore[attr-defined]
        self.assertIn("After prayer", state.adhkar_routines)
        rem_step.none_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.adhkar_routines, ["No current routine"])
        self.assertEqual(state.target_dhikr, 0)
        rem_step.none_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_dhikr, 100)
        self.assertTrue(flow.go_next(animate=False))

        # 4. RecitationStep
        self.assertEqual(flow.step, 4)
        rec_step = flow.steps[4]
        rec_step.plus_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 11)
        # Para (Juz) fractional stepping by 0.25
        rec_step._on_select_unit(rec_step.fresh_btn, "Para (Juz)")  # type: ignore[attr-defined]
        rec_step._on_quick_pill(rec_step.fresh_btn, 0.25)  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 0.25)
        rec_step.plus_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 0.5)
        rec_step.minus_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 0.25)
        rec_step.minus_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 0.25)
        # Restore Ayahs 10 for Arrival assertion
        rec_step._on_select_unit(rec_step.fresh_btn, "Ayahs")  # type: ignore[attr-defined]
        rec_step.fresh_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 0)
        rec_step.fresh_btn.emit("clicked")  # type: ignore[attr-defined]
        self.assertEqual(state.target_recitation, 10)
        self.assertTrue(flow.go_next(animate=False))

        # 5. MissedPrayersStep
        self.assertEqual(flow.step, 5)
        missed_step = flow.steps[5]
        missed_step._apply_missed(25)  # type: ignore[attr-defined]
        missed_step._refresh()  # type: ignore[attr-defined]
        self.assertEqual(state.missed_prayers, 25)
        self.assertEqual(state.target_qadha, 1)
        self.assertTrue(flow.go_next(animate=False))

        # 6. UsernameStep (gate)
        self.assertEqual(flow.step, USERNAME_STEP)
        user_step = flow.steps[USERNAME_STEP]
        # Empty name refuses Forward
        self.assertFalse(flow.go_next(animate=False))
        self.assertEqual(flow.step, USERNAME_STEP)
        self.assertIsNotNone(user_step.error_message)  # type: ignore[attr-defined]
        # Back always works even while invalid
        self.assertTrue(flow.go_back(animate=False))
        self.assertEqual(flow.step, 5)
        self.assertTrue(flow.go_next(animate=False))
        self.assertEqual(flow.step, USERNAME_STEP)

        # Valid trimmed name passes gate
        user_step.entry.set_text("  Amina  ")  # type: ignore[attr-defined]
        self.assertTrue(flow.go_next(animate=False))
        self.assertEqual(state.user_name, "Amina")
        self.assertEqual(flow.step, TOTAL_STEPS)

        # 7. PrayerSettingsStep
        settings_step = flow.steps[7]
        settings_step.select_fiqh(Fiqh.SHAFII)  # type: ignore[attr-defined]
        settings_step.select_city(POPULAR_CITIES[0])  # type: ignore[attr-defined]
        self.assertEqual(state.fiqh, Fiqh.SHAFII)
        self.assertEqual(state.location_name, "Makkah, Saudi Arabia")
        self.assertIsNotNone(state.coordinates)
        self.assertTrue(flow.go_next(animate=False))

        # 8. ArrivalStep & CompletionModal
        self.assertEqual(flow.step, ARRIVAL)
        arrival: ArrivalStep = flow.steps[ARRIVAL]  # type: ignore[assignment]
        self.assertIn("Amina", arrival.heading_lbl.get_text())

        # Clicking CTA opens CompletionModal
        self.assertFalse(flow.completion_modal.get_visible())
        flow.bottom_cta.button.emit("clicked")
        self.assertTrue(flow.completion_modal.get_visible())

        # Clicking Enter Momen Pro completes onboarding
        flow.completion_modal.enter_button.emit("clicked")
        _pump_events()
        self.assertFalse(flow.completion_modal.get_visible())
        self.assertTrue(state.flow_completed)
        self.assertEqual(len(finished), 1)
        self.assertIs(finished[0], state)

    def test_step_progress_cairo_draw_and_arrival_qadha_visibility(self) -> None:
        state = OnboardingState(user_name="Zayd", target_qadha=0)
        flow = FlowView(state, reduced_motion=True)
        self.addCleanup(flow._stop_tick)

        # Draw StepProgress track at mid-transition and on Arrival
        flow.go(ARRIVAL, animate=False)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 360, 8)
        cr = cairo.Context(surface)
        flow.step_progress.set_progress(1.0, 2.0, 0.5)
        self.assertAlmostEqual(flow.step_progress.position, 1.5)
        flow.step_progress._track._on_draw(flow.step_progress._track, cr, 360, 8)

        # Arrival without Qadha has 4 summary rows
        arrival: ArrivalStep = flow.steps[ARRIVAL]  # type: ignore[assignment]
        arrival.on_enter()
        rows_no_qadha = 0
        child = arrival._rows_box.get_first_child()
        while child is not None:
            rows_no_qadha += 1
            child = child.get_next_sibling()
        self.assertEqual(rows_no_qadha, 4)

        # Arrival with Qadha has 5 summary rows
        state.target_qadha = 2
        arrival.on_enter()
        rows_with_qadha = 0
        child = arrival._rows_box.get_first_child()
        while child is not None:
            rows_with_qadha += 1
            child = child.get_next_sibling()
        self.assertEqual(rows_with_qadha, 5)

    def test_reduced_motion_and_escape_back(self) -> None:
        flow = FlowView(OnboardingState(), reduced_motion=True)
        self.addCleanup(flow._stop_tick)

        flow.go(1, animate=False)
        self.assertTrue(flow.go(2, animate=True))
        self.assertEqual(
            flow.stage_stack.get_transition_type(),
            Gtk.StackTransitionType.CROSSFADE,
        )
        flow.settle_flight()
        self.assertEqual(flow.step, 2)

        # Escape key navigates back to Step 1
        handled = flow._on_key_pressed(None, 0xFF1B, 0, 0)  # type: ignore[arg-type]
        self.assertTrue(handled)
        flow.settle_flight()
        self.assertEqual(flow.step, 1)


if __name__ == "__main__":
    unittest.main()
