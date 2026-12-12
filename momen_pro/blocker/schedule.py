"""Prayer blocking schedule evaluator, snooze/grace logic, and SHA-256 PIN verification.

Ports ``src/blocker/scheduleEvaluator.ts``, ``src/blocker/sha256.ts``, and
``BlockerPrefs.evaluateEnforcement`` to Python using ``momen_pro.models``.
"""

from __future__ import annotations

import hashlib
import hmac
import inspect
from dataclasses import dataclass
from datetime import datetime
from typing import Sequence

from momen_pro.models import (
    PRAYER_ARABIC,
    PRAYER_LABELS,
    ActivePrayerWindow,
    BlockerConfig,
    CalculationMethodName,
    Coordinates,
    DailyPrayerWindow,
    Fiqh,
    GuardianState,
    PrayerName,
    PrayerSchedule,
    PrayerWindowConfig,
    ScheduleEvaluation,
)

DEFAULT_PRAYER_SCHEDULES: tuple[PrayerSchedule, ...] = (
    PrayerSchedule(
        name=PrayerName.FAJR,
        label=PRAYER_LABELS[PrayerName.FAJR],
        arabic=PRAYER_ARABIC[PrayerName.FAJR],
        time="05:15 AM",
        start_minutes=5 * 60 + 15,
        end_minutes=6 * 60 + 45,
    ),
    PrayerSchedule(
        name=PrayerName.ZUHR,
        label=PRAYER_LABELS[PrayerName.ZUHR],
        arabic=PRAYER_ARABIC[PrayerName.ZUHR],
        time="12:45 PM",
        start_minutes=12 * 60 + 45,
        end_minutes=16 * 60 + 10,
    ),
    PrayerSchedule(
        name=PrayerName.ASR,
        label=PRAYER_LABELS[PrayerName.ASR],
        arabic=PRAYER_ARABIC[PrayerName.ASR],
        time="04:10 PM",
        start_minutes=16 * 60 + 10,
        end_minutes=17 * 60 + 35,
    ),
    PrayerSchedule(
        name=PrayerName.MAGHRIB,
        label=PRAYER_LABELS[PrayerName.MAGHRIB],
        arabic=PRAYER_ARABIC[PrayerName.MAGHRIB],
        time="05:35 PM",
        start_minutes=17 * 60 + 35,
        end_minutes=19 * 60 + 15,
    ),
    PrayerSchedule(
        name=PrayerName.ISHA,
        label=PRAYER_LABELS[PrayerName.ISHA],
        arabic=PRAYER_ARABIC[PrayerName.ISHA],
        time="07:15 PM",
        start_minutes=19 * 60 + 15,
        end_minutes=23 * 60 + 59,
    ),
)


def sha256_hex(value: str) -> str:
    """Return the lowercase UTF-8 SHA-256 hex digest of *value*."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_secret(value: str) -> str:
    """Normalize a Guardian secret key, approval code, or PIN before hashing."""
    return value.strip().upper()


def hash_guardian_secret(value: str) -> str:
    """Hash a Guardian secret key or PIN consistently with guardian-web/store.js."""
    return sha256_hex(normalize_secret(value))


def verify_guardian_pin(candidate: str, expected_hash: str | None) -> bool:
    """Constant-time verification of a Guardian secret key or PIN against a SHA-256 hex hash."""
    if not expected_hash or not isinstance(candidate, str):
        return False
    normalized = normalize_secret(candidate)
    if not normalized:
        return False
    expected = expected_hash.strip().lower()
    if len(expected) != 64:
        return False
    candidate_hash = sha256_hex(normalized)
    if hmac.compare_digest(candidate_hash, expected):
        return True
    # Also support hashes computed without case-folding (e.g. case-sensitive custom PINs).
    raw_trimmed = candidate.strip()
    if raw_trimmed != normalized:
        return hmac.compare_digest(sha256_hex(raw_trimmed), expected)
    return False


def local_day_key(now: datetime | None = None) -> str:
    """Return local calendar YYYY-MM-DD key matching src/checkins/day.ts."""
    dt = now or datetime.now()
    return dt.strftime("%Y-%m-%d")


def now_epoch_ms(now: datetime | None = None) -> int:
    """Return epoch milliseconds for *now* (or current system time)."""
    dt = now or datetime.now()
    return int(dt.timestamp() * 1000)


def is_bypass_active(guardian: GuardianState, now_ms: int | None = None) -> bool:
    """Return True if an emergency bypass / snooze grant is currently active."""
    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    return int(guardian.temporary_bypass_until_ms) > current_ms


def remaining_bypass_minutes(until_ms: int, now_ms: int | None = None) -> int:
    """Return remaining whole minutes (rounded up, minimum 1 if active) for a bypass/pass."""
    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    if until_ms <= current_ms:
        return 0
    return max(1, (int(until_ms) - current_ms + 59_999) // 60_000)


def compute_snooze_until_ms(minutes: int, now_ms: int | None = None) -> int:
    """Compute a future epoch-ms deadline for a temporary snooze/bypass."""
    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    clamped = max(1, min(240, round(minutes)))
    return current_ms + clamped * 60_000


def get_prayer_schedules(
    coordinates: Coordinates | None = None,
    fiqh: Fiqh = Fiqh.HANAFI,
    calculation_method: CalculationMethodName = CalculationMethodName.MWL,
    now: datetime | None = None,
) -> list[PrayerSchedule]:
    """Compute today's prayer schedules via momen_pro.core.prayer_times when available."""
    dt = now or datetime.now()
    try:
        from momen_pro.core import prayer_times as core_pt  # type: ignore

        calc_fn = getattr(core_pt, "calculate_schedules", None)
        if callable(calc_fn):
            sig = inspect.signature(calc_fn)
            kwargs: dict[str, object] = {}
            params = sig.parameters
            if "coordinates" in params:
                kwargs["coordinates"] = coordinates
            if "fiqh" in params:
                kwargs["fiqh"] = fiqh
            if "calculation_method" in params:
                kwargs["calculation_method"] = calculation_method
            elif "method" in params:
                kwargs["method"] = calculation_method
            if "target_date" in params:
                kwargs["target_date"] = dt
            elif "date" in params:
                kwargs["date"] = dt
            elif "for_date" in params:
                kwargs["for_date"] = dt
            elif "now" in params:
                kwargs["now"] = dt
            result = calc_fn(**kwargs)
            if result:
                return list(result)
    except Exception:
        pass
    return list(DEFAULT_PRAYER_SCHEDULES)


def _normalize_offered(offered_prayers: Sequence[PrayerName | str]) -> set[PrayerName]:
    offered: set[PrayerName] = set()
    for item in offered_prayers:
        if isinstance(item, PrayerName):
            offered.add(item)
        else:
            try:
                offered.add(PrayerName(str(item).strip().lower()))
            except ValueError:
                continue
    return offered


def evaluate_blocker_schedule(
    offered_prayers: Sequence[PrayerName | str],
    *,
    window_minutes: int = 30,
    block_on_missed_prayer: bool = False,
    grace_minutes: int = 0,
    window_config: PrayerWindowConfig | None = None,
    coordinates: Coordinates | None = None,
    fiqh: Fiqh = Fiqh.HANAFI,
    calculation_method: CalculationMethodName = CalculationMethodName.MWL,
    now: datetime | None = None,
    schedules: Sequence[PrayerSchedule] | None = None,
) -> ScheduleEvaluation:
    """Evaluate today's prayer schedules against offered check-ins and blocker window settings."""
    dt = now or datetime.now()
    offered_set = _normalize_offered(offered_prayers)

    if window_config is not None:
        effective_block_missed = window_config.block_on_missed_prayer
        effective_grace = max(0, min(60, int(window_config.grace_minutes)))
    else:
        effective_block_missed = block_on_missed_prayer
        effective_grace = max(0, min(60, int(grace_minutes)))

    resolved_schedules = (
        list(schedules)
        if schedules is not None
        else get_prayer_schedules(
            coordinates=coordinates,
            fiqh=fiqh,
            calculation_method=calculation_method,
            now=dt,
        )
    )

    current_minutes = dt.hour * 60 + dt.minute
    midnight = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    midnight_ms = int(midnight.timestamp() * 1000)

    active_window: ActivePrayerWindow | None = None
    missed_prayers: list[PrayerName] = []
    missed_prayer_labels: list[str] = []
    daily_windows: list[DailyPrayerWindow] = []

    for sched in resolved_schedules:
        offered = sched.name in offered_set
        raw_duration = (
            window_config.duration_for(sched.name)
            if window_config is not None
            else window_minutes
        )
        safe_duration = max(1, min(240, round(raw_duration or 30)))
        window_end_minutes = min(sched.end_minutes, sched.start_minutes + safe_duration)
        block_start_minutes = min(window_end_minutes, sched.start_minutes + effective_grace)

        start_ms = midnight_ms + sched.start_minutes * 60_000
        end_ms = midnight_ms + window_end_minutes * 60_000

        prayer_enabled = (
            window_config.is_prayer_enabled(sched.name)
            if window_config is not None
            else True
        )

        if prayer_enabled and not offered:
            if block_start_minutes <= current_minutes < window_end_minutes:
                active_window = ActivePrayerWindow(
                    prayer_name=sched.name,
                    prayer_label=sched.label,
                    remaining_minutes=max(1, window_end_minutes - current_minutes),
                    start_ms=start_ms,
                    end_ms=end_ms,
                )
            elif current_minutes >= sched.start_minutes + safe_duration:
                missed_prayers.append(sched.name)
                missed_prayer_labels.append(sched.label)

        daily_windows.append(
            DailyPrayerWindow(
                prayer_name=sched.name,
                prayer_label=sched.label,
                start_ms=start_ms,
                end_ms=end_ms,
                offered=offered,
            )
        )

    return ScheduleEvaluation(
        day_key=local_day_key(dt),
        active_window=active_window,
        missed_prayers=missed_prayers,
        missed_prayer_labels=missed_prayer_labels,
        is_locked_for_day=effective_block_missed and len(missed_prayers) > 0,
        daily_windows=daily_windows,
    )


@dataclass
class EnforcementStatus:
    """Combined runtime enforcement verdict incorporating config, schedule, and bypass state."""

    should_block: bool
    bypass_active: bool
    active_window: ActivePrayerWindow | None
    missed_prayers: list[PrayerName]
    missed_prayer_labels: list[str]
    is_locked_for_day: bool
    reason: str
    evaluation: ScheduleEvaluation

    @property
    def active_prayer_label(self) -> str | None:
        return self.active_window.prayer_label if self.active_window else None

    @property
    def missed_prayer_label(self) -> str | None:
        return self.missed_prayer_labels[0] if self.missed_prayer_labels else None


def evaluate_enforcement(
    config: BlockerConfig,
    offered_prayers: Sequence[PrayerName | str],
    *,
    coordinates: Coordinates | None = None,
    fiqh: Fiqh = Fiqh.HANAFI,
    calculation_method: CalculationMethodName = CalculationMethodName.MWL,
    now: datetime | None = None,
    schedules: Sequence[PrayerSchedule] | None = None,
) -> EnforcementStatus:
    """Evaluate full blocker enforcement status (enabled + schedule + bypass/snooze)."""
    dt = now or datetime.now()
    now_ms = now_epoch_ms(dt)

    # Sync window_config defaults cleanly with top-level BlockerConfig fields
    pw_cfg = config.prayer_windows
    if pw_cfg.window_minutes != config.window_minutes or pw_cfg.block_on_missed_prayer != config.block_on_missed_prayer:
        pw_cfg = PrayerWindowConfig(
            window_minutes=config.window_minutes,
            enabled_prayers=list(pw_cfg.enabled_prayers),
            block_on_missed_prayer=config.block_on_missed_prayer,
            grace_minutes=pw_cfg.grace_minutes,
            per_prayer_minutes=dict(pw_cfg.per_prayer_minutes),
        )

    evaluation = evaluate_blocker_schedule(
        offered_prayers,
        window_config=pw_cfg,
        coordinates=coordinates,
        fiqh=fiqh,
        calculation_method=calculation_method,
        now=dt,
        schedules=schedules,
    )

    bypass_active = is_bypass_active(config.guardian, now_ms=now_ms)
    if not config.enabled:
        return EnforcementStatus(
            should_block=False,
            bypass_active=bypass_active,
            active_window=evaluation.active_window,
            missed_prayers=evaluation.missed_prayers,
            missed_prayer_labels=evaluation.missed_prayer_labels,
            is_locked_for_day=evaluation.is_locked_for_day,
            reason="disabled",
            evaluation=evaluation,
        )

    if bypass_active:
        return EnforcementStatus(
            should_block=False,
            bypass_active=True,
            active_window=evaluation.active_window,
            missed_prayers=evaluation.missed_prayers,
            missed_prayer_labels=evaluation.missed_prayer_labels,
            is_locked_for_day=evaluation.is_locked_for_day,
            reason="bypass",
            evaluation=evaluation,
        )

    if evaluation.active_window is not None:
        return EnforcementStatus(
            should_block=True,
            bypass_active=False,
            active_window=evaluation.active_window,
            missed_prayers=evaluation.missed_prayers,
            missed_prayer_labels=evaluation.missed_prayer_labels,
            is_locked_for_day=evaluation.is_locked_for_day,
            reason="active_window",
            evaluation=evaluation,
        )

    if evaluation.is_locked_for_day:
        return EnforcementStatus(
            should_block=True,
            bypass_active=False,
            active_window=None,
            missed_prayers=evaluation.missed_prayers,
            missed_prayer_labels=evaluation.missed_prayer_labels,
            is_locked_for_day=True,
            reason="missed_prayer",
            evaluation=evaluation,
        )

    return EnforcementStatus(
        should_block=False,
        bypass_active=False,
        active_window=None,
        missed_prayers=evaluation.missed_prayers,
        missed_prayer_labels=evaluation.missed_prayer_labels,
        is_locked_for_day=False,
        reason="clear",
        evaluation=evaluation,
    )
