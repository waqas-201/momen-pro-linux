"""Shared domain models, enums, and serialization helpers for Momen Pro.

Domain vocabulary follows GLOSSARY.md:
- Flow / Step / Chrome / Shell / Stage / Splash / Arrival / Home
- Intention / Target / Check-in / Day
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum
from typing import Any


class PrayerName(str, Enum):
    """The five canonical daily prayers."""

    FAJR = "fajr"
    ZUHR = "zuhr"
    ASR = "asr"
    MAGHRIB = "maghrib"
    ISHA = "isha"

    @property
    def label(self) -> str:
        """Human-readable English prayer name."""
        return PRAYER_LABELS[self]

    @property
    def arabic(self) -> str:
        """Arabic prayer name."""
        return PRAYER_ARABIC[self]


PRAYER_NAMES: tuple[PrayerName, ...] = (
    PrayerName.FAJR,
    PrayerName.ZUHR,
    PrayerName.ASR,
    PrayerName.MAGHRIB,
    PrayerName.ISHA,
)

PRAYER_LABELS: dict[PrayerName, str] = {
    PrayerName.FAJR: "Fajr",
    PrayerName.ZUHR: "Zuhr",
    PrayerName.ASR: "Asr",
    PrayerName.MAGHRIB: "Maghrib",
    PrayerName.ISHA: "Isha",
}

PRAYER_ARABIC: dict[PrayerName, str] = {
    PrayerName.FAJR: "الفجر",
    PrayerName.ZUHR: "الظهر",
    PrayerName.ASR: "العصر",
    PrayerName.MAGHRIB: "المغرب",
    PrayerName.ISHA: "العشاء",
}


class Fiqh(str, Enum):
    """Jurisprudential school used for Asr calculation (Hanafi vs Shafi/standard)."""

    HANAFI = "hanafi"
    SHAFII = "shafii"
    MALIKI = "maliki"
    HANBALI = "hanbali"


class CalculationMethodName(str, Enum):
    """Supported astronomical prayer-time calculation conventions."""

    MWL = "muslim_world_league"
    ISNA = "north_america"
    EGYPT = "egyptian"
    MAKKAH = "umm_al_qura"
    KARACHI = "karachi"
    TEHRAN = "tehran"
    DUBAI = "dubai"
    KUWAIT = "kuwait"
    QATAR = "qatar"
    SINGAPORE = "singapore"
    TURKEY = "turkey"
    MOONSIGHTING = "moonsighting_committee"


class IntentionKey(str, Enum):
    """The five daily Intention categories defined in GLOSSARY.md."""

    PRAYER = "prayer"
    DAROOD = "darood"
    DHIKR = "dhikr"
    QURAN = "quran"
    QADHA = "qadha"


class PrayerStatus(str, Enum):
    """Real-time status of a single prayer within today's Day."""

    COMPLETED = "completed"
    ACTIVE = "active"
    UPCOMING = "upcoming"
    PAST = "past"
    FUTURE = "future"


class GuardianActionType(str, Enum):
    """Actions that may require Guardian approval."""

    EMERGENCY_BYPASS = "emergency_bypass"
    UNINSTALL_APP = "uninstall_app"
    INSTALL_APP = "install_app"


WINDOW_PRESETS: tuple[int, ...] = (15, 30, 40, 60)


def _parse_number(value: Any, default: int | float = 0) -> int | float:
    """Parse an int or float, preserving int when the value is whole."""
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    num = float(value)
    return int(num) if num.is_integer() else num


@dataclass
class Coordinates:
    """Geographic coordinates for offline prayer-time calculation."""

    latitude: float
    longitude: float

    def to_dict(self) -> dict[str, float]:
        return {"latitude": float(self.latitude), "longitude": float(self.longitude)}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Coordinates:
        return cls(
            latitude=float(data["latitude"]),
            longitude=float(data["longitude"]),
        )


@dataclass
class OnboardingState:
    """User preferences and Intention Targets captured across the Flow."""

    user_name: str = ""
    daily_prayers_count: str = "5"
    darood_frequency: str = "Every day"
    adhkar_routines: list[str] = field(
        default_factory=lambda: ["Morning azkar", "Evening azkar"]
    )
    recites_every_day: str = "Yes"
    recitation_amount: int | float = 10
    recitation_unit: str = "Ayahs"
    missed_prayers: int = 0
    missed_not_sure: bool = False
    target_prayers: int = 5
    target_darood: int = 10
    target_dhikr: int = 100
    target_recitation: int | float = 10
    target_qadha: int = 0
    fiqh: Fiqh = Fiqh.HANAFI
    calculation_method: CalculationMethodName = CalculationMethodName.MWL
    location_name: str = ""
    coordinates: Coordinates | None = None
    flow_completed: bool = False

    def toggle_adhkar_routine(self, routine: str) -> None:
        """Toggle a dhikr routine, preserving 'No current routine' exclusivity."""
        if routine == "No current routine":
            self.adhkar_routines = ["No current routine"]
            return
        filtered = [r for r in self.adhkar_routines if r != "No current routine"]
        if routine in filtered:
            filtered.remove(routine)
            self.adhkar_routines = filtered if filtered else ["No current routine"]
        else:
            filtered.append(routine)
            self.adhkar_routines = filtered

    def active_routines(self) -> list[str]:
        """Return chosen dhikr routines excluding placeholder 'No current routine'."""
        return [r for r in self.adhkar_routines if r != "No current routine"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_name": self.user_name,
            "daily_prayers_count": self.daily_prayers_count,
            "darood_frequency": self.darood_frequency,
            "adhkar_routines": list(self.adhkar_routines),
            "recites_every_day": self.recites_every_day,
            "recitation_amount": self.recitation_amount,
            "recitation_unit": self.recitation_unit,
            "missed_prayers": self.missed_prayers,
            "missed_not_sure": self.missed_not_sure,
            "target_prayers": self.target_prayers,
            "target_darood": self.target_darood,
            "target_dhikr": self.target_dhikr,
            "target_recitation": self.target_recitation,
            "target_qadha": self.target_qadha,
            "fiqh": self.fiqh.value if isinstance(self.fiqh, Fiqh) else str(self.fiqh),
            "calculation_method": (
                self.calculation_method.value
                if isinstance(self.calculation_method, CalculationMethodName)
                else str(self.calculation_method)
            ),
            "location_name": self.location_name,
            "coordinates": self.coordinates.to_dict() if self.coordinates else None,
            "flow_completed": self.flow_completed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OnboardingState:
        coords_raw = data.get("coordinates")
        coords = Coordinates.from_dict(coords_raw) if isinstance(coords_raw, dict) else None
        fiqh_raw = data.get("fiqh", Fiqh.HANAFI.value)
        try:
            fiqh = Fiqh(fiqh_raw)
        except ValueError:
            fiqh = Fiqh.HANAFI
        method_raw = data.get("calculation_method", CalculationMethodName.MWL.value)
        try:
            method = CalculationMethodName(method_raw)
        except ValueError:
            method = CalculationMethodName.MWL

        return cls(
            user_name=str(data.get("user_name", "")),
            daily_prayers_count=str(data.get("daily_prayers_count", "5")),
            darood_frequency=str(data.get("darood_frequency", "Every day")),
            adhkar_routines=list(
                data.get("adhkar_routines", ["Morning azkar", "Evening azkar"])
            ),
            recites_every_day=str(data.get("recites_every_day", "Yes")),
            recitation_amount=_parse_number(data.get("recitation_amount"), 10),
            recitation_unit=str(data.get("recitation_unit", "Ayahs")),
            missed_prayers=int(data.get("missed_prayers", 0)),
            missed_not_sure=bool(data.get("missed_not_sure", False)),
            target_prayers=int(data.get("target_prayers", 5)),
            target_darood=int(data.get("target_darood", 10)),
            target_dhikr=int(data.get("target_dhikr", 100)),
            target_recitation=_parse_number(data.get("target_recitation"), 10),
            target_qadha=int(data.get("target_qadha", 0)),
            fiqh=fiqh,
            calculation_method=method,
            location_name=str(data.get("location_name", "")),
            coordinates=coords,
            flow_completed=bool(data.get("flow_completed", False)),
        )


@dataclass
class IntentionTarget:
    """Evaluated daily Intention and its Target against today's CheckinDayState."""

    key: IntentionKey
    title: str
    target_label: str
    target: int | float
    done: int | float = 0
    kept: bool = False
    unit: str = ""
    routines: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key.value,
            "title": self.title,
            "target_label": self.target_label,
            "target": self.target,
            "done": self.done,
            "kept": self.kept,
            "unit": self.unit,
            "routines": list(self.routines),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IntentionTarget:
        return cls(
            key=IntentionKey(data["key"]),
            title=str(data["title"]),
            target_label=str(data["target_label"]),
            target=_parse_number(data["target"]),
            done=_parse_number(data.get("done"), 0),
            kept=bool(data.get("kept", False)),
            unit=str(data.get("unit", "")),
            routines=list(data.get("routines", [])),
        )


@dataclass
class CheckinDayState:
    """Everything checked in during one local calendar Day (YYYY-MM-DD)."""

    day: str = field(default_factory=lambda: date.today().isoformat())
    prayers: list[PrayerName] = field(default_factory=list)
    darood: int = 0
    quran: int | float = 0
    qadha: int = 0
    routines: list[str] = field(default_factory=list)

    @classmethod
    def empty(cls, day: str | None = None) -> CheckinDayState:
        """Create an empty CheckinDayState for the given or current local day."""
        return cls(day=day or date.today().isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "prayers": [
                p.value if isinstance(p, PrayerName) else str(p) for p in self.prayers
            ],
            "darood": self.darood,
            "quran": self.quran,
            "qadha": self.qadha,
            "routines": list(self.routines),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CheckinDayState:
        prayers: list[PrayerName] = []
        for raw in data.get("prayers", []):
            try:
                prayers.append(PrayerName(raw))
            except ValueError:
                continue
        return cls(
            day=str(data.get("day") or date.today().isoformat()),
            prayers=prayers,
            darood=int(data.get("darood", 0)),
            quran=_parse_number(data.get("quran"), 0),
            qadha=int(data.get("qadha", 0)),
            routines=list(data.get("routines", [])),
        )


@dataclass
class PrayerSchedule:
    """Computed start/end window for a single prayer on a given day."""

    name: PrayerName
    label: str
    arabic: str
    time: str
    start_minutes: int
    end_minutes: int


@dataclass
class PrayerItemState:
    """Derived UI/domain state for one prayer row on Home."""

    schedule: PrayerSchedule
    status: PrayerStatus
    is_offered: bool
    status_text: str
    time_remaining: str | None = None


@dataclass
class BlockedApp:
    """A Linux desktop application selected for prayer-time blocking."""

    app_id: str
    label: str
    exec_name: str = ""
    icon_name: str = ""
    is_social_hint: bool = False

    @property
    def package_name(self) -> str:
        """Compatibility alias matching TypeScript BlockedApp.packageName."""
        return self.app_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "app_id": self.app_id,
            "label": self.label,
            "exec_name": self.exec_name,
            "icon_name": self.icon_name,
            "is_social_hint": self.is_social_hint,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlockedApp:
        app_id = str(
            data.get("app_id")
            or data.get("package_name")
            or data.get("packageName")
            or ""
        )
        return cls(
            app_id=app_id,
            label=str(data.get("label", app_id)),
            exec_name=str(data.get("exec_name", "")),
            icon_name=str(data.get("icon_name", "")),
            is_social_hint=bool(data.get("is_social_hint", False)),
        )


@dataclass
class BlockedWebsite:
    """A website domain blocked via /etc/hosts during active prayer windows."""

    domain: str
    label: str = ""
    enabled: bool = True
    include_subdomains: bool = True

    def __post_init__(self) -> None:
        normalized = self.domain.strip().lower()
        if normalized.startswith("http://"):
            normalized = normalized[7:]
        elif normalized.startswith("https://"):
            normalized = normalized[8:]
        normalized = normalized.split("/", 1)[0].strip()
        self.domain = normalized
        if not self.label:
            self.label = self.domain

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "label": self.label,
            "enabled": self.enabled,
            "include_subdomains": self.include_subdomains,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlockedWebsite:
        return cls(
            domain=str(data.get("domain", "")),
            label=str(data.get("label", "")),
            enabled=bool(data.get("enabled", True)),
            include_subdomains=bool(data.get("include_subdomains", True)),
        )


@dataclass
class PrayerWindowConfig:
    """Configuration for how prayer-time blocking windows are evaluated."""

    window_minutes: int = 30
    enabled_prayers: list[PrayerName] = field(default_factory=lambda: list(PRAYER_NAMES))
    block_on_missed_prayer: bool = False
    grace_minutes: int = 0
    per_prayer_minutes: dict[PrayerName, int] = field(default_factory=dict)

    def duration_for(self, prayer: PrayerName) -> int:
        """Return configured blocking window duration in minutes for a prayer."""
        return int(self.per_prayer_minutes.get(prayer, self.window_minutes))

    def is_prayer_enabled(self, prayer: PrayerName) -> bool:
        return prayer in self.enabled_prayers

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_minutes": self.window_minutes,
            "enabled_prayers": [p.value for p in self.enabled_prayers],
            "block_on_missed_prayer": self.block_on_missed_prayer,
            "grace_minutes": self.grace_minutes,
            "per_prayer_minutes": {
                (k.value if isinstance(k, PrayerName) else str(k)): int(v)
                for k, v in self.per_prayer_minutes.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PrayerWindowConfig:
        enabled: list[PrayerName] = []
        for raw in data.get("enabled_prayers", [p.value for p in PRAYER_NAMES]):
            try:
                enabled.append(PrayerName(raw))
            except ValueError:
                continue
        per_prayer: dict[PrayerName, int] = {}
        for k, v in (data.get("per_prayer_minutes") or {}).items():
            try:
                per_prayer[PrayerName(k)] = int(v)
            except ValueError:
                continue
        return cls(
            window_minutes=int(data.get("window_minutes", 30)),
            enabled_prayers=enabled or list(PRAYER_NAMES),
            block_on_missed_prayer=bool(data.get("block_on_missed_prayer", False)),
            grace_minutes=int(data.get("grace_minutes", 0)),
            per_prayer_minutes=per_prayer,
        )


@dataclass
class GuardianPermissions:
    """Permissions granted to the external accountability Guardian."""

    allow_uninstall_approval: bool = True
    allow_emergency_bypass: bool = True
    allow_app_install_approval: bool = True
    can_view_missed_prayers: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GuardianPermissions:
        return cls(
            allow_uninstall_approval=bool(data.get("allow_uninstall_approval", True)),
            allow_emergency_bypass=bool(data.get("allow_emergency_bypass", True)),
            allow_app_install_approval=bool(data.get("allow_app_install_approval", True)),
            can_view_missed_prayers=bool(data.get("can_view_missed_prayers", True)),
        )


DEFAULT_GUARDIAN_SERVER_URL = "https://momen-pro-guardian.vercel.app"


@dataclass
class GuardianState:
    """Guardian accountability link, PIN hash, and temporary bypass state."""

    server_url: str = DEFAULT_GUARDIAN_SERVER_URL
    profile_id: str | None = None
    friend_name: str = ""
    secret_key_hash: str | None = None
    permissions: GuardianPermissions = field(default_factory=GuardianPermissions)
    last_share_path: str | None = None
    temporary_bypass_until_ms: int = 0
    install_approved_until_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "server_url": self.server_url,
            "profile_id": self.profile_id,
            "friend_name": self.friend_name,
            "secret_key_hash": self.secret_key_hash,
            "permissions": self.permissions.to_dict(),
            "last_share_path": self.last_share_path,
            "temporary_bypass_until_ms": self.temporary_bypass_until_ms,
            "install_approved_until_ms": self.install_approved_until_ms,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GuardianState:
        perms_raw = data.get("permissions")
        perms = (
            GuardianPermissions.from_dict(perms_raw)
            if isinstance(perms_raw, dict)
            else GuardianPermissions()
        )
        raw_url = str(data.get("server_url") or DEFAULT_GUARDIAN_SERVER_URL).strip()
        return cls(
            server_url=raw_url or DEFAULT_GUARDIAN_SERVER_URL,
            profile_id=data.get("profile_id"),
            friend_name=str(data.get("friend_name", "")),
            secret_key_hash=data.get("secret_key_hash"),
            permissions=perms,
            last_share_path=data.get("last_share_path"),
            temporary_bypass_until_ms=int(data.get("temporary_bypass_until_ms", 0)),
            install_approved_until_ms=int(data.get("install_approved_until_ms", 0)),
        )


@dataclass
class NightCurfewConfig:
    """Overnight browser/app curfew (default 11:00 PM until Fajr)."""

    enabled: bool = False
    start_hour: int = 23
    start_minute: int = 0
    block_browsers: bool = True
    block_websites: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "start_hour": self.start_hour,
            "start_minute": self.start_minute,
            "block_browsers": self.block_browsers,
            "block_websites": self.block_websites,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NightCurfewConfig:
        hour = max(0, min(23, int(data.get("start_hour", 23))))
        minute = max(0, min(59, int(data.get("start_minute", 0))))
        return cls(
            enabled=bool(data.get("enabled", False)),
            start_hour=hour,
            start_minute=minute,
            block_browsers=bool(data.get("block_browsers", True)),
            block_websites=bool(data.get("block_websites", True)),
        )


@dataclass
class AdultShieldConfig:
    """Irreversible 24/7 adult content, DoH-disable, and anti-VPN shield state."""

    locked: bool = False
    locked_at_ms: int | None = None
    block_vpn_apps: bool = True
    disable_browser_doh: bool = True
    enforce_family_dns: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "locked": self.locked,
            "locked_at_ms": self.locked_at_ms,
            "block_vpn_apps": self.block_vpn_apps,
            "disable_browser_doh": self.disable_browser_doh,
            "enforce_family_dns": self.enforce_family_dns,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AdultShieldConfig:
        raw_ts = data.get("locked_at_ms")
        locked = bool(data.get("locked", False))
        return cls(
            locked=locked,
            locked_at_ms=int(raw_ts) if raw_ts is not None else None,
            block_vpn_apps=bool(data.get("block_vpn_apps", True)),
            disable_browser_doh=bool(data.get("disable_browser_doh", True)),
            enforce_family_dns=bool(data.get("enforce_family_dns", True)),
        )


@dataclass
class BlockerConfig:
    """Full configuration for the Linux Prayer Blocker subsystem."""

    enabled: bool = False
    blocked_apps: list[BlockedApp] = field(default_factory=list)
    blocked_websites: list[BlockedWebsite] = field(default_factory=list)
    window_minutes: int = 30
    block_on_missed_prayer: bool = False
    prayer_windows: PrayerWindowConfig = field(default_factory=PrayerWindowConfig)
    night_curfew: NightCurfewConfig = field(default_factory=NightCurfewConfig)
    adult_shield: AdultShieldConfig = field(default_factory=AdultShieldConfig)
    anti_uninstall_enabled: bool = False
    require_install_approval: bool = False
    show_fullscreen_overlay: bool = True
    process_blocking_enabled: bool = True
    hosts_blocking_enabled: bool = True
    guardian: GuardianState = field(default_factory=GuardianState)

    def __post_init__(self) -> None:
        # Keep top-level window_minutes / block_on_missed_prayer aligned with prayer_windows
        if self.prayer_windows.window_minutes != self.window_minutes:
            self.prayer_windows.window_minutes = self.window_minutes
        if self.prayer_windows.block_on_missed_prayer != self.block_on_missed_prayer:
            self.prayer_windows.block_on_missed_prayer = self.block_on_missed_prayer

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "blocked_apps": [app.to_dict() for app in self.blocked_apps],
            "blocked_websites": [site.to_dict() for site in self.blocked_websites],
            "window_minutes": self.window_minutes,
            "block_on_missed_prayer": self.block_on_missed_prayer,
            "prayer_windows": self.prayer_windows.to_dict(),
            "night_curfew": self.night_curfew.to_dict(),
            "adult_shield": self.adult_shield.to_dict(),
            "anti_uninstall_enabled": self.anti_uninstall_enabled,
            "require_install_approval": self.require_install_approval,
            "show_fullscreen_overlay": self.show_fullscreen_overlay,
            "process_blocking_enabled": self.process_blocking_enabled,
            "hosts_blocking_enabled": self.hosts_blocking_enabled,
            "guardian": self.guardian.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BlockerConfig:
        apps = [
            BlockedApp.from_dict(item)
            for item in data.get("blocked_apps", [])
            if isinstance(item, dict)
        ]
        websites = [
            BlockedWebsite.from_dict(item)
            for item in data.get("blocked_websites", [])
            if isinstance(item, dict)
        ]
        pw_raw = data.get("prayer_windows")
        if isinstance(pw_raw, dict):
            prayer_windows = PrayerWindowConfig.from_dict(pw_raw)
        else:
            prayer_windows = PrayerWindowConfig(
                window_minutes=int(data.get("window_minutes", 30)),
                block_on_missed_prayer=bool(data.get("block_on_missed_prayer", False)),
            )
        curfew_raw = data.get("night_curfew")
        night_curfew = (
            NightCurfewConfig.from_dict(curfew_raw)
            if isinstance(curfew_raw, dict)
            else NightCurfewConfig()
        )
        shield_raw = data.get("adult_shield")
        adult_shield = (
            AdultShieldConfig.from_dict(shield_raw)
            if isinstance(shield_raw, dict)
            else AdultShieldConfig()
        )
        guardian_raw = data.get("guardian")
        guardian = (
            GuardianState.from_dict(guardian_raw)
            if isinstance(guardian_raw, dict)
            else GuardianState()
        )
        window_minutes = int(data.get("window_minutes", prayer_windows.window_minutes))
        block_on_missed = bool(
            data.get("block_on_missed_prayer", prayer_windows.block_on_missed_prayer)
        )
        return cls(
            enabled=bool(data.get("enabled", False)),
            blocked_apps=apps,
            blocked_websites=websites,
            window_minutes=window_minutes,
            block_on_missed_prayer=block_on_missed,
            prayer_windows=prayer_windows,
            night_curfew=night_curfew,
            adult_shield=adult_shield,
            anti_uninstall_enabled=bool(data.get("anti_uninstall_enabled", False)),
            require_install_approval=bool(data.get("require_install_approval", False)),
            show_fullscreen_overlay=bool(data.get("show_fullscreen_overlay", True)),
            process_blocking_enabled=bool(data.get("process_blocking_enabled", True)),
            hosts_blocking_enabled=bool(data.get("hosts_blocking_enabled", True)),
            guardian=guardian,
        )


@dataclass
class ActivePrayerWindow:
    """Currently active prayer blocking window."""

    prayer_name: PrayerName
    prayer_label: str
    remaining_minutes: int
    start_ms: int
    end_ms: int


@dataclass
class DailyPrayerWindow:
    """Single prayer's blocking window status for the current Day."""

    prayer_name: PrayerName
    prayer_label: str
    start_ms: int
    end_ms: int
    offered: bool


@dataclass
class ScheduleEvaluation:
    """Result of evaluating prayer blocking state at a point in time."""

    day_key: str
    active_window: ActivePrayerWindow | None
    missed_prayers: list[PrayerName]
    missed_prayer_labels: list[str]
    is_locked_for_day: bool
    daily_windows: list[DailyPrayerWindow]
    curfew_active: bool = False
    curfew_remaining_minutes: int = 0
    curfew_end_label: str = "Fajr"


@dataclass
class PendingGuardianRequest:
    """Approval request submitted to the Guardian web server."""

    id: str
    type: GuardianActionType
    status: str = "pending"
    created_at_ms: int = 0
    app_name: str | None = None
    reason: str | None = None
    duration_minutes: int | None = None


DEFAULT_LINUX_SOCIAL_APPS: tuple[BlockedApp, ...] = (
    BlockedApp(app_id="discord.desktop", label="Discord", exec_name="Discord", is_social_hint=True),
    BlockedApp(app_id="telegram-desktop.desktop", label="Telegram", exec_name="telegram-desktop", is_social_hint=True),
    BlockedApp(app_id="slack.desktop", label="Slack", exec_name="slack", is_social_hint=True),
    BlockedApp(app_id="steam.desktop", label="Steam", exec_name="steam", is_social_hint=True),
    BlockedApp(app_id="spotify.desktop", label="Spotify", exec_name="spotify", is_social_hint=False),
)

DEFAULT_BLOCKED_WEBSITES: tuple[BlockedWebsite, ...] = (
    BlockedWebsite(domain="instagram.com", label="Instagram"),
    BlockedWebsite(domain="tiktok.com", label="TikTok"),
    BlockedWebsite(domain="youtube.com", label="YouTube"),
    BlockedWebsite(domain="x.com", label="X (Twitter)"),
    BlockedWebsite(domain="facebook.com", label="Facebook"),
    BlockedWebsite(domain="reddit.com", label="Reddit"),
)
