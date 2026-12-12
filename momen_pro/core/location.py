"""Linux location detection, city presets, and manual coordinate helpers.

Provides:
- GeoClue2 D-Bus geolocation (``org.freedesktop.GeoClue2``) when available.
- Safe optional IP geolocation fallback (opt-in / non-throwing).
- Popular city presets and search matching ``PrayerSettingsStep.tsx``.
- Manual latitude/longitude validation and nearest-city labeling.
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from dataclasses import dataclass

from momen_pro import APP_ID
from momen_pro.models import Coordinates


@dataclass(frozen=True)
class CityLocation:
    """Preset city with coordinates for offline prayer-time calculation."""

    name: str
    country: str
    latitude: float
    longitude: float

    @property
    def coordinates(self) -> Coordinates:
        return Coordinates(latitude=self.latitude, longitude=self.longitude)

    @property
    def display_name(self) -> str:
        return f"{self.name}, {self.country}"


@dataclass(frozen=True)
class LocationResult:
    """Resolved geographic location and its source."""

    coordinates: Coordinates
    location_name: str
    source: str  # "geoclue2", "ip", "city", "manual"


POPULAR_CITIES: tuple[CityLocation, ...] = (
    CityLocation("Makkah", "Saudi Arabia", 21.4225, 39.8262),
    CityLocation("Madinah", "Saudi Arabia", 24.5247, 39.5692),
    CityLocation("Cairo", "Egypt", 30.0444, 31.2357),
    CityLocation("Istanbul", "Turkey", 41.0082, 28.9784),
    CityLocation("Lahore", "Pakistan", 31.5204, 74.3587),
    CityLocation("Karachi", "Pakistan", 24.8607, 67.0011),
    CityLocation("London", "United Kingdom", 51.5074, -0.1278),
    CityLocation("New York", "United States", 40.7128, -74.0060),
    CityLocation("Dubai", "UAE", 25.2048, 55.2708),
    CityLocation("Kuala Lumpur", "Malaysia", 3.1390, 101.6869),
    CityLocation("Jakarta", "Indonesia", -6.2088, 106.8456),
    CityLocation("Toronto", "Canada", 43.6532, -79.3832),
)


def validate_coordinates(latitude: float, longitude: float) -> Coordinates:
    """Validate geographic coordinates and return a Coordinates dataclass."""
    lat = float(latitude)
    lon = float(longitude)
    if math.isnan(lat) or math.isinf(lat) or not (-90.0 <= lat <= 90.0):
        raise ValueError(f"Latitude must be between -90 and 90, got {latitude!r}")
    if math.isnan(lon) or math.isinf(lon) or not (-180.0 <= lon <= 180.0):
        raise ValueError(f"Longitude must be between -180 and 180, got {longitude!r}")
    return Coordinates(latitude=lat, longitude=lon)


def search_cities(query: str) -> list[CityLocation]:
    """Filter POPULAR_CITIES by case-insensitive substring on name or country."""
    q = query.strip().lower()
    if not q:
        return list(POPULAR_CITIES)
    return [
        city
        for city in POPULAR_CITIES
        if q in city.name.lower() or q in city.country.lower()
    ]


def find_city(name: str) -> CityLocation | None:
    """Find a preset city by exact name (case-insensitive) or unique prefix."""
    q = name.strip().lower()
    if not q:
        return None
    for city in POPULAR_CITIES:
        if city.name.lower() == q or city.display_name.lower() == q:
            return city
    matches = search_cities(q)
    return matches[0] if len(matches) == 1 else None


def _haversine_km(a: Coordinates, b: Coordinates) -> float:
    earth_radius_km = 6371.0
    lat1 = math.radians(a.latitude)
    lat2 = math.radians(b.latitude)
    dlat = math.radians(b.latitude - a.latitude)
    dlon = math.radians(b.longitude - a.longitude)
    h = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    )
    return 2.0 * earth_radius_km * math.asin(min(1.0, math.sqrt(h)))


def nearest_city(
    coordinates: Coordinates,
    *,
    max_distance_km: float | None = None,
) -> tuple[CityLocation, float] | None:
    """Return the closest preset CityLocation and distance in km."""
    best_city: CityLocation | None = None
    best_dist = float("inf")
    for city in POPULAR_CITIES:
        dist = _haversine_km(coordinates, city.coordinates)
        if dist < best_dist:
            best_dist = dist
            best_city = city
    if best_city is None:
        return None
    if max_distance_km is not None and best_dist > max_distance_km:
        return None
    return best_city, best_dist


def label_for_coordinates(coordinates: Coordinates) -> str:
    """Best-effort human label for coordinates without requiring network access."""
    nearby = nearest_city(coordinates, max_distance_km=75.0)
    if nearby is not None:
        return nearby[0].display_name
    return f"{coordinates.latitude:.2f}, {coordinates.longitude:.2f}"


def manual_city_location(city_name: str) -> LocationResult | None:
    """Resolve a preset city name into a LocationResult."""
    city = find_city(city_name)
    if city is None:
        return None
    return LocationResult(
        coordinates=city.coordinates,
        location_name=city.display_name,
        source="city",
    )


def manual_coordinates_location(
    latitude: float,
    longitude: float,
    label: str = "",
) -> LocationResult:
    """Build a validated manual LocationResult from latitude/longitude."""
    coords = validate_coordinates(latitude, longitude)
    resolved_label = label.strip() or label_for_coordinates(coords)
    return LocationResult(
        coordinates=coords,
        location_name=resolved_label,
        source="manual",
    )


def detect_geoclue2(timeout_seconds: float = 3.0) -> LocationResult | None:
    """Attempt location detection via org.freedesktop.GeoClue2 on the system D-Bus.

    Returns None gracefully if PyGObject/Gio is unavailable, GeoClue2 is not
    installed/running, permission is denied, or no fix arrives before timeout.
    """
    try:
        import gi

        gi.require_version("Gio", "2.0")
        gi.require_version("GLib", "2.0")
        from gi.repository import Gio, GLib
    except Exception:
        return None

    timeout_ms = max(200, int(timeout_seconds * 1000))
    bus_name = "org.freedesktop.GeoClue2"
    manager_path = "/org/freedesktop/GeoClue2/Manager"
    client_path: str | None = None
    bus = None

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        manager = Gio.DBusProxy.new_sync(
            bus,
            Gio.DBusProxyFlags.NONE,
            None,
            bus_name,
            manager_path,
            "org.freedesktop.GeoClue2.Manager",
            None,
        )
        res = manager.call_sync(
            "GetClient",
            None,
            Gio.DBusCallFlags.NONE,
            timeout_ms,
            None,
        )
        client_path = res.unpack()[0]
        if not client_path:
            return None

        props = Gio.DBusProxy.new_sync(
            bus,
            Gio.DBusProxyFlags.NONE,
            None,
            bus_name,
            client_path,
            "org.freedesktop.DBus.Properties",
            None,
        )
        props.call_sync(
            "Set",
            GLib.Variant(
                "(ssv)",
                ("org.freedesktop.GeoClue2.Client", "DesktopId", GLib.Variant("s", APP_ID)),
            ),
            Gio.DBusCallFlags.NONE,
            timeout_ms,
            None,
        )
        props.call_sync(
            "Set",
            GLib.Variant(
                "(ssv)",
                (
                    "org.freedesktop.GeoClue2.Client",
                    "RequestedAccuracyLevel",
                    GLib.Variant("u", 4),
                ),
            ),
            Gio.DBusCallFlags.NONE,
            timeout_ms,
            None,
        )

        client = Gio.DBusProxy.new_sync(
            bus,
            Gio.DBusProxyFlags.NONE,
            None,
            bus_name,
            client_path,
            "org.freedesktop.GeoClue2.Client",
            None,
        )

        location_path_holder: list[str] = []
        loop = GLib.MainLoop()

        def _on_signal(_proxy, _sender, signal_name, parameters):
            if signal_name == "LocationUpdated":
                try:
                    _old_path, new_path = parameters.unpack()
                    if new_path and new_path != "/":
                        location_path_holder.append(new_path)
                        loop.quit()
                except Exception:
                    loop.quit()

        sig_id = client.connect("g-signal", _on_signal)
        timer_id = GLib.timeout_add(timeout_ms, lambda: (loop.quit(), False)[1])
        try:
            client.call_sync(
                "Start", None, Gio.DBusCallFlags.NONE, timeout_ms, None
            )
            loc_prop = client.get_cached_property("Location")
            if loc_prop is not None:
                initial_path = loc_prop.unpack()
                if initial_path and initial_path != "/":
                    location_path_holder.append(initial_path)

            if not location_path_holder:
                loop.run()
        finally:
            GLib.source_remove(timer_id)
            client.disconnect(sig_id)
            try:
                client.call_sync("Stop", None, Gio.DBusCallFlags.NONE, 500, None)
            except Exception:
                pass

        if not location_path_holder:
            return None

        loc_proxy = Gio.DBusProxy.new_sync(
            bus,
            Gio.DBusProxyFlags.NONE,
            None,
            bus_name,
            location_path_holder[0],
            "org.freedesktop.GeoClue2.Location",
            None,
        )
        lat_var = loc_proxy.get_cached_property("Latitude")
        lon_var = loc_proxy.get_cached_property("Longitude")
        desc_var = loc_proxy.get_cached_property("Description")
        if lat_var is None or lon_var is None:
            return None

        coords = validate_coordinates(lat_var.unpack(), lon_var.unpack())
        desc = desc_var.unpack() if desc_var is not None else ""
        label = str(desc).strip() or label_for_coordinates(coords)
        return LocationResult(
            coordinates=coords,
            location_name=label,
            source="geoclue2",
        )
    except Exception:
        return None


def detect_ip_location(
    timeout_seconds: float = 3.0,
    endpoint: str = "https://ipapi.co/json/",
) -> LocationResult | None:
    """Optional, safe IP geolocation fallback using stdlib urllib."""
    req = urllib.request.Request(
        endpoint,
        headers={"User-Agent": "momen-pro-linux/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None

        lat = data.get("latitude", data.get("lat"))
        lon = data.get("longitude", data.get("lon"))
        if lat is None or lon is None:
            return None
        coords = validate_coordinates(float(lat), float(lon))
        city = str(data.get("city") or "").strip()
        country = str(data.get("country_name") or data.get("country") or "").strip()
        if city and country:
            label = f"{city}, {country}"
        elif city or country:
            label = city or country
        else:
            label = label_for_coordinates(coords)
        return LocationResult(
            coordinates=coords,
            location_name=label,
            source="ip",
        )
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return None


def detect_location(
    *,
    allow_ip_fallback: bool = True,
    timeout_seconds: float = 3.0,
) -> LocationResult | None:
    """Detect current Linux location via GeoClue2 D-Bus, with optional IP fallback."""
    result = detect_geoclue2(timeout_seconds=timeout_seconds)
    if result is not None:
        return result
    if allow_ip_fallback:
        return detect_ip_location(timeout_seconds=timeout_seconds)
    return None
