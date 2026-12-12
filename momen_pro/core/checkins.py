"""Daily Check-ins, Intention Target evaluation, local midnight rollover, and streak stats.

Follows GLOSSARY.md:
- A Day begins at local midnight (YYYY-MM-DD in local time, never UTC).
- An Intention owns one Target and is either kept or not kept for a given Day.
- A Check-in belongs to exactly one Day.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from momen_pro.core.storage import Storage, get_storage
from momen_pro.models import (
    PRAYER_NAMES,
    CheckinDayState,
    IntentionKey,
    IntentionTarget,
    OnboardingState,
    PrayerName,
)

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

# Python weekday(): Monday=0 .. Sunday=6
_WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

# Weekly ring row order matching PrayerStatsCard.tsx: Sat, Sun, Mon, Tue, Wed, Thu, Jumu'ah
_WEEK_RING_ORDER: tuple[tuple[int, str], ...] = (
    (5, "Sat"),
    (6, "Sun"),
    (0, "Mon"),
    (1, "Tue"),
    (2, "Wed"),
    (3, "Thu"),
    (4, "Jumu'ah"),
)


def _to_local_date(dt: datetime | date | None = None) -> date:
    if dt is None:
        return datetime.now().astimezone().date()
    if isinstance(dt, datetime):
        if dt.tzinfo is not None:
            return dt.astimezone().date()
        return dt.date()
    return dt


def day_key(dt: datetime | date | None = None) -> str:
    """Return local calendar date key 'YYYY-MM-DD' for a Day."""
    local_d = _to_local_date(dt)
    return f"{local_d.year:04d}-{local_d.month:02d}-{local_d.day:02d}"


def format_day(dt: datetime | date | None = None) -> str:
    """Format a Day as 'Friday, November 14' matching src/checkins/day.ts."""
    local_d = _to_local_date(dt)
    weekday = _WEEKDAYS[local_d.weekday()]
    month = _MONTHS[local_d.month - 1]
    return f"{weekday}, {month} {local_d.day}"


def _normalize_amount(value: int | float) -> int | float:
    """Normalize numeric recitation counts, avoiding float drift and trailing .0."""
    rounded = round(float(value), 4)
    if rounded <= 0.0:
        return 0
    if rounded.is_integer():
        return int(rounded)
    return rounded


def _format_amount(value: int | float) -> str:
    """Format an int or float cleanly without trailing '.0'."""
    norm = _normalize_amount(value)
    if isinstance(norm, int):
        return str(norm)
    return f"{norm:.4f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class IntentionsSource:
    """Target values extracted from OnboardingState for Intention evaluation."""

    target_prayers: int = 5
    target_darood: int = 0
    target_recitation: int | float = 0
    recitation_unit: str = "Ayahs"
    target_qadha: int = 0
    routines: tuple[str, ...] | list[str] = field(default_factory=tuple)

    @classmethod
    def from_onboarding(cls, state: OnboardingState) -> IntentionsSource:
        return cls(
            target_prayers=state.target_prayers,
            target_darood=state.target_darood,
            target_recitation=state.target_recitation,
            recitation_unit=state.recitation_unit,
            target_qadha=state.target_qadha,
            routines=state.active_routines(),
        )


def build_intentions(
    source: OnboardingState | IntentionsSource,
    checkin: CheckinDayState,
) -> list[IntentionTarget]:
    """Evaluate every active Intention Target against today's CheckinDayState.

    Matches src/checkins/intentions.ts:
    - Prayer is always present as a floor clamped to [1, 5].
    - Darood, Dhikr, Qur'an, and Qadha only appear when they have a real Target (> 0
      or non-empty routine list).
    """
    if isinstance(source, OnboardingState):
        src = IntentionsSource.from_onboarding(source)
    else:
        src = source

    intentions: list[IntentionTarget] = []

    prayer_target = min(len(PRAYER_NAMES), max(1, int(src.target_prayers)))
    offered_prayers = len(set(checkin.prayers))
    intentions.append(
        IntentionTarget(
            key=IntentionKey.PRAYER,
            title="Prayer",
            target_label=(
                "All five prayers"
                if prayer_target == len(PRAYER_NAMES)
                else f"{prayer_target} of the five prayers"
            ),
            target=prayer_target,
            done=offered_prayers,
            kept=offered_prayers >= prayer_target,
            unit="prayers",
        )
    )

    if src.target_darood > 0:
        intentions.append(
            IntentionTarget(
                key=IntentionKey.DAROOD,
                title="Darood o Salam",
                target_label=f"{src.target_darood} salawat",
                target=src.target_darood,
                done=checkin.darood,
                kept=checkin.darood >= src.target_darood,
                unit="salawat",
            )
        )

    routines = [r for r in src.routines if r != "No current routine"]
    if routines:
        done_routines = sum(1 for r in routines if r in checkin.routines)
        noun = "routine" if len(routines) == 1 else "routines"
        intentions.append(
            IntentionTarget(
                key=IntentionKey.DHIKR,
                title="Dhikr",
                target_label=f"{len(routines)} {noun}",
                target=len(routines),
                done=done_routines,
                kept=done_routines >= len(routines),
                unit=noun,
                routines=list(routines),
            )
        )

    if src.target_recitation > 0:
        unit = (src.recitation_unit or "Ayahs").lower()
        target_val = _normalize_amount(src.target_recitation)
        done_val = _normalize_amount(checkin.quran)
        intentions.append(
            IntentionTarget(
                key=IntentionKey.QURAN,
                title="Qur’an",
                target_label=f"{_format_amount(target_val)} {unit}",
                target=target_val,
                done=done_val,
                kept=float(done_val) >= float(target_val),
                unit=unit,
            )
        )

    if src.target_qadha > 0:
        intentions.append(
            IntentionTarget(
                key=IntentionKey.QADHA,
                title="Qadha",
                target_label=f"{src.target_qadha} makeup / day",
                target=src.target_qadha,
                done=checkin.qadha,
                kept=checkin.qadha >= src.target_qadha,
                unit="prayers",
            )
        )

    return intentions


def roll_to_today(
    state: CheckinDayState | None,
    now: datetime | date | None = None,
) -> tuple[CheckinDayState, bool]:
    """Ensure CheckinDayState belongs to today's local Day; returns (state, rolled_over)."""
    today = day_key(now)
    if state is not None and state.day == today:
        return state, False
    return CheckinDayState.empty(today), True


def _has_activity(state: CheckinDayState) -> bool:
    return bool(
        state.prayers
        or state.routines
        or state.darood > 0
        or state.quran > 0
        or state.qadha > 0
    )


# ---------------------------------------------------------------------------
# Mutations (pure helpers)
# ---------------------------------------------------------------------------


def toggle_prayer(state: CheckinDayState, prayer: PrayerName | str) -> CheckinDayState:
    """Toggle a named prayer in today's CheckinDayState."""
    p = prayer if isinstance(prayer, PrayerName) else PrayerName(prayer)
    if p in state.prayers:
        new_prayers = [item for item in state.prayers if item != p]
    else:
        new_prayers = [*state.prayers, p]
    return CheckinDayState(
        day=state.day,
        prayers=new_prayers,
        darood=state.darood,
        quran=state.quran,
        qadha=state.qadha,
        routines=list(state.routines),
    )


def mark_prayer_offered(state: CheckinDayState, prayer: PrayerName | str) -> CheckinDayState:
    """Mark a named prayer as offered without toggling it off if already offered."""
    p = prayer if isinstance(prayer, PrayerName) else PrayerName(prayer)
    if p in state.prayers:
        return state
    return toggle_prayer(state, p)


def toggle_routine(state: CheckinDayState, routine: str) -> CheckinDayState:
    """Toggle a dhikr routine in today's CheckinDayState."""
    if routine in state.routines:
        new_routines = [item for item in state.routines if item != routine]
    else:
        new_routines = [*state.routines, routine]
    return CheckinDayState(
        day=state.day,
        prayers=list(state.prayers),
        darood=state.darood,
        quran=state.quran,
        qadha=state.qadha,
        routines=new_routines,
    )


def add_darood(state: CheckinDayState, delta: int) -> CheckinDayState:
    """Increment/decrement Darood count, clamped at >= 0."""
    return CheckinDayState(
        day=state.day,
        prayers=list(state.prayers),
        darood=max(0, state.darood + int(delta)),
        quran=state.quran,
        qadha=state.qadha,
        routines=list(state.routines),
    )


def add_quran(state: CheckinDayState, delta: int | float) -> CheckinDayState:
    """Increment/decrement Qur'an count (supports fractional Para/Juz), clamped at >= 0."""
    return CheckinDayState(
        day=state.day,
        prayers=list(state.prayers),
        darood=state.darood,
        quran=_normalize_amount(max(0.0, float(state.quran) + float(delta))),
        qadha=state.qadha,
        routines=list(state.routines),
    )


def add_qadha(state: CheckinDayState, delta: int) -> CheckinDayState:
    """Increment/decrement Qadha count, clamped at >= 0."""
    return CheckinDayState(
        day=state.day,
        prayers=list(state.prayers),
        darood=state.darood,
        quran=state.quran,
        qadha=max(0, state.qadha + int(delta)),
        routines=list(state.routines),
    )


# ---------------------------------------------------------------------------
# Daily & Streak Statistics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WeeklyDaySummary:
    """One day in the Sat..Jumu'ah weekly prayer progress ring row."""

    day_key: str
    label: str
    weekday: int
    is_today: bool
    offered_count: int
    target_count: int
    all_done: bool


@dataclass(frozen=True)
class DailyStats:
    """Aggregated daily and streak stats for Home."""

    day: str
    offered_today: int
    target_prayers: int
    streak_days: int
    intentions_kept: int
    intentions_total: int
    weekly_progress: tuple[WeeklyDaySummary, ...]


def calculate_streak(
    history: dict[str, CheckinDayState],
    today_checkin: CheckinDayState,
    *,
    required_prayers: int = 5,
    today: date | datetime | None = None,
) -> int:
    """Compute consecutive days meeting *required_prayers* offered.

    If today already meets *required_prayers*, today is counted plus all
    consecutive prior days. If today is still in progress (< required_prayers),
    the streak counts consecutive days ending yesterday so the streak is not
    prematurely zeroed mid-day.
    """
    threshold = min(len(PRAYER_NAMES), max(1, int(required_prayers)))
    local_today = _to_local_date(today)
    today_str = day_key(local_today)

    records: dict[str, CheckinDayState] = dict(history)
    if today_checkin.day == today_str:
        records[today_str] = today_checkin

    def _meets(d: date) -> bool:
        entry = records.get(day_key(d))
        return entry is not None and len(set(entry.prayers)) >= threshold

    streak = 0
    if _meets(local_today):
        streak += 1
        cursor = local_today - timedelta(days=1)
    else:
        cursor = local_today - timedelta(days=1)

    while _meets(cursor):
        streak += 1
        cursor -= timedelta(days=1)

    return streak


def build_weekly_progress(
    history: dict[str, CheckinDayState],
    today_checkin: CheckinDayState,
    *,
    target_prayers: int = 5,
    today: date | datetime | None = None,
) -> tuple[WeeklyDaySummary, ...]:
    """Build the 7-day Sat..Jumu'ah summary row matching PrayerStatsCard.tsx."""
    local_today = _to_local_date(today)
    # Find most recent Saturday (weekday == 5)
    days_since_sat = (local_today.weekday() - 5) % 7
    week_start = local_today - timedelta(days=days_since_sat)

    records: dict[str, CheckinDayState] = dict(history)
    records[today_checkin.day] = today_checkin
    target = min(len(PRAYER_NAMES), max(1, int(target_prayers)))

    summaries: list[WeeklyDaySummary] = []
    for offset, (weekday_idx, label) in enumerate(_WEEK_RING_ORDER):
        d = week_start + timedelta(days=offset)
        k = day_key(d)
        rec = records.get(k)
        offered = len(set(rec.prayers)) if rec is not None else 0
        summaries.append(
            WeeklyDaySummary(
                day_key=k,
                label=label,
                weekday=weekday_idx,
                is_today=(d == local_today),
                offered_count=min(len(PRAYER_NAMES), offered),
                target_count=target,
                all_done=offered >= len(PRAYER_NAMES),
            )
        )
    return tuple(summaries)


class CheckinManager:
    """Stateful check-in controller backed by XDG Storage with midnight rollover."""

    def __init__(self, storage: Storage | None = None) -> None:
        self.storage = storage or get_storage()
        self._state: CheckinDayState | None = None

    def load(self, now: datetime | date | None = None) -> CheckinDayState:
        """Load today's CheckinDayState, archiving and rolling over any prior Day."""
        today = day_key(now)
        stored = self.storage.load_checkins()
        if stored is not None and stored.day == today:
            self._state = stored
            return stored

        if stored is not None and stored.day != today and _has_activity(stored):
            self.storage.archive_day(stored)

        fresh = CheckinDayState.empty(today)
        self._state = fresh
        self.storage.save_checkins(fresh)
        return fresh

    @property
    def state(self) -> CheckinDayState:
        if self._state is None:
            return self.load()
        return self._state

    def roll_if_needed(self, now: datetime | date | None = None) -> bool:
        """Roll over to a new local Day if midnight has passed; returns True if rolled."""
        current = self.state
        today = day_key(now)
        if current.day == today:
            return False
        if _has_activity(current):
            self.storage.archive_day(current)
        fresh = CheckinDayState.empty(today)
        self._state = fresh
        self.storage.save_checkins(fresh)
        return True

    def _update(self, next_state: CheckinDayState) -> CheckinDayState:
        self._state = next_state
        self.storage.save_checkins(next_state)
        return next_state

    def toggle_prayer(
        self, prayer: PrayerName | str, *, now: datetime | date | None = None
    ) -> CheckinDayState:
        self.roll_if_needed(now)
        return self._update(toggle_prayer(self.state, prayer))

    def mark_prayer_offered(
        self, prayer: PrayerName | str, *, now: datetime | date | None = None
    ) -> CheckinDayState:
        self.roll_if_needed(now)
        return self._update(mark_prayer_offered(self.state, prayer))

    def toggle_routine(
        self, routine: str, *, now: datetime | date | None = None
    ) -> CheckinDayState:
        self.roll_if_needed(now)
        return self._update(toggle_routine(self.state, routine))

    def add_darood(
        self, delta: int, *, now: datetime | date | None = None
    ) -> CheckinDayState:
        self.roll_if_needed(now)
        return self._update(add_darood(self.state, delta))

    def add_quran(
        self, delta: int | float, *, now: datetime | date | None = None
    ) -> CheckinDayState:
        self.roll_if_needed(now)
        return self._update(add_quran(self.state, delta))

    def add_qadha(
        self, delta: int, *, now: datetime | date | None = None
    ) -> CheckinDayState:
        self.roll_if_needed(now)
        return self._update(add_qadha(self.state, delta))

    def evaluate_intentions(
        self,
        source: OnboardingState | IntentionsSource,
        *,
        now: datetime | date | None = None,
    ) -> list[IntentionTarget]:
        self.roll_if_needed(now)
        return build_intentions(source, self.state)

    def get_stats(
        self,
        source: OnboardingState | IntentionsSource | None = None,
        *,
        streak_threshold: int = 5,
        now: datetime | date | None = None,
    ) -> DailyStats:
        self.roll_if_needed(now)
        history = self.storage.load_history()
        src = source or OnboardingState()
        intentions = build_intentions(src, self.state)
        target_prayers = (
            src.target_prayers if isinstance(src, (OnboardingState, IntentionsSource)) else 5
        )
        streak = calculate_streak(
            history,
            self.state,
            required_prayers=streak_threshold,
            today=now,
        )
        weekly = build_weekly_progress(
            history,
            self.state,
            target_prayers=target_prayers,
            today=now,
        )
        return DailyStats(
            day=self.state.day,
            offered_today=len(set(self.state.prayers)),
            target_prayers=target_prayers,
            streak_days=streak,
            intentions_kept=sum(1 for i in intentions if i.kept),
            intentions_total=len(intentions),
            weekly_progress=weekly,
        )
