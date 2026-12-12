"""Linux desktop notifications (libnotify / Gio.Notification) and non-blocking chime."""

from __future__ import annotations

import math
import os
import shutil
import struct
import subprocess
import threading
import wave
from pathlib import Path
from typing import Any

from momen_pro import APP_ID, APP_NAME
from momen_pro.models import PRAYER_LABELS, PrayerName


def _default_icon_path() -> str:
    candidate = Path(__file__).resolve().parent.parent.parent / "assets" / "icon.png"
    return str(candidate) if candidate.exists() else "appointment-soon"


def _chime_cache_path() -> Path:
    cache_home = os.environ.get("XDG_CACHE_HOME", "").strip()
    root = Path(cache_home).expanduser() if cache_home else Path.home() / ".cache"
    return root / "momen-pro" / "prayer-chime.wav"


def ensure_chime_wav(path: Path | None = None) -> Path:
    """Generate a gentle two-tone chime WAV file on disk if not already present."""
    target = path or _chime_cache_path()
    if target.exists() and target.stat().st_size > 44:
        return target

    target.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    duration_sec = 0.85
    num_samples = int(sample_rate * duration_sec)
    # Soft resonant harmonic chime (D5 + A5)
    f1 = 587.33
    f2 = 880.00
    frames = bytearray()
    for i in range(num_samples):
        t = i / sample_rate
        envelope = math.exp(-4.5 * t) * min(1.0, t / 0.015)
        sample = envelope * (0.65 * math.sin(2.0 * math.pi * f1 * t) + 0.35 * math.sin(2.0 * math.pi * f2 * t))
        pcm = max(-32767, min(32767, int(sample * 14000)))
        frames.extend(struct.pack("<h", pcm))

    with wave.open(str(target), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(bytes(frames))

    return target


def _find_audio_command(wav_path: Path) -> list[str] | None:
    for binary in ("pw-play", "paplay", "aplay"):
        exe = shutil.which(binary)
        if exe:
            return [exe, str(wav_path)]
    canberra = shutil.which("canberra-gtk-play")
    if canberra:
        return [canberra, "-f", str(wav_path)]
    return None


def play_chime(*, sound_file: Path | str | None = None, enabled: bool = True) -> bool:
    """Play a gentle prayer chime asynchronously without blocking the caller.

    Returns True if playback was dispatched to a background player, False otherwise.
    """
    if not enabled:
        return False

    try:
        wav_path = Path(sound_file) if sound_file is not None else ensure_chime_wav()
        if not wav_path.exists():
            return False
        cmd = _find_audio_command(wav_path)
        if not cmd:
            return False

        def _spawn() -> None:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                )
                proc.wait(timeout=5.0)
            except Exception:
                pass

        thread = threading.Thread(target=_spawn, name="momen-chime", daemon=True)
        thread.start()
        return True
    except Exception:
        return False


class NotificationService:
    """Cross-desktop Linux notification sender with libnotify, Gio, and notify-send fallback."""

    def __init__(
        self,
        app_name: str = APP_NAME,
        app_id: str = APP_ID,
        *,
        gio_app: Any | None = None,
        icon_path: str | None = None,
    ) -> None:
        self.app_name = app_name
        self.app_id = app_id
        self.gio_app = gio_app
        self.icon_path = icon_path or _default_icon_path()
        self._notify_module: Any | None = None
        self._notify_initialized = False

    def _ensure_libnotify(self) -> Any | None:
        if self._notify_module is not None:
            return self._notify_module if self._notify_initialized else None
        try:
            import gi

            gi.require_version("Notify", "0.7")
            from gi.repository import Notify

            self._notify_module = Notify
            if not Notify.is_initted():
                self._notify_initialized = bool(Notify.init(self.app_name))
            else:
                self._notify_initialized = True
            return Notify if self._notify_initialized else None
        except Exception:
            self._notify_module = False
            self._notify_initialized = False
            return None

    def send(
        self,
        title: str,
        body: str,
        *,
        urgency: str = "normal",
        notification_id: str | None = None,
        play_sound: bool = False,
    ) -> bool:
        """Send a Linux desktop notification; returns True if a backend accepted it."""
        sent = False

        # 1. Prefer Gio.Notification when an active Gio.Application is wired
        if self.gio_app is not None:
            try:
                import gi

                gi.require_version("Gio", "2.0")
                from gi.repository import Gio

                notif = Gio.Notification.new(title)
                notif.set_body(body)
                if Path(self.icon_path).exists():
                    gicon = Gio.FileIcon.new(Gio.File.new_for_path(self.icon_path))
                    notif.set_icon(gicon)
                if urgency == "critical":
                    notif.set_priority(Gio.NotificationPriority.URGENT)
                elif urgency == "low":
                    notif.set_priority(Gio.NotificationPriority.LOW)
                else:
                    notif.set_priority(Gio.NotificationPriority.NORMAL)
                self.gio_app.send_notification(notification_id, notif)
                sent = True
            except Exception:
                sent = False

        # 2. Try libnotify (gi.repository.Notify)
        if not sent:
            notify_mod = self._ensure_libnotify()
            if notify_mod is not None:
                try:
                    n = notify_mod.Notification.new(title, body, self.icon_path)
                    if urgency == "critical":
                        n.set_urgency(notify_mod.Urgency.CRITICAL)
                    elif urgency == "low":
                        n.set_urgency(notify_mod.Urgency.LOW)
                    else:
                        n.set_urgency(notify_mod.Urgency.NORMAL)
                    sent = bool(n.show())
                except Exception:
                    sent = False

        # 3. Fallback to notify-send CLI
        if not sent:
            exe = shutil.which("notify-send")
            if exe:
                try:
                    subprocess.Popen(
                        [
                            exe,
                            "--app-name",
                            self.app_name,
                            "--urgency",
                            urgency,
                            "--icon",
                            self.icon_path,
                            title,
                            body,
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        stdin=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    sent = True
                except Exception:
                    sent = False

        if play_sound:
            play_chime()

        return sent

    def send_prayer_notification(
        self,
        prayer: PrayerName | str,
        time_str: str = "",
        *,
        minutes_until: int = 0,
        play_sound: bool = True,
    ) -> bool:
        """Send a prayer-time reminder or active window notification."""
        p = prayer if isinstance(prayer, PrayerName) else PrayerName(prayer)
        label = PRAYER_LABELS[p]
        if minutes_until > 0:
            title = f"{label} arrives in {minutes_until}m"
            body = (
                f"{label} begins at {time_str}. Prepare for prayer."
                if time_str
                else f"Prepare for {label} prayer."
            )
            urgency = "normal"
        else:
            title = f"Time for {label}"
            body = (
                f"{label} ({time_str}) — take a quiet moment for prayer."
                if time_str
                else f"Take a quiet moment for {label} prayer."
            )
            urgency = "critical"

        return self.send(
            title,
            body,
            urgency=urgency,
            notification_id=f"{self.app_id}.prayer.{p.value}",
            play_sound=play_sound,
        )
