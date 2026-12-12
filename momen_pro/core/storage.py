"""XDG-compliant JSON persistence for Momen Pro on Linux.

Replaces React Native's AsyncStorage and expo-secure-store:
- Preferences and blocker config live under ``$XDG_CONFIG_HOME/momen-pro/``
  (default ``~/.config/momen-pro/``).
- Check-ins and daily history live under ``$XDG_DATA_HOME/momen-pro/``
  (default ``~/.local/share/momen-pro/``).
- Sensitive secrets (such as Guardian PIN hashes and secret keys) live in
  ``$XDG_CONFIG_HOME/momen-pro/secrets.json`` with strict ``0600`` permissions.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Any

from momen_pro.models import BlockerConfig, CheckinDayState, OnboardingState

APP_DIR_NAME = "momen-pro"


def xdg_config_dir(app_name: str = APP_DIR_NAME) -> Path:
    """Return the XDG config directory for Momen Pro."""
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / app_name


def xdg_data_dir(app_name: str = APP_DIR_NAME) -> Path:
    """Return the XDG data directory for Momen Pro."""
    base = os.environ.get("XDG_DATA_HOME", "").strip()
    root = Path(base).expanduser() if base else Path.home() / ".local" / "share"
    return root / app_name


def _atomic_write_json(path: Path, payload: Any, *, mode: int | None = None) -> None:
    """Atomically write JSON data to *path*, optionally enforcing file mode."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is not None:
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        if mode is not None:
            os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        if mode is not None:
            os.chmod(path, mode)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _read_json(path: Path) -> Any | None:
    """Read and parse JSON from *path*, returning None if missing or corrupt."""
    if not path.exists():
        return None
    try:
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw)
    except (OSError, json.JSONDecodeError, ValueError):
        return None


class Storage:
    """Persistent XDG JSON store for onboarding, check-ins, history, blocker, and secrets."""

    def __init__(
        self,
        config_dir: Path | str | None = None,
        data_dir: Path | str | None = None,
    ) -> None:
        self.config_dir = Path(config_dir) if config_dir is not None else xdg_config_dir()
        self.data_dir = Path(data_dir) if data_dir is not None else xdg_data_dir()

    @property
    def onboarding_path(self) -> Path:
        return self.config_dir / "onboarding.json"

    @property
    def blocker_path(self) -> Path:
        return self.config_dir / "blocker.json"

    @property
    def secrets_path(self) -> Path:
        return self.config_dir / "secrets.json"

    @property
    def checkins_path(self) -> Path:
        return self.data_dir / "checkins.json"

    @property
    def history_path(self) -> Path:
        return self.data_dir / "history.json"

    # -- Onboarding & Preferences -------------------------------------------------

    def load_onboarding(self) -> OnboardingState:
        """Load saved OnboardingState, or return defaults if absent/corrupt."""
        data = _read_json(self.onboarding_path)
        if isinstance(data, dict):
            try:
                return OnboardingState.from_dict(data)
            except (KeyError, TypeError, ValueError):
                pass
        return OnboardingState()

    def save_onboarding(self, state: OnboardingState) -> None:
        """Persist OnboardingState to XDG config directory."""
        _atomic_write_json(self.onboarding_path, state.to_dict())

    def reset_onboarding(self) -> OnboardingState:
        """Reset onboarding state to defaults and persist it."""
        state = OnboardingState()
        self.save_onboarding(state)
        return state

    # -- Daily Check-ins & History ------------------------------------------------

    def load_checkins(self) -> CheckinDayState | None:
        """Load the stored CheckinDayState, or None if missing/corrupt."""
        data = _read_json(self.checkins_path)
        if isinstance(data, dict):
            try:
                return CheckinDayState.from_dict(data)
            except (KeyError, TypeError, ValueError):
                pass
        return None

    def save_checkins(self, state: CheckinDayState) -> None:
        """Persist the current day's CheckinDayState."""
        _atomic_write_json(self.checkins_path, state.to_dict())

    def load_history(self) -> dict[str, CheckinDayState]:
        """Load archived daily check-ins keyed by YYYY-MM-DD."""
        data = _read_json(self.history_path)
        if not isinstance(data, dict):
            return {}
        history: dict[str, CheckinDayState] = {}
        for day_str, record in data.items():
            if not isinstance(record, dict):
                continue
            try:
                entry = CheckinDayState.from_dict({**record, "day": str(day_str)})
                history[str(day_str)] = entry
            except (KeyError, TypeError, ValueError):
                continue
        return history

    def save_history(self, history: dict[str, CheckinDayState]) -> None:
        """Persist archived daily check-ins keyed by YYYY-MM-DD."""
        payload = {day_str: entry.to_dict() for day_str, entry in sorted(history.items())}
        _atomic_write_json(self.history_path, payload)

    def archive_day(self, state: CheckinDayState, *, max_days: int = 90) -> dict[str, CheckinDayState]:
        """Store *state* in history, trimming oldest entries beyond *max_days*."""
        history = self.load_history()
        history[state.day] = state
        if max_days > 0 and len(history) > max_days:
            keys_to_keep = sorted(history.keys())[-max_days:]
            history = {k: history[k] for k in keys_to_keep}
        self.save_history(history)
        return history

    # -- Blocker Config -----------------------------------------------------------

    def load_blocker_config(self) -> BlockerConfig:
        """Load saved BlockerConfig, or return defaults if absent/corrupt."""
        data = _read_json(self.blocker_path)
        if isinstance(data, dict):
            try:
                return BlockerConfig.from_dict(data)
            except (KeyError, TypeError, ValueError):
                pass
        return BlockerConfig()

    def save_blocker_config(self, config: BlockerConfig) -> None:
        """Persist BlockerConfig to XDG config directory, preserving irreversible adult shield lock."""
        existing = _read_json(self.blocker_path)
        if isinstance(existing, dict):
            prev_shield = existing.get("adult_shield")
            if isinstance(prev_shield, dict) and prev_shield.get("locked"):
                config.adult_shield.locked = True
                if config.adult_shield.locked_at_ms is None and prev_shield.get("locked_at_ms") is not None:
                    config.adult_shield.locked_at_ms = int(prev_shield["locked_at_ms"])
        _atomic_write_json(self.blocker_path, config.to_dict())

    # -- Secrets (0600 permissions) -----------------------------------------------

    def _load_secrets_dict(self) -> dict[str, str]:
        data = _read_json(self.secrets_path)
        if not isinstance(data, dict):
            return {}
        return {str(k): str(v) for k, v in data.items() if v is not None}

    def get_secret(self, key: str) -> str | None:
        """Retrieve a secret value by key, or None if not present."""
        return self._load_secrets_dict().get(key)

    def set_secret(self, key: str, value: str) -> None:
        """Store a secret value under *key* in secrets.json with 0600 permissions."""
        secrets = self._load_secrets_dict()
        secrets[key] = value
        _atomic_write_json(self.secrets_path, secrets, mode=stat.S_IRUSR | stat.S_IWUSR)

    def delete_secret(self, key: str) -> bool:
        """Remove a secret key if present; returns True if removed."""
        secrets = self._load_secrets_dict()
        if key not in secrets:
            return False
        del secrets[key]
        _atomic_write_json(self.secrets_path, secrets, mode=stat.S_IRUSR | stat.S_IWUSR)
        return True

    def clear_all(self) -> None:
        """Delete all stored JSON files for Momen Pro."""
        for path in (
            self.onboarding_path,
            self.blocker_path,
            self.secrets_path,
            self.checkins_path,
            self.history_path,
        ):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


_default_storage: Storage | None = None


def get_storage() -> Storage:
    """Return the shared default XDG Storage instance."""
    global _default_storage
    if _default_storage is None:
        _default_storage = Storage()
    return _default_storage
