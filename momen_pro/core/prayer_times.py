"""Pure Python astronomical prayer time engine matching adhan JS (v4.4.6).

Computes Fajr, Sunrise, Dhuhr, Asr, Sunset, Maghrib, and Isha for any
geographic coordinates, date, calculation convention, and Fiqh (Shafi vs Hanafi),
plus Qibla bearing and real-time PrayerSchedule / PrayerItemState evaluation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from enum import Enum

from momen_pro.models import (
    PRAYER_ARABIC,
    PRAYER_LABELS,
    CalculationMethodName,
    Coordinates,
    Fiqh,
    PrayerItemState,
    PrayerName,
    PrayerSchedule,
    PrayerStatus,
)

HIGH_LATITUDE_THRESHOLD = 55.0
_KAABA_LAT = 21.4225241
_KAABA_LON = 39.8261818


class Madhab(str, Enum):
    """Asr shadow-length convention."""

    SHAFI = "shafi"
    HANAFI = "hanafi"

    @property
    def shadow_length(self) -> int:
        return 2 if self is Madhab.HANAFI else 1

    @classmethod
    def from_fiqh(cls, fiqh: Fiqh | str | None) -> Madhab:
        if fiqh == Fiqh.HANAFI or fiqh == "hanafi":
            return cls.HANAFI
        return cls.SHAFI


class HighLatitudeRule(str, Enum):
    """Fallback bounds for Fajr and Isha at high latitudes."""

    MIDDLE_OF_THE_NIGHT = "middleofthenight"
    SEVENTH_OF_THE_NIGHT = "seventhofthenight"
    TWILIGHT_ANGLE = "twilightangle"

    @classmethod
    def recommended(cls, coordinates: Coordinates) -> HighLatitudeRule:
        if coordinates.latitude > 48.0:
            return cls.SEVENTH_OF_THE_NIGHT
        return cls.MIDDLE_OF_THE_NIGHT


class PolarCircleResolution(str, Enum):
    """Resolution strategy when sunrise/sunset do not occur inside polar circles."""

    AQRAB_BALAD = "AqrabBalad"
    AQRAB_YAUM = "AqrabYaum"
    UNRESOLVED = "Unresolved"


class Rounding(str, Enum):
    """Second-level rounding mode for computed prayer times."""

    NEAREST = "nearest"
    UP = "up"
    NONE = "none"


class Shafaq(str, Enum):
    """Twilight criterion used by the Moonsighting Committee method."""

    GENERAL = "general"
    AHMER = "ahmer"
    ABYAD = "abyad"


@dataclass
class PrayerAdjustments:
    """Per-prayer offset in minutes."""

    fajr: int = 0
    sunrise: int = 0
    dhuhr: int = 0
    asr: int = 0
    maghrib: int = 0
    isha: int = 0


@dataclass
class CalculationParameters:
    """Parameters governing astronomical prayer-time calculation."""

    method: CalculationMethodName | str = CalculationMethodName.MWL
    fajr_angle: float = 18.0
    isha_angle: float = 17.0
    isha_interval: int = 0
    maghrib_angle: float = 0.0
    madhab: Madhab = Madhab.SHAFI
    high_latitude_rule: HighLatitudeRule = HighLatitudeRule.MIDDLE_OF_THE_NIGHT
    adjustments: PrayerAdjustments = field(default_factory=PrayerAdjustments)
    method_adjustments: PrayerAdjustments = field(default_factory=PrayerAdjustments)
    polar_circle_resolution: PolarCircleResolution = PolarCircleResolution.UNRESOLVED
    rounding: Rounding = Rounding.NEAREST
    shafaq: Shafaq = Shafaq.GENERAL

    def night_portions(self) -> tuple[float, float]:
        """Return (fajr_portion, isha_portion) for high-latitude fallback."""
        if self.high_latitude_rule is HighLatitudeRule.MIDDLE_OF_THE_NIGHT:
            return (0.5, 0.5)
        if self.high_latitude_rule is HighLatitudeRule.SEVENTH_OF_THE_NIGHT:
            return (1.0 / 7.0, 1.0 / 7.0)
        if self.high_latitude_rule is HighLatitudeRule.TWILIGHT_ANGLE:
            return (self.fajr_angle / 60.0, self.isha_angle / 60.0)
        raise ValueError(f"Invalid high latitude rule: {self.high_latitude_rule}")

    @classmethod
    def for_method(
        cls,
        method: CalculationMethodName | str = CalculationMethodName.MWL,
        fiqh: Fiqh | str | None = None,
    ) -> CalculationParameters:
        """Build preset CalculationParameters for a CalculationMethodName."""
        if isinstance(method, str) and not isinstance(method, CalculationMethodName):
            try:
                method = CalculationMethodName(method)
            except ValueError:
                method = CalculationMethodName.MWL

        madhab = Madhab.from_fiqh(fiqh)

        if method is CalculationMethodName.MWL:
            return cls(
                method=method,
                fajr_angle=18.0,
                isha_angle=17.0,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(dhuhr=1),
            )
        if method is CalculationMethodName.EGYPT:
            return cls(
                method=method,
                fajr_angle=19.5,
                isha_angle=17.5,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(dhuhr=1),
            )
        if method is CalculationMethodName.KARACHI:
            return cls(
                method=method,
                fajr_angle=18.0,
                isha_angle=18.0,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(dhuhr=1),
            )
        if method is CalculationMethodName.MAKKAH:
            return cls(
                method=method,
                fajr_angle=18.5,
                isha_angle=0.0,
                isha_interval=90,
                madhab=madhab,
            )
        if method is CalculationMethodName.DUBAI:
            return cls(
                method=method,
                fajr_angle=18.2,
                isha_angle=18.2,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(sunrise=-3, dhuhr=3, asr=3, maghrib=3),
            )
        if method is CalculationMethodName.MOONSIGHTING:
            return cls(
                method=method,
                fajr_angle=18.0,
                isha_angle=18.0,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(dhuhr=5, maghrib=3),
            )
        if method is CalculationMethodName.ISNA:
            return cls(
                method=method,
                fajr_angle=15.0,
                isha_angle=15.0,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(dhuhr=1),
            )
        if method is CalculationMethodName.KUWAIT:
            return cls(
                method=method,
                fajr_angle=18.0,
                isha_angle=17.5,
                madhab=madhab,
            )
        if method is CalculationMethodName.QATAR:
            return cls(
                method=method,
                fajr_angle=18.0,
                isha_angle=0.0,
                isha_interval=90,
                madhab=madhab,
            )
        if method is CalculationMethodName.SINGAPORE:
            return cls(
                method=method,
                fajr_angle=20.0,
                isha_angle=18.0,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(dhuhr=1),
                rounding=Rounding.UP,
            )
        if method is CalculationMethodName.TEHRAN:
            return cls(
                method=method,
                fajr_angle=17.7,
                isha_angle=14.0,
                isha_interval=0,
                maghrib_angle=4.5,
                madhab=madhab,
            )
        if method is CalculationMethodName.TURKEY:
            return cls(
                method=method,
                fajr_angle=18.0,
                isha_angle=17.0,
                madhab=madhab,
                method_adjustments=PrayerAdjustments(sunrise=-7, dhuhr=5, asr=4, maghrib=7),
            )
        return cls(method=method, fajr_angle=18.0, isha_angle=17.0, madhab=madhab)


# ---------------------------------------------------------------------------
# Math & Date helpers (matching adhan JS MathUtils & DateUtils)
# ---------------------------------------------------------------------------


def _deg_to_rad(degrees: float) -> float:
    return degrees * math.pi / 180.0


def _rad_to_deg(radians: float) -> float:
    return radians * 180.0 / math.pi


def _normalize_to_scale(num: float, max_val: float) -> float:
    return num - max_val * math.floor(num / max_val)


def _unwind_angle(angle: float) -> float:
    return _normalize_to_scale(angle, 360.0)


def _quadrant_shift_angle(angle: float) -> float:
    if -180.0 <= angle <= 180.0:
        return angle
    # Match JS Math.round (half towards +infinity)
    return angle - 360.0 * math.floor(angle / 360.0 + 0.5)


def _is_leap_year(year: int) -> bool:
    if year % 4 != 0:
        return False
    if year % 100 == 0 and year % 400 != 0:
        return False
    return True


def _day_of_year(d: date) -> int:
    feb = 29 if _is_leap_year(d.year) else 28
    months = (31, feb, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return sum(months[: d.month - 1]) + d.day


def _rounded_minute(dt: datetime | None, rounding: Rounding = Rounding.NEAREST) -> datetime | None:
    if dt is None:
        return None
    seconds = dt.second
    if rounding is Rounding.UP:
        offset = 60 - seconds
    elif rounding is Rounding.NONE:
        offset = 0
    else:
        offset = 60 - seconds if seconds >= 30 else -seconds
    return dt + timedelta(seconds=offset)


def _hours_to_utc(target_date: date, hours_float: float) -> datetime | None:
    if math.isnan(hours_float) or math.isinf(hours_float):
        return None
    hours = math.floor(hours_float)
    minutes = math.floor((hours_float - hours) * 60.0)
    seconds = math.floor((hours_float - (hours + minutes / 60.0)) * 3600.0)
    base = datetime(target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc)
    return base + timedelta(hours=hours, minutes=minutes, seconds=seconds)


# ---------------------------------------------------------------------------
# Astronomical algorithms (Jean Meeus / adhan JS)
# ---------------------------------------------------------------------------


def _julian_day(year: int, month: int, day: int, hours: float = 0.0) -> float:
    y = math.trunc(year if month > 2 else year - 1)
    m = math.trunc(month if month > 2 else month + 12)
    d = day + hours / 24.0
    a = math.trunc(y / 100)
    b = math.trunc(2 - a + math.trunc(a / 4))
    i0 = math.trunc(365.25 * (y + 4716))
    i1 = math.trunc(30.6001 * (m + 1))
    return i0 + i1 + d + b - 1524.5


def _julian_century(julian_day: float) -> float:
    return (julian_day - 2451545.0) / 36525.0


def _mean_solar_longitude(t: float) -> float:
    return _unwind_angle(280.4664567 + 36000.76983 * t + 0.0003032 * (t**2))


def _mean_lunar_longitude(t: float) -> float:
    return _unwind_angle(218.3165 + 481267.8813 * t)


def _ascending_lunar_node_longitude(t: float) -> float:
    omega = 125.04452 - 1934.136261 * t + 0.0020708 * (t**2) + (t**3) / 450000.0
    return _unwind_angle(omega)


def _mean_solar_anomaly(t: float) -> float:
    return _unwind_angle(357.52911 + 35999.05029 * t - 0.0001537 * (t**2))


def _solar_equation_of_center(t: float, mean_anomaly: float) -> float:
    mrad = _deg_to_rad(mean_anomaly)
    term1 = (1.914602 - 0.004817 * t - 0.000014 * (t**2)) * math.sin(mrad)
    term2 = (0.019993 - 0.000101 * t) * math.sin(2.0 * mrad)
    term3 = 0.000289 * math.sin(3.0 * mrad)
    return term1 + term2 + term3


def _apparent_solar_longitude(t: float, mean_longitude: float) -> float:
    longitude = mean_longitude + _solar_equation_of_center(t, _mean_solar_anomaly(t))
    omega = 125.04 - 1934.136 * t
    lam = longitude - 0.00569 - 0.00478 * math.sin(_deg_to_rad(omega))
    return _unwind_angle(lam)


def _mean_obliquity_of_ecliptic(t: float) -> float:
    return 23.439291 - 0.013004167 * t - 0.0000001639 * (t**2) + 0.0000005036 * (t**3)


def _apparent_obliquity_of_ecliptic(t: float, mean_obliquity: float) -> float:
    o = 125.04 - 1934.136 * t
    return mean_obliquity + 0.00256 * math.cos(_deg_to_rad(o))


def _mean_sidereal_time(t: float) -> float:
    jd = t * 36525.0 + 2451545.0
    theta = 280.46061837 + 360.98564736629 * (jd - 2451545.0) + 0.000387933 * (t**2) - (t**3) / 38710000.0
    return _unwind_angle(theta)


def _nutation_in_longitude(t: float, l0: float, lp: float, omega: float) -> float:
    term1 = -17.2 / 3600.0 * math.sin(_deg_to_rad(omega))
    term2 = 1.32 / 3600.0 * math.sin(2.0 * _deg_to_rad(l0))
    term3 = 0.23 / 3600.0 * math.sin(2.0 * _deg_to_rad(lp))
    term4 = 0.21 / 3600.0 * math.sin(2.0 * _deg_to_rad(omega))
    return term1 - term2 - term3 + term4


def _nutation_in_obliquity(t: float, l0: float, lp: float, omega: float) -> float:
    term1 = 9.2 / 3600.0 * math.cos(_deg_to_rad(omega))
    term2 = 0.57 / 3600.0 * math.cos(2.0 * _deg_to_rad(l0))
    term3 = 0.1 / 3600.0 * math.cos(2.0 * _deg_to_rad(lp))
    term4 = 0.09 / 3600.0 * math.cos(2.0 * _deg_to_rad(omega))
    return term1 + term2 + term3 - term4


def _altitude_of_celestial_body(lat: float, decl: float, hour_angle: float) -> float:
    term1 = math.sin(_deg_to_rad(lat)) * math.sin(_deg_to_rad(decl))
    term2 = math.cos(_deg_to_rad(lat)) * math.cos(_deg_to_rad(decl)) * math.cos(_deg_to_rad(hour_angle))
    val = max(-1.0, min(1.0, term1 + term2))
    return _rad_to_deg(math.asin(val))


def _interpolate(y2: float, y1: float, y3: float, n: float) -> float:
    a = y2 - y1
    b = y3 - y2
    c = b - a
    return y2 + (n / 2.0) * (a + b + n * c)


def _interpolate_angles(y2: float, y1: float, y3: float, n: float) -> float:
    a = _unwind_angle(y2 - y1)
    b = _unwind_angle(y3 - y2)
    c = b - a
    return y2 + (n / 2.0) * (a + b + n * c)


def _approximate_transit(longitude: float, sidereal_time: float, right_ascension: float) -> float:
    lw = -longitude
    m0 = _normalize_to_scale((right_ascension + lw - sidereal_time) / 360.0, 1.0)
    expected_transit = _normalize_to_scale((12.0 - longitude / 15.0) / 24.0, 1.0)
    if m0 - expected_transit > 0.5:
        return m0 - 1.0
    if expected_transit - m0 > 0.5:
        return m0 + 1.0
    return m0


def _corrected_transit(
    m0: float,
    longitude: float,
    sidereal_time: float,
    a2: float,
    a1: float,
    a3: float,
) -> float:
    lw = -longitude
    theta = _unwind_angle(sidereal_time + 360.985647 * m0)
    a = _unwind_angle(_interpolate_angles(a2, a1, a3, m0))
    h = _quadrant_shift_angle(theta - lw - a)
    dm = h / -360.0
    return (m0 + dm) * 24.0


def _corrected_hour_angle(
    m0: float,
    angle: float,
    coordinates: Coordinates,
    after_transit: bool,
    sidereal_time: float,
    a2: float,
    a1: float,
    a3: float,
    d2: float,
    d1: float,
    d3: float,
) -> float:
    lw = -coordinates.longitude
    term1 = math.sin(_deg_to_rad(angle)) - math.sin(_deg_to_rad(coordinates.latitude)) * math.sin(_deg_to_rad(d2))
    term2 = math.cos(_deg_to_rad(coordinates.latitude)) * math.cos(_deg_to_rad(d2))
    if term2 == 0.0:
        return float("nan")
    cos_h0 = term1 / term2
    if cos_h0 < -1.0 or cos_h0 > 1.0:
        return float("nan")
    h0 = _rad_to_deg(math.acos(cos_h0))
    m = m0 + h0 / 360.0 if after_transit else m0 - h0 / 360.0
    theta = _unwind_angle(sidereal_time + 360.985647 * m)
    a = _unwind_angle(_interpolate_angles(a2, a1, a3, m))
    delta = _interpolate(d2, d1, d3, m)
    h_angle = theta - lw - a
    h = _altitude_of_celestial_body(coordinates.latitude, delta, h_angle)
    term3 = h - angle
    term4 = (
        360.0
        * math.cos(_deg_to_rad(delta))
        * math.cos(_deg_to_rad(coordinates.latitude))
        * math.sin(_deg_to_rad(h_angle))
    )
    if term4 == 0.0:
        return float("nan")
    dm = term3 / term4
    return (m + dm) * 24.0


def _days_since_solstice(day_of_year: int, year: int, latitude: float) -> int:
    days_in_year = 366 if _is_leap_year(year) else 365
    if latitude >= 0:
        dss = day_of_year + 10
        if dss >= days_in_year:
            dss -= days_in_year
    else:
        southern_offset = 173 if _is_leap_year(year) else 172
        dss = day_of_year - southern_offset
        if dss < 0:
            dss += days_in_year
    return dss


def _seasonal_twilight_adjustment(dyy: int, a: float, b: float, c: float, d: float) -> float:
    if dyy < 91:
        return a + (b - a) / 91.0 * dyy
    if dyy < 137:
        return b + (c - b) / 46.0 * (dyy - 91)
    if dyy < 183:
        return c + (d - c) / 46.0 * (dyy - 137)
    if dyy < 229:
        return d + (c - d) / 46.0 * (dyy - 183)
    if dyy < 275:
        return c + (b - c) / 46.0 * (dyy - 229)
    return b + (a - b) / 91.0 * (dyy - 275)


def _season_adjusted_morning_twilight(
    latitude: float, day_of_year: int, year: int, sunrise: datetime
) -> datetime:
    abs_lat = abs(latitude)
    a = 75.0 + 28.65 / 55.0 * abs_lat
    b = 75.0 + 19.44 / 55.0 * abs_lat
    c = 75.0 + 32.74 / 55.0 * abs_lat
    d = 75.0 + 48.1 / 55.0 * abs_lat
    dyy = _days_since_solstice(day_of_year, year, latitude)
    adj = _seasonal_twilight_adjustment(dyy, a, b, c, d)
    return sunrise + timedelta(seconds=int(math.floor(adj * -60.0 + 0.5)))


def _season_adjusted_evening_twilight(
    latitude: float, day_of_year: int, year: int, sunset: datetime, shafaq: Shafaq
) -> datetime:
    abs_lat = abs(latitude)
    if shafaq is Shafaq.AHMER:
        a = 62.0 + 17.4 / 55.0 * abs_lat
        b = 62.0 - 7.16 / 55.0 * abs_lat
        c = 62.0 + 5.12 / 55.0 * abs_lat
        d = 62.0 + 19.44 / 55.0 * abs_lat
    elif shafaq is Shafaq.ABYAD:
        a = 75.0 + 25.6 / 55.0 * abs_lat
        b = 75.0 + 7.16 / 55.0 * abs_lat
        c = 75.0 + 36.84 / 55.0 * abs_lat
        d = 75.0 + 81.84 / 55.0 * abs_lat
    else:
        a = 75.0 + 25.6 / 55.0 * abs_lat
        b = 75.0 + 2.05 / 55.0 * abs_lat
        c = 75.0 - 9.21 / 55.0 * abs_lat
        d = 75.0 + 6.14 / 55.0 * abs_lat
    dyy = _days_since_solstice(day_of_year, year, latitude)
    adj = _seasonal_twilight_adjustment(dyy, a, b, c, d)
    return sunset + timedelta(seconds=int(math.floor(adj * 60.0 + 0.5)))


class _SolarCoordinates:
    def __init__(self, julian_day: float) -> None:
        t = _julian_century(julian_day)
        l0 = _mean_solar_longitude(t)
        lp = _mean_lunar_longitude(t)
        omega = _ascending_lunar_node_longitude(t)
        lam = _deg_to_rad(_apparent_solar_longitude(t, l0))
        theta0 = _mean_sidereal_time(t)
        d_psi = _nutation_in_longitude(t, l0, lp, omega)
        d_eps = _nutation_in_obliquity(t, l0, lp, omega)
        eps0 = _mean_obliquity_of_ecliptic(t)
        eps_app = _deg_to_rad(_apparent_obliquity_of_ecliptic(t, eps0))

        self.declination = _rad_to_deg(math.asin(math.sin(eps_app) * math.sin(lam)))
        self.right_ascension = _unwind_angle(
            _rad_to_deg(math.atan2(math.cos(eps_app) * math.sin(lam), math.cos(lam)))
        )
        self.apparent_sidereal_time = (
            theta0 + d_psi * 3600.0 * math.cos(_deg_to_rad(eps0 + d_eps)) / 3600.0
        )


class _SolarTime:
    def __init__(self, target_date: date, coordinates: Coordinates) -> None:
        jd = _julian_day(target_date.year, target_date.month, target_date.day, 0.0)
        self.observer = coordinates
        self.solar = _SolarCoordinates(jd)
        self.prev_solar = _SolarCoordinates(jd - 1.0)
        self.next_solar = _SolarCoordinates(jd + 1.0)

        m0 = _approximate_transit(
            coordinates.longitude,
            self.solar.apparent_sidereal_time,
            self.solar.right_ascension,
        )
        solar_altitude = -50.0 / 60.0
        self.approx_transit = m0
        self.transit = _corrected_transit(
            m0,
            coordinates.longitude,
            self.solar.apparent_sidereal_time,
            self.solar.right_ascension,
            self.prev_solar.right_ascension,
            self.next_solar.right_ascension,
        )
        self.sunrise = _corrected_hour_angle(
            m0,
            solar_altitude,
            coordinates,
            False,
            self.solar.apparent_sidereal_time,
            self.solar.right_ascension,
            self.prev_solar.right_ascension,
            self.next_solar.right_ascension,
            self.solar.declination,
            self.prev_solar.declination,
            self.next_solar.declination,
        )
        self.sunset = _corrected_hour_angle(
            m0,
            solar_altitude,
            coordinates,
            True,
            self.solar.apparent_sidereal_time,
            self.solar.right_ascension,
            self.prev_solar.right_ascension,
            self.next_solar.right_ascension,
            self.solar.declination,
            self.prev_solar.declination,
            self.next_solar.declination,
        )

    def hour_angle(self, angle: float, after_transit: bool) -> float:
        return _corrected_hour_angle(
            self.approx_transit,
            angle,
            self.observer,
            after_transit,
            self.solar.apparent_sidereal_time,
            self.solar.right_ascension,
            self.prev_solar.right_ascension,
            self.next_solar.right_ascension,
            self.solar.declination,
            self.prev_solar.declination,
            self.next_solar.declination,
        )

    def afternoon(self, shadow_length: float) -> float:
        tangent = abs(self.observer.latitude - self.solar.declination)
        inverse = shadow_length + math.tan(_deg_to_rad(tangent))
        angle = _rad_to_deg(math.atan(1.0 / inverse))
        return self.hour_angle(angle, True)


def _is_valid_solar_time(st: _SolarTime) -> bool:
    return not math.isnan(st.sunrise) and not math.isnan(st.sunset)


def _resolve_polar_circle(
    resolver: PolarCircleResolution,
    target_date: date,
    coordinates: Coordinates,
) -> tuple[_SolarTime, _SolarTime]:
    if resolver is PolarCircleResolution.AQRAB_YAUM:
        days_added = 1
        direction = 1
        while days_added <= 183:
            test_date = target_date + timedelta(days=direction * days_added)
            tomorrow = test_date + timedelta(days=1)
            st = _SolarTime(test_date, coordinates)
            tomorrow_st = _SolarTime(tomorrow, coordinates)
            if _is_valid_solar_time(st) and _is_valid_solar_time(tomorrow_st):
                return st, tomorrow_st
            if direction < 0:
                days_added += 1
            direction = -direction
    elif resolver is PolarCircleResolution.AQRAB_BALAD:
        step = 0.5
        lat = coordinates.latitude
        sign = 1.0 if lat >= 0 else -1.0
        lat = lat - sign * step
        while abs(lat) >= 65.0:
            test_coords = Coordinates(latitude=lat, longitude=coordinates.longitude)
            tomorrow = target_date + timedelta(days=1)
            st = _SolarTime(target_date, test_coords)
            tomorrow_st = _SolarTime(tomorrow, test_coords)
            if _is_valid_solar_time(st) and _is_valid_solar_time(tomorrow_st):
                return st, tomorrow_st
            lat = lat - sign * step

    return _SolarTime(target_date, coordinates), _SolarTime(target_date + timedelta(days=1), coordinates)


@dataclass(frozen=True)
class PrayerTimes:
    """Computed UTC prayer times for a single date and coordinates."""

    fajr: datetime
    sunrise: datetime
    dhuhr: datetime
    asr: datetime
    sunset: datetime
    maghrib: datetime
    isha: datetime

    @classmethod
    def calculate(
        cls,
        coordinates: Coordinates,
        target_date: date | datetime,
        params: CalculationParameters | None = None,
    ) -> PrayerTimes:
        """Compute Fajr, Sunrise, Dhuhr, Asr, Sunset, Maghrib, and Isha in UTC."""
        if isinstance(target_date, datetime):
            target_date = target_date.date()
        if params is None:
            params = CalculationParameters.for_method()

        solar_time = _SolarTime(target_date, coordinates)
        tomorrow = target_date + timedelta(days=1)
        tomorrow_solar_time = _SolarTime(tomorrow, coordinates)

        dhuhr_time = _hours_to_utc(target_date, solar_time.transit)
        sunrise_time = _hours_to_utc(target_date, solar_time.sunrise)
        sunset_time = _hours_to_utc(target_date, solar_time.sunset)

        if (
            sunrise_time is None
            or sunset_time is None
            or math.isnan(tomorrow_solar_time.sunrise)
        ) and params.polar_circle_resolution is not PolarCircleResolution.UNRESOLVED:
            solar_time, tomorrow_solar_time = _resolve_polar_circle(
                params.polar_circle_resolution, target_date, coordinates
            )
            dhuhr_time = _hours_to_utc(target_date, solar_time.transit)
            sunrise_time = _hours_to_utc(target_date, solar_time.sunrise)
            sunset_time = _hours_to_utc(target_date, solar_time.sunset)

        if dhuhr_time is None or sunrise_time is None or sunset_time is None:
            raise ValueError(
                f"Solar sunrise/sunset undefined for coordinates ({coordinates.latitude}, {coordinates.longitude}) on {target_date}"
            )

        asr_time = _hours_to_utc(target_date, solar_time.afternoon(params.madhab.shadow_length))
        tomorrow_sunrise = _hours_to_utc(tomorrow, tomorrow_solar_time.sunrise)
        if asr_time is None or tomorrow_sunrise is None:
            raise ValueError("Unable to compute Asr or next-day sunrise for polar coordinates")

        night_seconds = (tomorrow_sunrise - sunset_time).total_seconds()

        fajr_time = _hours_to_utc(target_date, solar_time.hour_angle(-1.0 * params.fajr_angle, False))
        if params.method == CalculationMethodName.MOONSIGHTING and coordinates.latitude >= HIGH_LATITUDE_THRESHOLD:
            fajr_time = sunrise_time - timedelta(seconds=night_seconds / 7.0)

        if params.method == CalculationMethodName.MOONSIGHTING:
            safe_fajr = _season_adjusted_morning_twilight(
                coordinates.latitude, _day_of_year(target_date), target_date.year, sunrise_time
            )
        else:
            fajr_portion, _ = params.night_portions()
            safe_fajr = sunrise_time - timedelta(seconds=fajr_portion * night_seconds)

        if fajr_time is None or safe_fajr > fajr_time:
            fajr_time = safe_fajr

        if params.isha_interval > 0:
            isha_time = sunset_time + timedelta(minutes=params.isha_interval)
        else:
            isha_time = _hours_to_utc(target_date, solar_time.hour_angle(-1.0 * params.isha_angle, True))
            if params.method == CalculationMethodName.MOONSIGHTING and coordinates.latitude >= HIGH_LATITUDE_THRESHOLD:
                isha_time = sunset_time + timedelta(seconds=night_seconds / 7.0)

            if params.method == CalculationMethodName.MOONSIGHTING:
                safe_isha = _season_adjusted_evening_twilight(
                    coordinates.latitude,
                    _day_of_year(target_date),
                    target_date.year,
                    sunset_time,
                    params.shafaq,
                )
            else:
                _, isha_portion = params.night_portions()
                safe_isha = sunset_time + timedelta(seconds=isha_portion * night_seconds)

            if isha_time is None or safe_isha < isha_time:
                isha_time = safe_isha

        maghrib_time = sunset_time
        if params.maghrib_angle:
            angle_maghrib = _hours_to_utc(
                target_date, solar_time.hour_angle(-1.0 * params.maghrib_angle, True)
            )
            if angle_maghrib is not None and sunset_time < angle_maghrib < isha_time:
                maghrib_time = angle_maghrib

        fajr_adj = params.adjustments.fajr + params.method_adjustments.fajr
        sunrise_adj = params.adjustments.sunrise + params.method_adjustments.sunrise
        dhuhr_adj = params.adjustments.dhuhr + params.method_adjustments.dhuhr
        asr_adj = params.adjustments.asr + params.method_adjustments.asr
        maghrib_adj = params.adjustments.maghrib + params.method_adjustments.maghrib
        isha_adj = params.adjustments.isha + params.method_adjustments.isha

        fajr_final = _rounded_minute(fajr_time + timedelta(minutes=fajr_adj), params.rounding)
        sunrise_final = _rounded_minute(sunrise_time + timedelta(minutes=sunrise_adj), params.rounding)
        dhuhr_final = _rounded_minute(dhuhr_time + timedelta(minutes=dhuhr_adj), params.rounding)
        asr_final = _rounded_minute(asr_time + timedelta(minutes=asr_adj), params.rounding)
        sunset_final = _rounded_minute(sunset_time, params.rounding)
        maghrib_final = _rounded_minute(maghrib_time + timedelta(minutes=maghrib_adj), params.rounding)
        isha_final = _rounded_minute(isha_time + timedelta(minutes=isha_adj), params.rounding)

        assert fajr_final and sunrise_final and dhuhr_final and asr_final and sunset_final and maghrib_final and isha_final
        return cls(
            fajr=fajr_final,
            sunrise=sunrise_final,
            dhuhr=dhuhr_final,
            asr=asr_final,
            sunset=sunset_final,
            maghrib=maghrib_final,
            isha=isha_final,
        )

    def as_local(self, tz: tzinfo | None = None) -> dict[str, datetime]:
        """Return all 7 astronomical timestamps converted to *tz* (local tz by default)."""
        return {
            "fajr": self.fajr.astimezone(tz),
            "sunrise": self.sunrise.astimezone(tz),
            "dhuhr": self.dhuhr.astimezone(tz),
            "asr": self.asr.astimezone(tz),
            "sunset": self.sunset.astimezone(tz),
            "maghrib": self.maghrib.astimezone(tz),
            "isha": self.isha.astimezone(tz),
        }


def qibla_direction(coordinates: Coordinates) -> float:
    """Compute clockwise Qibla bearing in degrees [0, 360) from true North."""
    lon_diff = _deg_to_rad(_KAABA_LON) - _deg_to_rad(coordinates.longitude)
    lat_rad = _deg_to_rad(coordinates.latitude)
    kaaba_lat_rad = _deg_to_rad(_KAABA_LAT)
    term1 = math.sin(lon_diff)
    term2 = math.cos(lat_rad) * math.tan(kaaba_lat_rad)
    term3 = math.sin(lat_rad) * math.cos(lon_diff)
    angle = math.atan2(term1, term2 - term3)
    return _unwind_angle(_rad_to_deg(angle))


# ---------------------------------------------------------------------------
# Schedule & status evaluation (matching src/checkins/prayerTimes.ts)
# ---------------------------------------------------------------------------

DEFAULT_PRAYER_SCHEDULES: list[PrayerSchedule] = [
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
]


def format_prayer_time(dt: datetime) -> str:
    """Format a local datetime as 'HH:MM AM/PM' matching prayerTimes.ts."""
    hours = dt.hour
    minutes = dt.minute
    ampm = "PM" if hours >= 12 else "AM"
    hours = hours % 12
    hours = hours if hours else 12
    return f"{hours:02d}:{minutes:02d} {ampm}"


def _to_minutes(dt: datetime) -> int:
    return dt.hour * 60 + dt.minute


def calculate_schedules(
    coordinates: Coordinates | None = None,
    fiqh: Fiqh | str | None = Fiqh.HANAFI,
    target_date: date | datetime | None = None,
    method: CalculationMethodName | str = CalculationMethodName.MWL,
    tz: tzinfo | None = None,
) -> list[PrayerSchedule]:
    """Compute the 5 daily PrayerSchedule windows, falling back to DEFAULT_PRAYER_SCHEDULES."""
    if coordinates is None:
        return list(DEFAULT_PRAYER_SCHEDULES)

    if target_date is None:
        target_date = datetime.now(tz=tz)
    elif isinstance(target_date, datetime) and tz is None and target_date.tzinfo is not None:
        tz = target_date.tzinfo

    try:
        params = CalculationParameters.for_method(method=method, fiqh=fiqh)
        pt = PrayerTimes.calculate(coordinates, target_date, params)
        local = pt.as_local(tz=tz)

        fajr_dt = local["fajr"]
        sunrise_dt = local["sunrise"]
        dhuhr_dt = local["dhuhr"]
        asr_dt = local["asr"]
        maghrib_dt = local["maghrib"]
        isha_dt = local["isha"]

        return [
            PrayerSchedule(
                name=PrayerName.FAJR,
                label=PRAYER_LABELS[PrayerName.FAJR],
                arabic=PRAYER_ARABIC[PrayerName.FAJR],
                time=format_prayer_time(fajr_dt),
                start_minutes=_to_minutes(fajr_dt),
                end_minutes=_to_minutes(sunrise_dt),
            ),
            PrayerSchedule(
                name=PrayerName.ZUHR,
                label=PRAYER_LABELS[PrayerName.ZUHR],
                arabic=PRAYER_ARABIC[PrayerName.ZUHR],
                time=format_prayer_time(dhuhr_dt),
                start_minutes=_to_minutes(dhuhr_dt),
                end_minutes=_to_minutes(asr_dt),
            ),
            PrayerSchedule(
                name=PrayerName.ASR,
                label=PRAYER_LABELS[PrayerName.ASR],
                arabic=PRAYER_ARABIC[PrayerName.ASR],
                time=format_prayer_time(asr_dt),
                start_minutes=_to_minutes(asr_dt),
                end_minutes=_to_minutes(maghrib_dt),
            ),
            PrayerSchedule(
                name=PrayerName.MAGHRIB,
                label=PRAYER_LABELS[PrayerName.MAGHRIB],
                arabic=PRAYER_ARABIC[PrayerName.MAGHRIB],
                time=format_prayer_time(maghrib_dt),
                start_minutes=_to_minutes(maghrib_dt),
                end_minutes=_to_minutes(isha_dt),
            ),
            PrayerSchedule(
                name=PrayerName.ISHA,
                label=PRAYER_LABELS[PrayerName.ISHA],
                arabic=PRAYER_ARABIC[PrayerName.ISHA],
                time=format_prayer_time(isha_dt),
                start_minutes=_to_minutes(isha_dt),
                end_minutes=23 * 60 + 59,
            ),
        ]
    except Exception:
        return list(DEFAULT_PRAYER_SCHEDULES)


def get_prayer_states(
    offered_prayers: list[PrayerName] | set[PrayerName] | tuple[PrayerName, ...],
    now: datetime | None = None,
    coordinates: Coordinates | None = None,
    fiqh: Fiqh | str | None = Fiqh.HANAFI,
    method: CalculationMethodName | str = CalculationMethodName.MWL,
    tz: tzinfo | None = None,
) -> list[PrayerItemState]:
    """Derive real-time PrayerItemState for each of the 5 prayers for today."""
    if now is None:
        now = datetime.now(tz=tz)
    elif tz is None and now.tzinfo is not None:
        tz = now.tzinfo

    offered_set = {
        p if isinstance(p, PrayerName) else PrayerName(p) for p in offered_prayers
    }
    current_minutes = now.hour * 60 + now.minute
    schedules = calculate_schedules(
        coordinates=coordinates,
        fiqh=fiqh,
        target_date=now,
        method=method,
        tz=tz,
    )

    states: list[PrayerItemState] = []
    for schedule in schedules:
        if schedule.name in offered_set:
            states.append(
                PrayerItemState(
                    schedule=schedule,
                    status=PrayerStatus.COMPLETED,
                    is_offered=True,
                    status_text="Offered",
                )
            )
            continue

        if current_minutes >= schedule.end_minutes:
            states.append(
                PrayerItemState(
                    schedule=schedule,
                    status=PrayerStatus.PAST,
                    is_offered=False,
                    status_text="Time passed",
                )
            )
            continue

        if schedule.start_minutes <= current_minutes < schedule.end_minutes:
            remaining = schedule.end_minutes - current_minutes
            hours = remaining // 60
            mins = remaining % 60
            remaining_label = f"{hours}h {mins}m left" if hours > 0 else f"{mins}m left"
            states.append(
                PrayerItemState(
                    schedule=schedule,
                    status=PrayerStatus.ACTIVE,
                    is_offered=False,
                    status_text="Active now",
                    time_remaining=remaining_label,
                )
            )
            continue

        minutes_until = schedule.start_minutes - current_minutes
        if 0 < minutes_until <= 45:
            states.append(
                PrayerItemState(
                    schedule=schedule,
                    status=PrayerStatus.UPCOMING,
                    is_offered=False,
                    status_text="About to arrive",
                    time_remaining=f"In {minutes_until}m",
                )
            )
            continue

        hours_until = minutes_until // 60
        mins_rem = minutes_until % 60
        if hours_until > 0:
            future_label = f"In {hours_until}h {mins_rem}m" if mins_rem > 0 else f"In {hours_until}h "
            # Match prayerTimes.ts spacing when mins_rem == 0 (`In Xh `) or clean:
            future_label = future_label.rstrip()
        else:
            future_label = f"In {minutes_until}m"
        states.append(
            PrayerItemState(
                schedule=schedule,
                status=PrayerStatus.FUTURE,
                is_offered=False,
                status_text="Upcoming",
                time_remaining=future_label,
            )
        )

    return states
