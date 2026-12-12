"""GTK4 + libadwaita tests for main.py, shell.py, ui/home/, and ui/blocker/."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from momen_pro.blocker.daemon import OverlayTriggerPayload
from momen_pro.blocker.guardian_client import GuardianClient
from momen_pro.blocker.hosts_blocker import HostsBlocker
from momen_pro.core.checkins import CheckinManager
from momen_pro.core.storage import Storage
from momen_pro.main import MomenApplication, build_arg_parser, main as cli_main
from momen_pro.models import (
    BlockedApp,
    BlockerConfig,
    Coordinates,
    Fiqh,
    GuardianActionType,
    OnboardingState,
    PrayerName,
    PrayerSchedule,
)
from momen_pro.theme import apply_theme
from momen_pro.ui.blocker import (
    BlockerView,
    PrayerOverlayWindow,
)
from momen_pro.ui.home import (
    HomeView,
    InteractivePrayerCard,
    PrayerHoldDialog,
    PrayerStatsCard,
)
from momen_pro.ui.shell import AppShell, MomenWindow, ensure_shell_css


def _pump_events(iterations: int = 30) -> None:
    ctx = GLib.MainContext.default()
    for _ in range(iterations):
        if ctx.pending():
            ctx.iteration(False)
        else:
            break


def _sample_onboarding(*, flow_completed: bool = True) -> OnboardingState:
    return OnboardingState(
        user_name="Waqas",
        target_prayers=5,
        target_darood=20,
        target_recitation=0.5,
        recitation_unit="Para (Juz)",
        target_qadha=2,
        adhkar_routines=["Morning azkar", "Evening azkar"],
        fiqh=Fiqh.HANAFI,
        location_name="Makkah",
        coordinates=Coordinates(21.4225, 39.8262),
        flow_completed=flow_completed,
    )


def _mock_guardian_transport(
    method: str, url: str, payload: dict | None, timeout: float
) -> tuple[int, dict]:
    if url.endswith("/api/guardian/register"):
        return 200, {
            "profileId": "prof-123",
            "friendToken": "tok-abc",
            "friendPath": "/friend/tok-abc",
            "secretKeyHash": "f" * 64,
            "permissions": payload.get("permissions", {}) if payload else {},
        }
    if url.endswith("/api/guardian/rotate"):
        return 200, {
            "profileId": "prof-123",
            "friendToken": "tok-xyz",
            "friendPath": "/friend/tok-xyz",
            "secretKeyHash": "e" * 64,
            "permissions": payload.get("permissions", {}) if payload else {},
        }
    if url.endswith("/api/guardian/request"):
        return 200, {
            "request": {
                "id": "req-1",
                "type": payload.get("type", "emergency_bypass") if payload else "emergency_bypass",
                "status": "pending",
                "createdAtMs": 1700000000000,
                "reason": payload.get("reason") if payload else None,
                "durationMinutes": payload.get("durationMinutes") if payload else 15,
            }
        }
    if url.endswith("/api/guardian/status"):
        return 200, {"ok": True}
    if "/api/guardian/poll/" in url:
        return 200, {
            "profileId": "prof-123",
            "approvals": [
                {
                    "id": "apr-1",
                    "requestId": "req-1",
                    "action": "emergency_bypass",
                    "appName": None,
                    "durationMinutes": 20,
                    "createdAtMs": 1700000000000,
                    "expiresAtMs": 9999999999999,
                }
            ],
            "requests": [],
        }
    if url.endswith("/api/guardian/ack"):
        return 200, {"ok": True, "consumedIds": ["apr-1"]}
    if url.endswith("/api/guardian/verify"):
        key = (payload or {}).get("secretKey") or (payload or {}).get("approvalCode") or ""
        valid = key.upper() in {"MP-VALID-KEY", "CODE-999"}
        return 200, {
            "valid": valid,
            "action": (payload or {}).get("action", "emergency_bypass"),
            "expiresAtMs": 9999999999999 if valid else None,
        }
    return 404, {"error": "Not found"}


class TestMainCLIAndApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        ensure_shell_css()

    def test_cli_arg_parser_flags(self) -> None:
        parser = build_arg_parser()
        args = parser.parse_args(
            ["--overlay", "--minimized", "--reset-onboarding", "--check-daemon"]
        )
        self.assertTrue(args.overlay)
        self.assertTrue(args.minimized)
        self.assertTrue(args.reset_onboarding)
        self.assertTrue(args.check_daemon)

    def test_check_daemon_exits_zero_and_prints_status(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--check-daemon"])
        self.assertEqual(rc, 0)
        self.assertIn("momen-pro-blocker.service", buf.getvalue())

    def test_momen_application_startup_and_activate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = Storage(config_dir=Path(tmp) / "cfg", data_dir=Path(tmp) / "data")
            storage.save_onboarding(_sample_onboarding(flow_completed=True))
            app = MomenApplication(
                storage=storage,
                application_id="com.momenpro.app.test",
                flags=Gio.ApplicationFlags.NON_UNIQUE,
                start_daemon=False,
                start_ipc=False,
            )

            err_holder: list[BaseException] = []

            def _check_and_quit() -> bool:
                try:
                    self.assertIsNotNone(app.window)
                    assert app.window is not None
                    self.assertEqual(app.window.current_surface, "shell")
                except BaseException as exc:
                    err_holder.append(exc)
                finally:
                    app.quit()
                return GLib.SOURCE_REMOVE

            GLib.idle_add(_check_and_quit)
            rc = app.run([])
            if err_holder:
                raise err_holder[0]
            self.assertEqual(rc, 0)
            _pump_events()


class TestMomenWindowAndNavigation(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        ensure_shell_css()

    def test_flow_to_shell_transition_and_tabs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = Storage(config_dir=Path(tmp) / "cfg", data_dir=Path(tmp) / "data")
            storage.save_onboarding(_sample_onboarding(flow_completed=False))
            win = MomenWindow(
                storage=storage,
                start_daemon=False,
                start_ipc=False,
                reduced_motion=True,
            )
            self.assertEqual(win.current_surface, "flow")

            # Simulate finishing Flow
            win.flow_view._complete_and_exit()
            _pump_events()
            self.assertEqual(win.current_surface, "shell")
            self.assertTrue(storage.load_onboarding().flow_completed)

            # Tab navigation across all 5 tabs
            shell = win.app_shell
            self.assertEqual(shell.active_tab, "home")
            for tab_name in ("blocker", "qibla", "quran", "settings", "home"):
                shell.select_tab(tab_name)
                self.assertEqual(shell.active_tab, tab_name)

            # Guard strip on Home navigates to Prayer Guard
            shell.home_view.guard_strip_btn.emit("clicked")
            self.assertEqual(shell.active_tab, "blocker")

            # HeaderBar daemon pill also opens Prayer Guard
            shell.select_tab("home")
            shell.daemon_status_btn.emit("clicked")
            self.assertEqual(shell.active_tab, "blocker")

            win.close()
            _pump_events()


class TestHomeWidgets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        apply_theme(dark=True)
        ensure_shell_css()

    def test_home_checkins_intentions_and_fractional_para(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = Storage(config_dir=Path(tmp) / "cfg", data_dir=Path(tmp) / "data")
            onboarding = _sample_onboarding(flow_completed=True)
            mgr = CheckinManager(storage=storage)
            mgr.load()

            home = HomeView(
                onboarding=onboarding,
                checkin_manager=mgr,
                blocker_config=BlockerConfig(),
            )
            self.assertIn("Waqas", home.greeting_label.get_text())
            self.assertEqual(home.summary_value_label.get_text(), "0 of 5 kept")

            # Add Darood (+10 twice -> 20/20 kept)
            home._on_add_darood(10)
            home._on_add_darood(10)
            # Toggle both Dhikr routines
            home._on_toggle_routine("Morning azkar")
            home._on_toggle_routine("Evening azkar")
            # Add Qur'an fractional Para (+0.25 twice -> 0.5/0.5 kept)
            home._on_add_quran(0.25)  # type: ignore[arg-type]
            home._on_add_quran(0.25)  # type: ignore[arg-type]
            # Add Qadha (+1 twice -> 2/2 kept)
            home._on_add_qadha(1)
            home._on_add_qadha(1)
            # Mark all 5 prayers
            for p in PrayerName:
                home._on_toggle_prayer(p)

            self.assertEqual(home.summary_value_label.get_text(), "5 of 5 kept")
            self.assertIn("Alhamdulillah", home.summary_note_label.get_text())
            self.assertEqual(home.stats_card.streak_label.get_text(), "1 day")

    def test_prayer_hold_dialog_cancel_and_complete(self) -> None:
        confirmed: list[PrayerName] = []
        sched = PrayerSchedule(
            name=PrayerName.ASR,
            label="Asr",
            arabic="العصر",
            time="04:15 PM",
            start_minutes=16 * 60 + 15,
            end_minutes=17 * 60 + 45,
        )
        dialog = PrayerHoldDialog(
            sched,
            on_confirm=confirmed.append,
            hold_duration_ms=100,
            auto_close_ms=0,
        )
        dialog.start_hold()
        dialog.cancel_hold()
        self.assertFalse(dialog.is_complete)
        self.assertTrue(dialog.hint_label.get_visible())
        self.assertEqual(confirmed, [])

        dialog.complete_hold()
        self.assertTrue(dialog.is_complete)
        self.assertEqual(confirmed, [PrayerName.ASR])

    def test_interactive_prayer_card_and_stats_card(self) -> None:
        from datetime import timezone, timedelta

        makkah_tz = timezone(timedelta(hours=3))
        toggled: list[PrayerName] = []

        # At 09:00 Makkah time: Fajr is missed (PAST), Zuhr is FUTURE -> check-ins disabled
        card_between = InteractivePrayerCard(
            offered_prayers=[],
            coordinates=Coordinates(21.4225, 39.8262),
            fiqh=Fiqh.HANAFI,
            on_toggle_prayer=toggled.append,
            now=datetime(2026, 6, 15, 9, 0, tzinfo=makkah_tz),
        )
        self.assertFalse(card_between.main_cta.get_sensitive())
        self.assertIsNone(card_between.open_hold_dialog(PrayerName.FAJR))
        self.assertIsNone(card_between.open_hold_dialog(PrayerName.ZUHR))
        self.assertEqual(toggled, [])
        fajr_btn, fajr_circle, _fajr_name, fajr_sub = card_between._node_widgets[PrayerName.FAJR]
        self.assertFalse(fajr_btn.get_sensitive())
        self.assertTrue(fajr_btn.has_css_class("mp-prayer-node-missed"))
        self.assertEqual(fajr_circle.get_text(), "✕")
        self.assertEqual(fajr_sub.get_text(), "missed")

        # At 13:00 Makkah time: Zuhr is ACTIVE -> check-in enabled ONLY for Zuhr
        card = InteractivePrayerCard(
            offered_prayers=[PrayerName.FAJR],
            coordinates=Coordinates(21.4225, 39.8262),
            fiqh=Fiqh.HANAFI,
            on_toggle_prayer=toggled.append,
            now=datetime(2026, 6, 15, 13, 0, tzinfo=makkah_tz),
        )
        self.assertEqual(len(card.prayer_states), 5)
        self.assertTrue(card.main_cta.get_sensitive())
        self.assertIsNone(card.open_hold_dialog(PrayerName.ASR))
        dialog = card.open_hold_dialog(PrayerName.ZUHR)
        self.assertIsNotNone(dialog)
        assert dialog is not None
        dialog.complete_hold()
        self.assertEqual(toggled, [PrayerName.ZUHR])

        stats = PrayerStatsCard(streak_days=3)
        self.assertEqual(stats.streak_label.get_text(), "3 days")


class TestBlockerWidgetsAndOverlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()
        apply_theme(dark=True)
        ensure_shell_css()

    def test_blocker_view_apps_websites_window_and_guardian(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            storage = Storage(config_dir=tmp_path / "cfg", data_dir=tmp_path / "data")
            hosts_file = tmp_path / "hosts"
            hosts_file.write_text("127.0.0.1 localhost\n", encoding="utf-8")
            hosts_blocker = HostsBlocker(hosts_path=hosts_file, use_pkexec=False)
            client = GuardianClient(
                "http://127.0.0.1:8081", transport=_mock_guardian_transport
            )
            fake_apps = [
                BlockedApp(
                    app_id="discord.desktop",
                    label="Discord",
                    exec_name="Discord",
                    icon_name="discord",
                    is_social_hint=True,
                ),
                BlockedApp(
                    app_id="firefox.desktop",
                    label="Firefox",
                    exec_name="firefox",
                    icon_name="firefox",
                    is_social_hint=False,
                ),
            ]
            view = BlockerView(
                storage=storage,
                onboarding=_sample_onboarding(),
                installed_apps=fake_apps,
                hosts_blocker=hosts_blocker,
                guardian_client=client,
            )

            # Arm Prayer Guard & change window minutes
            self.assertTrue(view.set_enabled(True))
            self.assertTrue(view.set_window_minutes(40))
            self.assertEqual(view.config.window_minutes, 40)

            # Quick select social apps + website presets + apply hosts
            view.select_social_presets()
            self.assertEqual(len(view.config.blocked_apps), 1)
            self.assertEqual(view.config.blocked_apps[0].app_id, "discord.desktop")

            view.select_website_presets()
            self.assertGreaterEqual(len(view.config.blocked_websites), 6)
            view.website_blocker_card._apply_hosts()
            self.assertIn("instagram.com", hosts_file.read_text(encoding="utf-8"))
            view.website_blocker_card._clear_hosts()
            self.assertNotIn("instagram.com", hosts_file.read_text(encoding="utf-8"))

            # Guardian link generation + approval request + unlock verification
            url = view.setup_or_rotate_link()
            self.assertEqual(url, "http://127.0.0.1:8081/friend/tok-abc")
            view.request_guardian_approval(
                GuardianActionType.EMERGENCY_BYPASS, "Urgent call", 15
            )
            self.assertEqual(len(view._pending_requests), 1)

            self.assertFalse(
                view.verify_and_unlock_action(
                    GuardianActionType.EMERGENCY_BYPASS, "WRONG-KEY", 15
                )
            )
            self.assertTrue(
                view.verify_and_unlock_action(
                    GuardianActionType.EMERGENCY_BYPASS, "MP-VALID-KEY", 15
                )
            )
            self.assertGreater(view.config.guardian.temporary_bypass_until_ms, 0)

            view.config.guardian.temporary_bypass_until_ms = 0
            view.check_guardian_approvals()
            self.assertEqual(view.config.guardian.temporary_bypass_until_ms, 9999999999999)

            # Night Curfew & Irreversible Adult Shield UI controls
            self.assertTrue(view.set_night_curfew_enabled(True))
            view.set_night_curfew_start(23, 0)
            self.assertTrue(view.config.night_curfew.enabled)
            self.assertEqual(view.config.night_curfew.start_hour, 23)

            import subprocess as _sp
            from momen_pro.blocker.adult_shield import AdultShieldEnforcer

            view.adult_shield_enforcer = AdultShieldEnforcer(
                helper_path=tmp_path / "shield-helper.py",
                runner=lambda cmd: _sp.CompletedProcess(cmd, 0, stdout="", stderr=""),
            )
            view.adult_shield_card.confirm_and_enable()
            self.assertTrue(view.config.adult_shield.locked)
            self.assertEqual(view.adult_shield_card.state_badge.get_text(), "PERMANENTLY ARMED")
            self.assertFalse(view.adult_shield_card.enable_btn.get_visible())
            self.assertTrue(view.adult_shield_card.reapply_btn.get_visible())

    def test_anti_uninstall_and_prayer_overlay(self) -> None:
        cfg = BlockerConfig(enabled=True, anti_uninstall_enabled=True)
        confirmed: list[PrayerName] = []
        bypassed: list[BlockerConfig] = []

        overlay = PrayerOverlayWindow(
            payload=OverlayTriggerPayload(
                action="show",
                title="It's Asr Time",
                message="Pause and offer Asr.",
                badge="PRAYER WINDOW ACTIVE",
                prayer_name=PrayerName.ASR.value,
                prayer_label="Asr",
                remaining_minutes=25,
            ),
            blocker_config=cfg,
            on_prayer_confirmed=confirmed.append,
            on_bypass_granted=bypassed.append,
            fullscreen=False,
        )

        # Set offline Guardian PIN and test emergency unlock
        from momen_pro.blocker.guardian_client import set_local_guardian_pin

        set_local_guardian_pin(cfg.guardian, "SECRET-PIN-786")
        overlay.guardian_key_entry.set_text("WRONG-PIN")
        self.assertFalse(overlay._attempt_emergency_unlock())
        self.assertEqual(bypassed, [])

        overlay.guardian_key_entry.set_text("SECRET-PIN-786")
        self.assertTrue(overlay._attempt_emergency_unlock())
        self.assertEqual(len(bypassed), 1)

        # Also test hold-to-confirm prayer completion on overlay
        overlay.complete_hold()
        self.assertEqual(confirmed, [PrayerName.ASR])

        # Missed-prayer lock & Night Curfew overlays hide prayer check-in hold button
        overlay.update_payload(
            OverlayTriggerPayload(
                action="show",
                title="Fajr Missed — Blocked for Today",
                badge="WHOLE-DAY GUARD ACTIVE",
                is_missed_lock=True,
            ),
            cfg,
        )
        self.assertFalse(overlay.hold_overlay.get_visible())


if __name__ == "__main__":
    unittest.main()
