"""Comprehensive unit tests for the Linux Prayer Blocker subsystem."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from momen_pro.blocker.daemon import (
    GuardDaemon,
    OverlayIpcServer,
    OverlayTriggerPayload,
    get_systemd_service_status,
    install_systemd_service,
    render_systemd_unit,
    send_overlay_ipc,
    uninstall_systemd_service,
)
from momen_pro.blocker.guardian_client import (
    DEFAULT_GUARDIAN_SERVER_URL,
    GuardianApiError,
    GuardianClient,
    can_change_window_minutes,
    can_disable_blocker,
    can_remove_blocked_item,
    has_guardian_lock,
    normalize_server_url,
    poll_and_apply_approvals,
    set_local_guardian_pin,
    setup_or_rotate_guardian_link,
    sync_guardian_status,
    verify_and_unlock,
    verify_local_guardian_pin,
)
from momen_pro.blocker.hosts_blocker import (
    BEGIN_MARKER,
    END_MARKER,
    HostsBlocker,
    expand_websites,
    generate_pkexec_helper_script,
    is_valid_domain,
    normalize_domain,
    parse_managed_domains,
)
from momen_pro.blocker.linux_apps import (
    discover_installed_apps,
    extract_exec_binary,
    get_installed_blocked_apps,
    parse_desktop_file,
)
from momen_pro.blocker.process_blocker import (
    BlockAction,
    ProcessBlocker,
    ProcessInfo,
    match_process_to_app,
    scan_user_processes,
)
from momen_pro.blocker.schedule import (
    DEFAULT_PRAYER_SCHEDULES,
    compute_snooze_until_ms,
    evaluate_blocker_schedule,
    evaluate_enforcement,
    hash_guardian_secret,
    remaining_bypass_minutes,
    sha256_hex,
    verify_guardian_pin,
)
from momen_pro.models import (
    BlockedApp,
    BlockedWebsite,
    BlockerConfig,
    GuardianActionType,
    GuardianPermissions,
    GuardianState,
    PrayerName,
    PrayerWindowConfig,
)


class TestScheduleAndSha256(unittest.TestCase):
    def test_sha256_known_vectors(self) -> None:
        self.assertEqual(
            sha256_hex(""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )
        self.assertEqual(
            sha256_hex("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

    def test_guardian_pin_hash_and_verification(self) -> None:
        digest = hash_guardian_secret("  mp-abcd-2345-efgh ")
        self.assertEqual(digest, sha256_hex("MP-ABCD-2345-EFGH"))
        self.assertTrue(verify_guardian_pin("mp-abcd-2345-efgh", digest))
        self.assertTrue(verify_guardian_pin("MP-ABCD-2345-EFGH", digest))
        self.assertFalse(verify_guardian_pin("MP-WRONG-0000-0000", digest))
        self.assertFalse(verify_guardian_pin("", digest))
        self.assertFalse(verify_guardian_pin("1234", None))
        self.assertFalse(verify_guardian_pin("1234", "not-a-sha256"))

    def test_get_prayer_schedules_with_coordinates(self) -> None:
        from momen_pro.blocker.schedule import get_prayer_schedules
        from momen_pro.models import Coordinates

        scheds = get_prayer_schedules(
            coordinates=Coordinates(latitude=21.4225, longitude=39.8262),
            now=datetime(2026, 6, 15, 12, 0, 0),
        )
        self.assertEqual(len(scheds), 5)
        self.assertEqual([s.name for s in scheds], [
            PrayerName.FAJR,
            PrayerName.ZUHR,
            PrayerName.ASR,
            PrayerName.MAGHRIB,
            PrayerName.ISHA,
        ])

    def test_evaluate_active_prayer_window(self) -> None:
        # Default Zuhr starts at 12:45
        now = datetime(2026, 6, 15, 12, 55, 0)
        ev = evaluate_blocker_schedule(
            [PrayerName.FAJR],
            window_minutes=30,
            block_on_missed_prayer=True,
            now=now,
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertEqual(ev.day_key, "2026-06-15")
        self.assertIsNotNone(ev.active_window)
        assert ev.active_window is not None
        self.assertEqual(ev.active_window.prayer_name, PrayerName.ZUHR)
        self.assertEqual(ev.active_window.remaining_minutes, 20)
        self.assertEqual(ev.missed_prayers, [])
        self.assertFalse(ev.is_locked_for_day)

    def test_evaluate_grace_period_and_offered_prayer(self) -> None:
        # Zuhr starts at 12:45; with 10m grace, 12:50 should NOT be active yet
        pw_cfg = PrayerWindowConfig(window_minutes=30, grace_minutes=10)
        ev_grace = evaluate_blocker_schedule(
            [PrayerName.FAJR],
            window_config=pw_cfg,
            now=datetime(2026, 6, 15, 12, 50, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertIsNone(ev_grace.active_window)

        # At 12:55, grace has elapsed so blocking is active (20m left in 30m window)
        ev_active = evaluate_blocker_schedule(
            [PrayerName.FAJR],
            window_config=pw_cfg,
            now=datetime(2026, 6, 15, 12, 55, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertIsNotNone(ev_active.active_window)
        assert ev_active.active_window is not None
        self.assertEqual(ev_active.active_window.remaining_minutes, 20)

        # Once Zuhr is marked offered, active window disappears
        ev_offered = evaluate_blocker_schedule(
            [PrayerName.FAJR, PrayerName.ZUHR],
            window_config=pw_cfg,
            now=datetime(2026, 6, 15, 12, 55, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertIsNone(ev_offered.active_window)

    def test_evaluate_missed_prayer_and_bypass(self) -> None:
        now = datetime(2026, 6, 15, 14, 0, 0)
        now_ms = int(now.timestamp() * 1000)

        cfg = BlockerConfig(
            enabled=True,
            window_minutes=30,
            block_on_missed_prayer=True,
        )
        status = evaluate_enforcement(
            cfg,
            [PrayerName.FAJR],  # Zuhr missed at 12:45 + 30m = 13:15
            now=now,
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertTrue(status.should_block)
        self.assertTrue(status.is_locked_for_day)
        self.assertEqual(status.reason, "missed_prayer")
        self.assertEqual(status.missed_prayers, [PrayerName.ZUHR])

        # Apply 15-min snooze/bypass
        cfg.guardian.temporary_bypass_until_ms = compute_snooze_until_ms(15, now_ms=now_ms)
        self.assertEqual(remaining_bypass_minutes(cfg.guardian.temporary_bypass_until_ms, now_ms=now_ms), 15)
        bypassed = evaluate_enforcement(
            cfg,
            [PrayerName.FAJR],
            now=now,
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertFalse(bypassed.should_block)
        self.assertTrue(bypassed.bypass_active)
        self.assertEqual(bypassed.reason, "bypass")


class TestGuardianClient(unittest.TestCase):
    def test_normalize_server_url(self) -> None:
        self.assertEqual(DEFAULT_GUARDIAN_SERVER_URL, "https://momen-pro-guardian.vercel.app")
        self.assertEqual(normalize_server_url(""), DEFAULT_GUARDIAN_SERVER_URL)
        self.assertEqual(normalize_server_url("127.0.0.1:8081/"), "http://127.0.0.1:8081")
        self.assertEqual(normalize_server_url("https://guard.example.com///"), "https://guard.example.com")

    def test_client_endpoints_with_mock_transport(self) -> None:
        calls: list[tuple[str, str, dict | None]] = []

        def transport(method: str, url: str, payload: dict | None, timeout: float):
            calls.append((method, url, payload))
            if url.endswith("/api/guardian/register"):
                return 201, {
                    "profileId": "mp_1234",
                    "friendToken": "tok_abc",
                    "friendPath": "/guardian/mp_1234?token=tok_abc",
                    "secretKeyHash": hash_guardian_secret("MP-AAAA-BBBB-CCCC"),
                    "permissions": {
                        "allowUninstallApproval": True,
                        "allowEmergencyBypass": True,
                        "allowAppInstallApproval": False,
                        "canViewMissedPrayers": True,
                    },
                }
            if "/api/guardian/poll/" in url:
                return 200, {
                    "profileId": "mp_1234",
                    "approvals": [
                        {
                            "id": "apr_1",
                            "requestId": "req_1",
                            "action": "emergency_bypass",
                            "appName": None,
                            "durationMinutes": 20,
                            "createdAtMs": 1000,
                            "expiresAtMs": 9999999999999,
                        }
                    ],
                    "requests": [
                        {
                            "id": "req_1",
                            "type": "emergency_bypass",
                            "status": "approved",
                            "createdAtMs": 1000,
                            "durationMinutes": 20,
                        }
                    ],
                }
            if url.endswith("/api/guardian/verify"):
                return 200, {
                    "valid": True,
                    "action": "emergency_bypass",
                    "method": "approval_code",
                    "expiresAtMs": 5555555555,
                }
            return 200, {"ok": True, "consumedIds": ["apr_1"]}

        client = GuardianClient("http://127.0.0.1:8081", transport=transport)
        cfg = BlockerConfig(enabled=True)
        link = setup_or_rotate_guardian_link(
            cfg,
            user_name="Ahmad",
            friend_name="Bilal",
            client=client,
        )
        self.assertEqual(link, "http://127.0.0.1:8081/guardian/mp_1234?token=tok_abc")
        self.assertEqual(cfg.guardian.profile_id, "mp_1234")
        self.assertFalse(cfg.guardian.permissions.allow_app_install_approval)

        poll = client.poll_approvals("mp_1234", ack_ids=["apr_0"])
        self.assertEqual(len(poll.approvals), 1)
        self.assertEqual(poll.approvals[0].action, GuardianActionType.EMERGENCY_BYPASS)
        self.assertEqual(len(poll.requests), 1)

        ok, _msg = verify_and_unlock(
            cfg,
            "AP-1234-5678",
            action=GuardianActionType.EMERGENCY_BYPASS,
            client=client,
        )
        self.assertTrue(ok)
        self.assertEqual(cfg.guardian.temporary_bypass_until_ms, 5555555555)

        ev = evaluate_blocker_schedule(
            [],
            window_minutes=30,
            now=datetime(2026, 6, 15, 12, 50, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        sync_res = sync_guardian_status(cfg, ev, client=client)
        self.assertIsNotNone(sync_res)
        self.assertTrue(any(url.endswith("/api/guardian/status") for _, url, _ in calls))

        approvals, requests = poll_and_apply_approvals(cfg, client=client)
        self.assertEqual(len(approvals), 1)
        self.assertEqual(len(requests), 1)
        self.assertEqual(cfg.guardian.temporary_bypass_until_ms, 9999999999999)
        self.assertTrue(any(url.endswith("/api/guardian/ack") for _, url, _ in calls))

    def test_rotate_404_falls_back_to_register(self) -> None:
        def transport(method: str, url: str, payload: dict | None, timeout: float):
            if url.endswith("/api/guardian/rotate"):
                return 404, {"error": "Profile not found"}
            if url.endswith("/api/guardian/register"):
                return 201, {
                    "profileId": "mp_new_srv",
                    "friendToken": "tok_new",
                    "friendPath": "/guardian/mp_new_srv?token=tok_new",
                    "secretKeyHash": hash_guardian_secret("MP-NEW1-NEW2-NEW3"),
                    "permissions": {},
                }
            return 404, {"error": "unknown"}

        cfg = BlockerConfig(enabled=True)
        cfg.guardian.profile_id = "mp_old_local"
        client = GuardianClient("https://momen-pro-guardian.vercel.app", transport=transport)
        link = setup_or_rotate_guardian_link(cfg, client=client)
        self.assertEqual(
            link, "https://momen-pro-guardian.vercel.app/guardian/mp_new_srv?token=tok_new"
        )
        self.assertEqual(cfg.guardian.profile_id, "mp_new_srv")

    def test_offline_pin_verification_and_lock_guards(self) -> None:
        cfg = BlockerConfig(enabled=True, anti_uninstall_enabled=True)
        set_local_guardian_pin(cfg.guardian, "482910")
        self.assertTrue(verify_local_guardian_pin(cfg.guardian, "482910"))
        self.assertFalse(verify_local_guardian_pin(cfg.guardian, "000000"))

        # Simulate offline server during verification
        def failing_transport(method: str, url: str, payload: dict | None, timeout: float):
            raise GuardianApiError("offline")

        cfg.guardian.profile_id = "mp_offline"
        client = GuardianClient(transport=failing_transport)

        ok_bad, _ = verify_and_unlock(cfg, "wrong", client=client, now_ms=1000)
        self.assertFalse(ok_bad)

        ok_good, _ = verify_and_unlock(
            cfg,
            "482910",
            action=GuardianActionType.UNINSTALL_APP,
            client=client,
            now_ms=1000,
        )
        self.assertTrue(ok_good)
        self.assertFalse(cfg.anti_uninstall_enabled)

        # Lock guard checks during active prayer window
        ev = evaluate_blocker_schedule(
            [],
            window_minutes=30,
            now=datetime(2026, 6, 15, 12, 50, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        allowed, reason = can_disable_blocker(cfg, ev, now_ms=1000)
        self.assertFalse(allowed)
        self.assertIsNotNone(reason)
        self.assertFalse(can_remove_blocked_item(cfg, ev, now_ms=1000)[0])
        self.assertFalse(can_change_window_minutes(cfg, ev, now_ms=1000)[0])

        # Once emergency bypass is granted, modifications are allowed
        verify_and_unlock(
            cfg,
            "482910",
            action=GuardianActionType.EMERGENCY_BYPASS,
            duration_minutes=15,
            client=client,
            now_ms=1000,
        )
        self.assertTrue(can_disable_blocker(cfg, ev, now_ms=2000)[0])


class TestLinuxAppsDiscovery(unittest.TestCase):
    def test_extract_exec_binary(self) -> None:
        self.assertEqual(extract_exec_binary("/usr/bin/discord --start-minimized %U"), "discord")
        self.assertEqual(
            extract_exec_binary("env BAMF_DESKTOP_FILE_HINT=/a.desktop /opt/telegram/Telegram -- %u"),
            "Telegram",
        )
        self.assertEqual(
            extract_exec_binary("flatpak run --branch=stable com.discordapp.Discord"),
            "discord",
        )
        self.assertEqual(extract_exec_binary('"/opt/My App/my-app" %F'), "my-app")

    def test_discover_desktop_files_priority_and_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            user_dir = root / "user_apps"
            sys_dir = root / "sys_apps"
            user_dir.mkdir()
            sys_dir.mkdir()

            # System Discord entry
            (sys_dir / "discord.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Discord System\n"
                "Exec=/usr/bin/discord %U\n"
                "Icon=discord\n"
                "Categories=Network;InstantMessaging;\n"
                "\n"
                "[Desktop Action Quit]\n"
                "Name=Quit Discord\n"
                "Exec=/usr/bin/kill-discord\n",
                encoding="utf-8",
            )
            # User override for discord.desktop
            (user_dir / "discord.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Discord Custom\n"
                "Exec=/home/user/bin/discord --ozone-platform=wayland %U\n"
                "Icon=discord-custom\n",
                encoding="utf-8",
            )
            # Non-social app
            (sys_dir / "org.gnome.TextEditor.desktop").write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Text Editor\n"
                "Exec=gnome-text-editor %U\n"
                "Icon=org.gnome.TextEditor\n"
                "Categories=Utility;TextEditor;\n",
                encoding="utf-8",
            )
            # Hidden entry & Momen Pro self entry should be excluded
            (sys_dir / "hidden.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Hidden\nExec=hidden\nNoDisplay=true\n",
                encoding="utf-8",
            )
            (sys_dir / "momen-pro.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Momen Pro\nExec=momen-pro\n",
                encoding="utf-8",
            )

            entries = discover_installed_apps(search_dirs=[user_dir, sys_dir])
            self.assertEqual([e.desktop_id for e in entries], ["discord.desktop", "org.gnome.TextEditor.desktop"])
            self.assertEqual(entries[0].name, "Discord Custom")
            self.assertEqual(entries[0].exec_name, "discord")
            self.assertEqual(entries[0].icon_name, "discord-custom")
            self.assertTrue(entries[0].is_social_hint)
            self.assertFalse(entries[1].is_social_hint)

            blocked_apps = get_installed_blocked_apps(search_dirs=[user_dir, sys_dir])
            self.assertEqual(len(blocked_apps), 2)
            self.assertEqual(blocked_apps[0].app_id, "discord.desktop")


class TestProcessBlocker(unittest.TestCase):
    def _make_fake_proc(
        self,
        proc_root: Path,
        pid: int,
        *,
        comm: str,
        cmdline: list[str],
        exe_target: str | None = None,
    ) -> None:
        pdir = proc_root / str(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "comm").write_text(comm + "\n", encoding="utf-8")
        (pdir / "cmdline").write_bytes(b"\x00".join(s.encode("utf-8") for s in cmdline) + b"\x00")
        if exe_target is not None:
            os.symlink(exe_target, pdir / "exe")

    def test_scan_match_and_pause_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp)
            # 15-char truncated comm for telegram-desktop
            self._make_fake_proc(
                proc_root,
                42001,
                comm="telegram-deskto",
                cmdline=["/usr/bin/telegram-desktop", "--"],
            )
            # Wrapper electron process running discord
            self._make_fake_proc(
                proc_root,
                42002,
                comm="electron",
                cmdline=["/usr/bin/electron", "/usr/lib/discord/app.asar"],
            )
            # Google Chrome actual binary (/opt/google/chrome/chrome) matched via google-chrome-stable
            self._make_fake_proc(
                proc_root,
                42005,
                comm="chrome",
                cmdline=["/opt/google/chrome/chrome", "--type=zygote"],
            )
            # Protected shell process must never match
            self._make_fake_proc(
                proc_root,
                42003,
                comm="bash",
                cmdline=["/bin/bash"],
            )
            # Momen Pro itself must never match
            self._make_fake_proc(
                proc_root,
                42004,
                comm="python3",
                cmdline=["/usr/bin/python3", "-m", "momen_pro.main"],
            )

            apps = [
                BlockedApp(app_id="telegram.desktop", label="Telegram", exec_name="telegram-desktop"),
                BlockedApp(app_id="discord.desktop", label="Discord", exec_name="Discord"),
                BlockedApp(app_id="google-chrome.desktop", label="Google Chrome", exec_name="google-chrome-stable"),
                BlockedApp(app_id="bash.desktop", label="Bash", exec_name="bash"),
            ]

            scanned = scan_user_processes(proc_root=proc_root, uid=os.getuid())
            pids = {p.pid for p in scanned}
            self.assertEqual(pids, {42001, 42002, 42003, 42004, 42005})

            signals_sent: list[tuple[int, int]] = []
            blocker = ProcessBlocker(
                proc_root=proc_root,
                uid=os.getuid(),
                action=BlockAction.PAUSE,
                signal_fn=lambda pid, sig: signals_sent.append((pid, sig)),
            )

            events = blocker.enforce(apps, active=True)
            self.assertEqual({e.pid for e in events}, {42001, 42002, 42005})
            self.assertEqual(
                sorted(signals_sent),
                [
                    (42001, int(signal.SIGSTOP)),
                    (42002, int(signal.SIGSTOP)),
                    (42005, int(signal.SIGSTOP)),
                ],
            )

            # Second enforce while paused should not re-STOP already paused PIDs
            events_again = blocker.enforce(apps, active=True)
            self.assertEqual(events_again, [])

            # Deactivating resumes with SIGCONT
            resumed = blocker.enforce(apps, active=False)
            self.assertEqual({e.pid for e in resumed}, {42001, 42002, 42005})
            self.assertTrue(all(e.action == BlockAction.RESUME for e in resumed))
            self.assertIn((42001, int(signal.SIGCONT)), signals_sent)
            self.assertIn((42002, int(signal.SIGCONT)), signals_sent)

    def test_terminate_mode(self) -> None:
        proc = ProcessInfo(pid=9999, uid=1000, comm="steam", exe_name="steam", cmdline=("/usr/bin/steam",))
        app = BlockedApp(app_id="steam.desktop", label="Steam", exec_name="steam")
        self.assertEqual(match_process_to_app(proc, [app]), app)


class TestHostsBlocker(unittest.TestCase):
    def test_domain_normalization_and_expansion(self) -> None:
        self.assertEqual(normalize_domain("HTTPS://Instagram.com/reels?x=1"), "instagram.com")
        self.assertTrue(is_valid_domain("reddit.com"))
        self.assertFalse(is_valid_domain("localhost"))
        self.assertFalse(is_valid_domain("bad domain\n127.0.0.1"))

        expanded = expand_websites(
            [
                BlockedWebsite(domain="instagram.com", include_subdomains=True),
                BlockedWebsite(domain="www.youtube.com", include_subdomains=True),
                BlockedWebsite(domain="disabled.com", enabled=False),
            ]
        )
        self.assertEqual(expanded, ["instagram.com", "www.instagram.com", "www.youtube.com"])

    def test_apply_and_clear_hosts_section_temp_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hosts_path = Path(tmp) / "hosts"
            hosts_path.write_text(
                "127.0.0.1 localhost\n::1 localhost\n",
                encoding="utf-8",
            )
            blocker = HostsBlocker(hosts_path=hosts_path, use_pkexec=False)

            res1 = blocker.apply_block(
                [
                    BlockedWebsite(domain="instagram.com"),
                    BlockedWebsite(domain="reddit.com", include_subdomains=False),
                ]
            )
            self.assertTrue(res1.success)
            self.assertTrue(res1.changed)
            text = hosts_path.read_text(encoding="utf-8")
            self.assertIn("127.0.0.1 localhost", text)
            self.assertIn(BEGIN_MARKER, text)
            self.assertIn("127.0.0.1 instagram.com", text)
            self.assertIn("::1 www.instagram.com", text)
            self.assertIn("127.0.0.1 reddit.com", text)
            self.assertNotIn("www.reddit.com", text)
            self.assertIn(END_MARKER, text)
            self.assertTrue(blocker.is_blocked())
            self.assertEqual(
                blocker.get_blocked_domains(),
                ["instagram.com", "www.instagram.com", "reddit.com"],
            )

            # Idempotent re-apply produces changed=False
            res2 = blocker.apply_block(
                [
                    BlockedWebsite(domain="instagram.com"),
                    BlockedWebsite(domain="reddit.com", include_subdomains=False),
                ]
            )
            self.assertTrue(res2.success)
            self.assertFalse(res2.changed)

            # Clear removes only the managed block
            cleared = blocker.clear_block()
            self.assertTrue(cleared.success)
            self.assertTrue(cleared.changed)
            final_text = hosts_path.read_text(encoding="utf-8")
            self.assertEqual(final_text, "127.0.0.1 localhost\n::1 localhost\n")
            self.assertFalse(blocker.is_blocked())
            self.assertEqual(parse_managed_domains(final_text), [])

    def test_pkexec_helper_script_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hosts_path = Path(tmp) / "hosts"
            hosts_path.write_text("127.0.0.1 localhost\n", encoding="utf-8")
            helper_path = Path(tmp) / "hosts-helper.py"
            helper_path.write_text(generate_pkexec_helper_script(), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(helper_path),
                    "--hosts-path",
                    str(hosts_path),
                    "--apply",
                    "youtube.com",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("127.0.0.1 youtube.com", hosts_path.read_text(encoding="utf-8"))

            proc_clear = subprocess.run(
                [
                    sys.executable,
                    str(helper_path),
                    "--hosts-path",
                    str(hosts_path),
                    "--clear",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_clear.returncode, 0, proc_clear.stderr)
            self.assertEqual(hosts_path.read_text(encoding="utf-8"), "127.0.0.1 localhost\n")


class TestDaemonAndSystemd(unittest.TestCase):
    def test_daemon_tick_enforces_and_releases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hosts_path = root / "hosts"
            hosts_path.write_text("127.0.0.1 localhost\n", encoding="utf-8")
            proc_root = root / "proc"
            pdir = proc_root / "51234"
            pdir.mkdir(parents=True)
            (pdir / "comm").write_text("discord\n", encoding="utf-8")
            (pdir / "cmdline").write_bytes(b"/usr/bin/discord\x00")

            signals: list[tuple[int, int]] = []
            proc_blocker = ProcessBlocker(
                proc_root=proc_root,
                uid=os.getuid(),
                action=BlockAction.PAUSE,
                signal_fn=lambda pid, sig: signals.append((pid, sig)),
            )
            hosts_blocker = HostsBlocker(hosts_path=hosts_path, use_pkexec=False)

            offered: list[PrayerName] = [PrayerName.FAJR]
            cfg = BlockerConfig(
                enabled=True,
                blocked_apps=[BlockedApp(app_id="discord.desktop", label="Discord", exec_name="discord")],
                blocked_websites=[BlockedWebsite(domain="youtube.com")],
                window_minutes=30,
                show_fullscreen_overlay=True,
            )

            overlays_shown: list[OverlayTriggerPayload] = []
            overlays_dismissed: list[OverlayTriggerPayload] = []

            daemon = GuardDaemon(
                config_loader=lambda: cfg,
                offered_loader=lambda: offered,
                process_blocker=proc_blocker,
                hosts_blocker=hosts_blocker,
                on_overlay_trigger=overlays_shown.append,
                on_overlay_dismiss=overlays_dismissed.append,
                use_ipc=False,
            )

            # During Zuhr active window (12:50)
            res_active = daemon.tick(now=datetime(2026, 6, 15, 12, 50, 0))
            self.assertTrue(res_active.status.should_block)
            self.assertEqual(len(res_active.process_events), 1)
            self.assertTrue(hosts_blocker.is_blocked())
            self.assertEqual(len(overlays_shown), 1)
            self.assertIn("Zuhr", overlays_shown[0].title)
            self.assertIn((51234, int(signal.SIGSTOP)), signals)

            # Once user checks in Zuhr, next tick releases processes, hosts, and overlay
            offered.append(PrayerName.ZUHR)
            res_clear = daemon.tick(now=datetime(2026, 6, 15, 12, 52, 0))
            self.assertFalse(res_clear.status.should_block)
            self.assertFalse(hosts_blocker.is_blocked())
            self.assertEqual(len(overlays_dismissed), 1)
            self.assertIn((51234, int(signal.SIGCONT)), signals)

    def test_daemon_asyncio_and_overlay_ipc(self) -> None:
        async def _run() -> None:
            with tempfile.TemporaryDirectory() as tmp:
                sock_path = Path(tmp) / "overlay.sock"
                received: list[OverlayTriggerPayload] = []
                server = OverlayIpcServer(received.append, socket_path=sock_path)
                await server.start()
                try:
                    payload = OverlayTriggerPayload(
                        action="show",
                        title="It's Asr Time",
                        message="Pause and pray.",
                        badge="PRAYER WINDOW ACTIVE",
                        prayer_name="asr",
                        prayer_label="Asr",
                        remaining_minutes=25,
                    )
                    sent = send_overlay_ipc(payload, socket_path=sock_path)
                    self.assertTrue(sent)
                    await asyncio.sleep(0.05)
                    self.assertEqual(len(received), 1)
                    self.assertEqual(received[0].title, "It's Asr Time")
                finally:
                    await server.stop()

            cfg = BlockerConfig(enabled=False)
            daemon = GuardDaemon(
                config_loader=lambda: cfg,
                offered_loader=lambda: [],
                use_ipc=False,
            )
            ticks = await daemon.run_asyncio(interval_seconds=0.05, max_ticks=2)
            self.assertEqual(ticks, 2)

        asyncio.run(_run())

    def test_systemd_unit_generation_and_install(self) -> None:
        unit = render_systemd_unit(exec_start="/usr/bin/momen-pro --daemon")
        self.assertIn("[Unit]", unit)
        self.assertIn("ExecStart=/usr/bin/momen-pro --daemon", unit)
        self.assertIn("WantedBy=graphical-session.target", unit)

        with tempfile.TemporaryDirectory() as tmp:
            svc_path = Path(tmp) / "systemd" / "user" / "momen-pro-blocker.service"
            cmds: list[list[str]] = []

            def fake_runner(cmd):
                cmds.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0, stdout="active\n", stderr="")

            res = install_systemd_service(
                service_path=svc_path,
                exec_start="/usr/bin/momen-pro --daemon",
                enable=True,
                start=True,
                runner=fake_runner,
            )
            self.assertTrue(svc_path.exists())
            self.assertTrue(res.enabled)
            self.assertTrue(res.started)
            self.assertIsNone(res.systemctl_error)

            status = get_systemd_service_status(service_path=svc_path, runner=fake_runner)
            self.assertTrue(status.installed)
            self.assertTrue(status.enabled)
            self.assertTrue(status.active)

            removed = uninstall_systemd_service(service_path=svc_path, runner=fake_runner)
            self.assertTrue(removed)
            self.assertFalse(svc_path.exists())

    def test_overlay_spawn_fallback_when_not_on_path(self) -> None:
        from unittest.mock import patch
        from momen_pro.blocker.daemon import resolve_overlay_command

        with patch("momen_pro.blocker.daemon.shutil.which", return_value=None):
            self.assertEqual(
                resolve_overlay_command(),
                [sys.executable, "-m", "momen_pro.main", "--overlay"],
            )

        with tempfile.TemporaryDirectory() as tmp:
            missing_sock = Path(tmp) / "missing.sock"
            cfg = BlockerConfig(
                enabled=True,
                window_minutes=30,
                show_fullscreen_overlay=True,
            )
            daemon = GuardDaemon(
                config_loader=lambda: cfg,
                offered_loader=lambda: [],
                ipc_socket_path=missing_sock,
                use_ipc=True,
                spawn_overlay_fallback=True,
            )
            with (
                patch("momen_pro.blocker.daemon.shutil.which", return_value=None),
                patch("momen_pro.blocker.daemon.subprocess.Popen") as popen_mock,
            ):
                daemon.tick(now=datetime(2026, 6, 15, 12, 50, 0))
                popen_mock.assert_called_once()
                self.assertEqual(
                    popen_mock.call_args[0][0],
                    [sys.executable, "-m", "momen_pro.main", "--overlay"],
                )


class TestNightCurfewAndAdultShield(unittest.TestCase):
    def test_night_curfew_overnight_window_11pm_to_fajr(self) -> None:
        from momen_pro.models import NightCurfewConfig

        cfg = BlockerConfig(
            enabled=True,
            night_curfew=NightCurfewConfig(enabled=True, start_hour=23, start_minute=0),
        )
        # 10:59 PM -> inactive
        ev_before = evaluate_blocker_schedule(
            [],
            night_curfew=cfg.night_curfew,
            now=datetime(2026, 6, 15, 22, 59, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
            tomorrow_schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertFalse(ev_before.curfew_active)

        # 11:15 PM -> active until tomorrow's Fajr (05:15 => 45 + 315 = 360 min)
        st_night = evaluate_enforcement(
            cfg,
            [],
            now=datetime(2026, 6, 15, 23, 15, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertTrue(st_night.should_block)
        self.assertTrue(st_night.curfew_active)
        self.assertEqual(st_night.reason, "night_curfew")
        self.assertEqual(st_night.curfew_remaining_minutes, 360)

        # 03:00 AM -> still active until Fajr (05:15 => 135 min)
        st_predawn = evaluate_enforcement(
            cfg,
            [],
            now=datetime(2026, 6, 16, 3, 0, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertTrue(st_predawn.should_block)
        self.assertTrue(st_predawn.curfew_active)
        self.assertEqual(st_predawn.curfew_remaining_minutes, 135)

        # 05:15 AM (Fajr starts) -> curfew inactive
        ev_fajr = evaluate_blocker_schedule(
            [],
            night_curfew=cfg.night_curfew,
            now=datetime(2026, 6, 16, 5, 15, 0),
            schedules=DEFAULT_PRAYER_SCHEDULES,
            tomorrow_schedules=DEFAULT_PRAYER_SCHEDULES,
        )
        self.assertFalse(ev_fajr.curfew_active)

    def test_adult_shield_storage_irreversibility_and_rules(self) -> None:
        from momen_pro.blocker.adult_shield import (
            ADULT_SHIELD_BEGIN,
            AdultShieldEnforcer,
            merge_adult_hosts_content,
            render_chromium_policy_json,
            render_firefox_policy_json,
            render_nftables_shield_ruleset,
            render_resolved_dropin,
            render_shield_systemd_unit,
        )
        from momen_pro.core.storage import Storage
        from momen_pro.models import AdultShieldConfig

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            storage = Storage(config_dir=tmp_path / "cfg", data_dir=tmp_path / "data")
            locked_cfg = BlockerConfig(
                enabled=True,
                adult_shield=AdultShieldConfig(locked=True, locked_at_ms=1700000000000),
            )
            storage.save_blocker_config(locked_cfg)

            # Attempting to save locked=False MUST NOT unlock adult_shield
            unlock_attempt = BlockerConfig(
                enabled=True,
                adult_shield=AdultShieldConfig(locked=False, locked_at_ms=None),
            )
            storage.save_blocker_config(unlock_attempt)
            reloaded = storage.load_blocker_config()
            self.assertTrue(reloaded.adult_shield.locked)
            self.assertEqual(reloaded.adult_shield.locked_at_ms, 1700000000000)

            # Hosts merge preserves prayer-window block and installs adult block
            merged = merge_adult_hosts_content(
                "127.0.0.1 localhost\n# BEGIN MOMEN-PRO\n127.0.0.1 x.com\n# END MOMEN-PRO\n"
            )
            self.assertIn("# BEGIN MOMEN-PRO\n127.0.0.1 x.com\n# END MOMEN-PRO", merged)
            self.assertIn(ADULT_SHIELD_BEGIN, merged)
            self.assertIn("0.0.0.0 dns.google", merged)

            # Policy, DNS, nftables, and systemd generators
            self.assertIn('"Enabled": false', render_firefox_policy_json())
            self.assertIn('"DnsOverHttpsMode": "off"', render_chromium_policy_json())
            self.assertIn("185.228.168.10", render_resolved_dropin())
            nft = render_nftables_shield_ruleset()
            self.assertIn('oifname { "tun*", "wg*", "ppp*" } drop', nft)
            self.assertIn("51820", nft)
            self.assertIn("ExecStart=/usr/sbin/nft", render_shield_systemd_unit())

            cmds: list[list[str]] = []

            def fake_runner(cmd):
                cmds.append(list(cmd))
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            enforcer = AdultShieldEnforcer(
                helper_path=tmp_path / "adult-shield-installer.py",
                runner=fake_runner,
            )
            res = enforcer.apply_system_shield(reloaded.adult_shield)
            self.assertTrue(res.success)
            self.assertTrue(res.used_pkexec)
            self.assertEqual(cmds[0][0], "pkexec")

    def test_daemon_blocks_browsers_in_curfew_and_kills_vpns_when_shield_locked(self) -> None:
        from momen_pro.models import AdultShieldConfig, NightCurfewConfig

        with tempfile.TemporaryDirectory() as tmp:
            proc_root = Path(tmp) / "proc"
            for pid, comm, cmdline in (
                (1001, "firefox", ["/usr/bin/firefox"]),
                (1002, "openvpn", ["/usr/sbin/openvpn"]),
            ):
                pdir = proc_root / str(pid)
                pdir.mkdir(parents=True, exist_ok=True)
                (pdir / "comm").write_text(comm + "\n", encoding="utf-8")
                (pdir / "cmdline").write_bytes(
                    b"\x00".join(s.encode("utf-8") for s in cmdline) + b"\x00"
                )

            killed: list[tuple[int, int]] = []
            cfg = BlockerConfig(
                enabled=True,
                night_curfew=NightCurfewConfig(enabled=True, start_hour=23, start_minute=0),
                adult_shield=AdultShieldConfig(locked=True, locked_at_ms=1000),
            )
            daemon = GuardDaemon(
                config_loader=lambda: cfg,
                offered_loader=lambda: [],
                process_blocker=ProcessBlocker(
                    proc_root=proc_root,
                    uid=os.getuid(),
                    action=BlockAction.TERMINATE,
                    signal_fn=lambda pid, sig: killed.append((pid, sig)),
                ),
                use_ipc=False,
            )

            # During 23:30 curfew -> blocks browser (1001) AND kills VPN (1002)
            res_curfew = daemon.tick(now=datetime(2026, 6, 15, 23, 30, 0))
            self.assertTrue(res_curfew.status.curfew_active)
            self.assertEqual(res_curfew.overlay_payload.badge, "NIGHT CURFEW • UNTIL FAJR")
            self.assertIn((1001, signal.SIGTERM), killed)
            self.assertIn((1002, signal.SIGTERM), killed)

            # Outside prayer window & curfew (e.g. 10:00 AM with Fajr offered) -> VPN STILL killed 24/7
            killed.clear()
            daemon.offered_loader = lambda: [PrayerName.FAJR]
            res_day = daemon.tick(now=datetime(2026, 6, 15, 10, 0, 0))
            self.assertFalse(res_day.status.should_block)
            self.assertNotIn((1001, signal.SIGTERM), killed)
            self.assertIn((1002, signal.SIGTERM), killed)


if __name__ == "__main__":
    unittest.main()
