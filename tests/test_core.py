"""Comprehensive unit tests for momen_pro.core."""

from __future__ import annotations

import io
import json
import os
import stat
import tempfile
import unittest
import wave
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from momen_pro.core import (
    ALL_DHIKR_ITEM_IDS,
    DEFAULT_PRAYER_SCHEDULES,
    DEFAULT_SELECTED_DHIKR,
    DHIKR_CATEGORIES,
    DHIKR_LABELS,
    NAME_MAX_LENGTH,
    POPULAR_CITIES,
    QURANIC_REFLECTIONS,
    CalculationParameters,
    CheckinManager,
    IntentionsSource,
    Madhab,
    NotificationService,
    PolarCircleResolution,
    PrayerTimes,
    Storage,
    add_darood,
    add_qadha,
    add_quran,
    build_intentions,
    calculate_schedules,
    calculate_streak,
    day_key,
    detect_ip_location,
    detect_location,
    ensure_chime_wav,
    find_city,
    format_day,
    get_prayer_states,
    manual_city_location,
    manual_coordinates_location,
    play_chime,
    qibla_direction,
    roll_to_today,
    search_cities,
    toggle_prayer,
    toggle_routine,
    validate_coordinates,
    validate_username,
    xdg_config_dir,
    xdg_data_dir,
)
from momen_pro.models import (
    BlockerConfig,
    CalculationMethodName,
    CheckinDayState,
    Coordinates,
    Fiqh,
    IntentionKey,
    OnboardingState,
    PrayerName,
    PrayerStatus,
)


class PrayerTimesTests(unittest.TestCase):
    """Verify pure Python astronomical prayer times match adhan JS reference values."""

    def test_reference_cities_match_adhan_js(self) -> None:
        cases = [
            (
                "Makkah",
                Coordinates(21.4225, 39.8262),
                date(2026, 3, 21),
                CalculationMethodName.MAKKAH,
                Fiqh.SHAFII,
                {
                    "fajr": "2026-03-21T02:08:00Z",
                    "sunrise": "2026-03-21T03:24:00Z",
                    "dhuhr": "2026-03-21T09:28:00Z",
                    "asr": "2026-03-21T12:53:00Z",
                    "maghrib": "2026-03-21T15:32:00Z",
                    "isha": "2026-03-21T17:02:00Z",
                },
                324.892299,
            ),
            (
                "London",
                Coordinates(51.5074, -0.1278),
                date(2026, 6, 21),
                CalculationMethodName.MWL,
                Fiqh.HANAFI,
                {
                    "fajr": "2026-06-21T00:02:00Z",
                    "sunrise": "2026-06-21T03:43:00Z",
                    "dhuhr": "2026-06-21T12:03:00Z",
                    "asr": "2026-06-21T17:40:00Z",
                    "maghrib": "2026-06-21T20:22:00Z",
                    "isha": "2026-06-22T00:02:00Z",
                },
                118.987219,
            ),
            (
                "New York",
                Coordinates(40.7128, -74.0060),
                date(2026, 1, 15),
                CalculationMethodName.ISNA,
                Fiqh.SHAFII,
                {
                    "fajr": "2026-01-15T10:58:00Z",
                    "sunrise": "2026-01-15T12:18:00Z",
                    "dhuhr": "2026-01-15T17:07:00Z",
                    "asr": "2026-01-15T19:35:00Z",
                    "maghrib": "2026-01-15T21:53:00Z",
                    "isha": "2026-01-15T23:14:00Z",
                },
                58.481697,
            ),
            (
                "Karachi",
                Coordinates(24.8607, 67.0011),
                date(2026, 8, 14),
                CalculationMethodName.KARACHI,
                Fiqh.HANAFI,
                {
                    "fajr": "2026-08-13T23:44:00Z",
                    "sunrise": "2026-08-14T01:06:00Z",
                    "dhuhr": "2026-08-14T07:38:00Z",
                    "asr": "2026-08-14T12:13:00Z",
                    "maghrib": "2026-08-14T14:07:00Z",
                    "isha": "2026-08-14T15:28:00Z",
                },
                267.741060,
            ),
            (
                "Tehran",
                Coordinates(35.6892, 51.3890),
                date(2026, 11, 10),
                CalculationMethodName.TEHRAN,
                Fiqh.SHAFII,
                {
                    "fajr": "2026-11-10T01:39:00Z",
                    "sunrise": "2026-11-10T03:05:00Z",
                    "dhuhr": "2026-11-10T08:18:00Z",
                    "asr": "2026-11-10T11:10:00Z",
                    "maghrib": "2026-11-10T13:50:00Z",
                    "isha": "2026-11-10T14:39:00Z",
                },
                218.401110,
            ),
            (
                "Cairo",
                Coordinates(30.0444, 31.2357),
                date(2026, 5, 1),
                CalculationMethodName.EGYPT,
                Fiqh.SHAFII,
                {
                    "fajr": "2026-05-01T01:37:00Z",
                    "sunrise": "2026-05-01T03:12:00Z",
                    "dhuhr": "2026-05-01T09:53:00Z",
                    "asr": "2026-05-01T13:29:00Z",
                    "maghrib": "2026-05-01T16:32:00Z",
                    "isha": "2026-05-01T17:57:00Z",
                },
                136.137264,
            ),
            (
                "Singapore",
                Coordinates(1.3521, 103.8198),
                date(2026, 4, 10),
                CalculationMethodName.SINGAPORE,
                Fiqh.SHAFII,
                {
                    "fajr": "2026-04-09T21:45:00Z",
                    "sunrise": "2026-04-09T23:03:00Z",
                    "dhuhr": "2026-04-10T05:08:00Z",
                    "asr": "2026-04-10T08:18:00Z",
                    "maghrib": "2026-04-10T11:11:00Z",
                    "isha": "2026-04-10T12:20:00Z",
                },
                293.021549,
            ),
            (
                "Dubai",
                Coordinates(25.2048, 55.2708),
                date(2026, 9, 20),
                CalculationMethodName.DUBAI,
                Fiqh.SHAFII,
                {
                    "fajr": "2026-09-20T00:49:00Z",
                    "sunrise": "2026-09-20T02:04:00Z",
                    "dhuhr": "2026-09-20T08:15:00Z",
                    "asr": "2026-09-20T11:42:00Z",
                    "maghrib": "2026-09-20T14:21:00Z",
                    "isha": "2026-09-20T15:35:00Z",
                },
                258.231316,
            ),
        ]

        for name, coords, target_date, method, fiqh, expected, expected_qibla in cases:
            with self.subTest(city=name):
                params = CalculationParameters.for_method(method=method, fiqh=fiqh)
                pt = PrayerTimes.calculate(coords, target_date, params)
                for key, iso in expected.items():
                    actual = getattr(pt, key).strftime("%Y-%m-%dT%H:%M:%SZ")
                    self.assertEqual(actual, iso, f"{name} {key} mismatch")
                self.assertAlmostEqual(qibla_direction(coords), expected_qibla, places=4)

    def test_hanafi_asr_is_later_than_shafi(self) -> None:
        coords = Coordinates(31.5204, 74.3587)  # Lahore
        d = date(2026, 5, 15)
        shafi = PrayerTimes.calculate(
            coords, d, CalculationParameters.for_method(CalculationMethodName.KARACHI, Fiqh.SHAFII)
        )
        hanafi = PrayerTimes.calculate(
            coords, d, CalculationParameters.for_method(CalculationMethodName.KARACHI, Fiqh.HANAFI)
        )
        self.assertEqual(shafi.fajr, hanafi.fajr)
        self.assertEqual(shafi.dhuhr, hanafi.dhuhr)
        self.assertEqual(shafi.maghrib, hanafi.maghrib)
        self.assertGreater(hanafi.asr, shafi.asr)
        diff_minutes = (hanafi.asr - shafi.asr).total_seconds() / 60.0
        self.assertGreaterEqual(diff_minutes, 30.0)

    def test_all_remaining_methods_compute_ordered_times(self) -> None:
        coords = Coordinates(41.0082, 28.9784)  # Istanbul
        d = date(2026, 4, 1)
        for method in (
            CalculationMethodName.KUWAIT,
            CalculationMethodName.QATAR,
            CalculationMethodName.TURKEY,
            CalculationMethodName.MOONSIGHTING,
        ):
            with self.subTest(method=method):
                pt = PrayerTimes.calculate(coords, d, CalculationParameters.for_method(method))
                self.assertLess(pt.fajr, pt.sunrise)
                self.assertLess(pt.sunrise, pt.dhuhr)
                self.assertLess(pt.dhuhr, pt.asr)
                self.assertLess(pt.asr, pt.maghrib)
                self.assertLess(pt.maghrib, pt.isha)

    def test_polar_circle_resolution(self) -> None:
        tromso = Coordinates(69.6492, 18.9553)
        summer = date(2026, 6, 21)
        unresolved = CalculationParameters.for_method(CalculationMethodName.MWL)
        with self.assertRaises(ValueError):
            PrayerTimes.calculate(tromso, summer, unresolved)

        aqrab_yaum = CalculationParameters.for_method(CalculationMethodName.MWL)
        aqrab_yaum.polar_circle_resolution = PolarCircleResolution.AQRAB_YAUM
        pt = PrayerTimes.calculate(tromso, summer, aqrab_yaum)
        self.assertLess(pt.fajr, pt.dhuhr)

    def test_calculate_schedules_and_get_prayer_states(self) -> None:
        fallback = calculate_schedules(None)
        self.assertEqual(fallback, DEFAULT_PRAYER_SCHEDULES)

        # New York EST (UTC-5) on 2026-01-15
        est = timezone(timedelta(hours=-5))
        coords = Coordinates(40.7128, -74.0060)
        schedules = calculate_schedules(
            coords,
            fiqh=Fiqh.SHAFII,
            target_date=datetime(2026, 1, 15, 12, 0, tzinfo=est),
            method=CalculationMethodName.ISNA,
            tz=est,
        )
        self.assertEqual([s.name for s in schedules], list(PrayerName))
        self.assertEqual(schedules[0].time, "05:58 AM")  # 10:58Z - 5h
        self.assertEqual(schedules[1].time, "12:07 PM")  # 17:07Z - 5h

        # Simulate 11:40 AM EST -> Fajr past, Zuhr upcoming (within 45m), Asr/Maghrib/Isha future
        now = datetime(2026, 1, 15, 11, 40, tzinfo=est)
        states = get_prayer_states(
            [PrayerName.FAJR],
            now=now,
            coordinates=coords,
            fiqh=Fiqh.SHAFII,
            method=CalculationMethodName.ISNA,
            tz=est,
        )
        self.assertEqual(states[0].status, PrayerStatus.COMPLETED)
        self.assertEqual(states[0].status_text, "Offered")
        self.assertEqual(states[1].status, PrayerStatus.UPCOMING)
        self.assertEqual(states[1].status_text, "About to arrive")
        self.assertEqual(states[1].time_remaining, "In 27m")
        self.assertEqual(states[2].status, PrayerStatus.FUTURE)

        # Simulate 12:30 PM EST -> Zuhr active
        active_now = datetime(2026, 1, 15, 12, 30, tzinfo=est)
        active_states = get_prayer_states(
            [],
            now=active_now,
            coordinates=coords,
            fiqh=Fiqh.SHAFII,
            method=CalculationMethodName.ISNA,
            tz=est,
        )
        self.assertEqual(active_states[0].status, PrayerStatus.PAST)
        self.assertEqual(active_states[1].status, PrayerStatus.ACTIVE)
        self.assertEqual(active_states[1].status_text, "Active now")
        self.assertIn("left", active_states[1].time_remaining or "")


class StorageTests(unittest.TestCase):
    """Verify XDG storage persistence, corruption recovery, and 0600 secrets."""

    def test_xdg_env_resolution(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"XDG_CONFIG_HOME": "/tmp/cfg-test", "XDG_DATA_HOME": "/tmp/data-test"},
        ):
            self.assertEqual(xdg_config_dir(), Path("/tmp/cfg-test/momen-pro"))
            self.assertEqual(xdg_data_dir(), Path("/tmp/data-test/momen-pro"))

    def test_roundtrip_and_secret_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage = Storage(config_dir=root / "cfg", data_dir=root / "data")

            onboarding = OnboardingState(
                user_name="Amina",
                target_prayers=4,
                target_darood=50,
                adhkar_routines=["Morning azkar", "Daily Istighfar"],
                target_recitation=2,
                recitation_unit="Pages",
                target_qadha=1,
                fiqh=Fiqh.SHAFII,
                calculation_method=CalculationMethodName.ISNA,
                location_name="Toronto, Canada",
                coordinates=Coordinates(43.6532, -79.3832),
                flow_completed=True,
            )
            storage.save_onboarding(onboarding)
            loaded_ob = storage.load_onboarding()
            self.assertEqual(loaded_ob, onboarding)

            checkin = CheckinDayState(
                day="2026-05-10",
                prayers=[PrayerName.FAJR, PrayerName.ZUHR],
                darood=25,
                quran=2,
                qadha=1,
                routines=["Morning azkar"],
            )
            storage.save_checkins(checkin)
            self.assertEqual(storage.load_checkins(), checkin)

            blocker = BlockerConfig(enabled=True, window_minutes=40)
            storage.save_blocker_config(blocker)
            loaded_blocker = storage.load_blocker_config()
            self.assertTrue(loaded_blocker.enabled)
            self.assertEqual(loaded_blocker.window_minutes, 40)

            storage.set_secret("guardian_pin_hash", "abc123deadbeef")
            self.assertEqual(storage.get_secret("guardian_pin_hash"), "abc123deadbeef")
            mode = stat.S_IMODE(storage.secrets_path.stat().st_mode)
            self.assertEqual(mode, 0o600)

            self.assertTrue(storage.delete_secret("guardian_pin_hash"))
            self.assertIsNone(storage.get_secret("guardian_pin_hash"))

    def test_corrupt_json_falls_back_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage = Storage(config_dir=root / "cfg", data_dir=root / "data")
            storage.onboarding_path.parent.mkdir(parents=True, exist_ok=True)
            storage.onboarding_path.write_text("{corrupt json!!!", encoding="utf-8")
            storage.checkins_path.parent.mkdir(parents=True, exist_ok=True)
            storage.checkins_path.write_text("not-json", encoding="utf-8")

            self.assertEqual(storage.load_onboarding(), OnboardingState())
            self.assertIsNone(storage.load_checkins())


class CheckinsAndStatsTests(unittest.TestCase):
    """Verify Day key, midnight rollover, Intention targets, and streaks."""

    def test_day_key_uses_local_date_not_utc(self) -> None:
        # 2026-03-01 23:30 UTC-5 -> 2026-03-02 04:30 UTC; must return 2026-03-01
        tz_minus5 = timezone(timedelta(hours=-5))
        late_night = datetime(2026, 3, 1, 23, 30, tzinfo=tz_minus5)
        self.assertEqual(late_night.strftime("%Y-%m-%d"), "2026-03-01")
        # Naive datetime preserves its local calendar date
        self.assertEqual(day_key(datetime(2026, 11, 14, 23, 55)), "2026-11-14")
        self.assertEqual(format_day(date(2025, 11, 14)), "Friday, November 14")

    def test_build_intentions_filters_zero_targets_and_evaluates_kept(self) -> None:
        source = IntentionsSource(
            target_prayers=3,
            target_darood=0,
            target_recitation=10,
            recitation_unit="Ayahs",
            target_qadha=0,
            routines=["Morning azkar", "Evening azkar"],
        )
        checkin = CheckinDayState(
            day="2026-05-10",
            prayers=[PrayerName.FAJR, PrayerName.ASR, PrayerName.ISHA],
            darood=0,
            quran=5,
            qadha=0,
            routines=["Morning azkar"],
        )
        intentions = build_intentions(source, checkin)
        keys = [i.key for i in intentions]
        self.assertEqual(keys, [IntentionKey.PRAYER, IntentionKey.DHIKR, IntentionKey.QURAN])

        prayer_int, dhikr_int, quran_int = intentions
        self.assertTrue(prayer_int.kept)
        self.assertEqual(prayer_int.target_label, "3 of the five prayers")
        self.assertFalse(dhikr_int.kept)
        self.assertEqual(dhikr_int.done, 1)
        self.assertEqual(dhikr_int.target, 2)
        self.assertFalse(quran_int.kept)
        self.assertEqual(quran_int.target_label, "10 ayahs")

    def test_pure_mutations_clamp_and_deduplicate(self) -> None:
        c = CheckinDayState.empty("2026-05-10")
        c = toggle_prayer(c, PrayerName.FAJR)
        c = toggle_prayer(c, PrayerName.FAJR)
        self.assertEqual(c.prayers, [])
        c = toggle_routine(c, "Morning azkar")
        self.assertEqual(c.routines, ["Morning azkar"])
        c = add_darood(c, 10)
        c = add_darood(c, -25)
        self.assertEqual(c.darood, 0)
        c = add_quran(c, 5)
        c = add_qadha(c, -3)
        self.assertEqual(c.quran, 5)
        self.assertEqual(c.qadha, 0)

    def test_fractional_para_juz_targets_and_checkins(self) -> None:
        source = IntentionsSource(
            target_prayers=5,
            target_recitation=0.5,
            recitation_unit="Para (Juz)",
        )
        c = CheckinDayState.empty("2026-05-10")
        c = add_quran(c, 0.25)
        self.assertEqual(c.quran, 0.25)
        intentions = build_intentions(source, c)
        quran_int = [i for i in intentions if i.key == IntentionKey.QURAN][0]
        self.assertEqual(quran_int.target_label, "0.5 para (juz)")
        self.assertFalse(quran_int.kept)

        c = add_quran(c, 0.25)
        self.assertEqual(c.quran, 0.5)
        intentions = build_intentions(source, c)
        quran_int = [i for i in intentions if i.key == IntentionKey.QURAN][0]
        self.assertTrue(quran_int.kept)

        # Whole float target formats cleanly without trailing .0
        whole_source = IntentionsSource(
            target_prayers=5,
            target_recitation=1.0,
            recitation_unit="Para (Juz)",
        )
        c = add_quran(c, 0.5)
        self.assertEqual(c.quran, 1)
        self.assertIsInstance(c.quran, int)
        whole_int = [i for i in build_intentions(whole_source, c) if i.key == IntentionKey.QURAN][0]
        self.assertEqual(whole_int.target_label, "1 para (juz)")
        self.assertTrue(whole_int.kept)

    def test_midnight_rollover_archives_prior_day_and_computes_streak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            storage = Storage(config_dir=root / "cfg", data_dir=root / "data")
            mgr = CheckinManager(storage)

            day1 = datetime(2026, 5, 10, 9, 0)
            day2 = datetime(2026, 5, 11, 9, 0)
            day3 = datetime(2026, 5, 12, 9, 0)

            mgr.load(now=day1)
            for p in PrayerName:
                mgr.mark_prayer_offered(p, now=day1)

            # Roll over to day 2
            self.assertTrue(mgr.roll_if_needed(now=day2))
            self.assertEqual(mgr.state.day, "2026-05-11")
            self.assertEqual(mgr.state.prayers, [])

            for p in PrayerName:
                mgr.mark_prayer_offered(p, now=day2)

            # Roll over to day 3 (day 3 in progress with 2 prayers -> streak still 2)
            mgr.mark_prayer_offered(PrayerName.FAJR, now=day3)
            mgr.mark_prayer_offered(PrayerName.ZUHR, now=day3)

            stats = mgr.get_stats(OnboardingState(target_prayers=5), now=day3)
            self.assertEqual(stats.streak_days, 2)
            self.assertEqual(stats.offered_today, 2)
            self.assertEqual(len(stats.weekly_progress), 7)
            self.assertEqual([w.label for w in stats.weekly_progress], [
                "Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Jumu'ah"
            ])
            today_ring = [w for w in stats.weekly_progress if w.is_today]
            self.assertEqual(len(today_ring), 1)
            self.assertEqual(today_ring[0].offered_count, 2)

            # Complete day 3 -> streak becomes 3
            for p in (PrayerName.ASR, PrayerName.MAGHRIB, PrayerName.ISHA):
                mgr.mark_prayer_offered(p, now=day3)
            stats_done = mgr.get_stats(OnboardingState(target_prayers=5), now=day3)
            self.assertEqual(stats_done.streak_days, 3)

            # Check roll_to_today pure helper
            rolled, did_roll = roll_to_today(CheckinDayState.empty("2026-05-10"), now=day3)
            self.assertTrue(did_roll)
            self.assertEqual(rolled.day, "2026-05-12")


class LocationTests(unittest.TestCase):
    """Verify city search, coordinate validation, and IP/GeoClue2 fallbacks."""

    def test_popular_cities_and_search(self) -> None:
        self.assertEqual(len(POPULAR_CITIES), 12)
        self.assertEqual(search_cities("pakistan")[0].name, "Lahore")
        self.assertEqual(find_city("makkah").name, "Makkah")
        res = manual_city_location("London")
        self.assertIsNotNone(res)
        assert res is not None
        self.assertEqual(res.location_name, "London, United Kingdom")
        self.assertEqual(res.source, "city")

    def test_validate_coordinates(self) -> None:
        coords = validate_coordinates(21.4225, 39.8262)
        self.assertEqual(coords, Coordinates(21.4225, 39.8262))
        with self.assertRaises(ValueError):
            validate_coordinates(95.0, 0.0)
        with self.assertRaises(ValueError):
            validate_coordinates(0.0, 181.0)
        with self.assertRaises(ValueError):
            validate_coordinates(float("nan"), 0.0)

        manual = manual_coordinates_location(21.42, 39.82)
        self.assertEqual(manual.location_name, "Makkah, Saudi Arabia")

    def test_ip_geolocation_and_fallback(self) -> None:
        payload = json.dumps({
            "latitude": 51.5074,
            "longitude": -0.1278,
            "city": "London",
            "country_name": "United Kingdom",
        }).encode("utf-8")

        fake_resp = mock.MagicMock()
        fake_resp.status = 200
        fake_resp.read.return_value = payload
        fake_resp.__enter__.return_value = fake_resp

        with mock.patch("urllib.request.urlopen", return_value=fake_resp):
            loc = detect_ip_location()
            self.assertIsNotNone(loc)
            assert loc is not None
            self.assertEqual(loc.location_name, "London, United Kingdom")
            self.assertEqual(loc.source, "ip")

        with mock.patch("momen_pro.core.location.detect_geoclue2", return_value=None):
            with mock.patch("momen_pro.core.location.detect_ip_location", return_value=None):
                self.assertIsNone(detect_location(allow_ip_fallback=True))
                self.assertIsNone(detect_location(allow_ip_fallback=False))


class NotificationsTests(unittest.TestCase):
    """Verify WAV chime generation, non-blocking chime, and desktop notifications."""

    def test_chime_wav_generation_and_disabled_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "chime.wav"
            out = ensure_chime_wav(wav_path)
            self.assertTrue(out.exists())
            with wave.open(str(out), "rb") as w:
                self.assertEqual(w.getnchannels(), 1)
                self.assertGreater(w.getnframes(), 1000)

            self.assertFalse(play_chime(sound_file=out, enabled=False))

    def test_notification_service_with_mock_gio_app(self) -> None:
        mock_app = mock.MagicMock()
        svc = NotificationService(gio_app=mock_app)
        sent = svc.send_prayer_notification(PrayerName.FAJR, "05:15 AM", play_sound=False)
        self.assertTrue(sent)
        mock_app.send_notification.assert_called_once()


class DhikrDataAndValidationTests(unittest.TestCase):
    """Verify dhikr catalog, Quranic reflections, and username validation."""

    def test_dhikr_catalog_and_reflections_integrity(self) -> None:
        self.assertEqual(len(DHIKR_CATEGORIES), 5)
        self.assertEqual(len(ALL_DHIKR_ITEM_IDS), 18)
        self.assertEqual(set(DHIKR_LABELS.keys()), set(ALL_DHIKR_ITEM_IDS))
        for item_id in DEFAULT_SELECTED_DHIKR:
            self.assertIn(item_id, ALL_DHIKR_ITEM_IDS)
        for key in (
            "splash",
            "prayers",
            "darood",
            "remembrance",
            "recitation",
            "missed_prayers",
            "username",
            "prayer_settings",
            "arrival",
        ):
            self.assertIn(key, QURANIC_REFLECTIONS)
            self.assertTrue(QURANIC_REFLECTIONS[key].arabic_text)

    def test_username_validation_matches_ts_rules(self) -> None:
        self.assertEqual(
            validate_username("   "),
            (False, "Please tell us your name so we can greet you."),
        )
        self.assertEqual(
            validate_username("Ali123"),
            (False, "Use letters, spaces, hyphens and apostrophes only."),
        )
        self.assertEqual(
            validate_username("Waqas!"),
            (False, "Use letters, spaces, hyphens and apostrophes only."),
        )
        self.assertEqual(
            validate_username("A"),
            (False, "That name needs at least two letters."),
        )
        self.assertEqual(
            validate_username("A" * (NAME_MAX_LENGTH + 1)),
            (False, f"Keep it to {NAME_MAX_LENGTH} characters or fewer."),
        )
        # Valid Latin, punctuation, Arabic, and Urdu names
        for valid in ("Waqas", "Al-Amin", "Mu’adh", "Dr. Zayd", "أحمد", "عمر فاروق"):
            with self.subTest(name=valid):
                self.assertEqual(validate_username(valid), (True, None))


if __name__ == "__main__":
    unittest.main()
