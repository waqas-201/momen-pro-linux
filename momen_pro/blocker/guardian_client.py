"""Guardian accountability HTTP client and local PIN/lock state helpers.

Ports ``src/blocker/guardianApi.ts`` and the Guardian lock/unlock flows from
``src/blocker/BlockerContext.tsx`` using Python's standard library ``urllib``.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Sequence

from momen_pro.blocker.schedule import (
    hash_guardian_secret,
    now_epoch_ms,
    verify_guardian_pin,
)
from momen_pro.models import (
    DEFAULT_GUARDIAN_SERVER_URL,
    BlockerConfig,
    GuardianActionType,
    GuardianPermissions,
    GuardianState,
    PendingGuardianRequest,
    ScheduleEvaluation,
)


class GuardianApiError(RuntimeError):
    """Raised when a Guardian server request fails or returns an error status."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def normalize_server_url(url: str) -> str:
    """Normalize a Guardian server URL, defaulting to the hosted Guardian service."""
    trimmed = (url or "").strip().rstrip("/")
    if not trimmed:
        return DEFAULT_GUARDIAN_SERVER_URL
    if re.match(r"^https?://", trimmed, re.IGNORECASE):
        return trimmed
    return f"http://{trimmed}"


@dataclass
class RegisterProfileResponse:
    profile_id: str
    friend_token: str
    friend_path: str
    secret_key_hash: str
    permissions: GuardianPermissions


@dataclass
class PollApprovalGrant:
    id: str
    request_id: str | None
    action: GuardianActionType
    app_name: str | None
    duration_minutes: int
    created_at_ms: int
    expires_at_ms: int


@dataclass
class PollResponse:
    profile_id: str
    approvals: list[PollApprovalGrant]
    requests: list[PendingGuardianRequest]


@dataclass
class VerifyResponse:
    valid: bool
    action: str
    method: str | None = None
    expires_at_ms: int | None = None


def _permissions_to_api(perms: GuardianPermissions) -> dict[str, bool]:
    return {
        "allowUninstallApproval": perms.allow_uninstall_approval,
        "allowEmergencyBypass": perms.allow_emergency_bypass,
        "allowAppInstallApproval": perms.allow_app_install_approval,
        "canViewMissedPrayers": perms.can_view_missed_prayers,
    }


def _permissions_from_api(data: dict[str, Any] | None) -> GuardianPermissions:
    if not isinstance(data, dict):
        return GuardianPermissions()
    return GuardianPermissions(
        allow_uninstall_approval=bool(data.get("allowUninstallApproval", True)),
        allow_emergency_bypass=bool(data.get("allowEmergencyBypass", True)),
        allow_app_install_approval=bool(data.get("allowAppInstallApproval", True)),
        can_view_missed_prayers=bool(data.get("canViewMissedPrayers", True)),
    )


def _request_from_api(data: dict[str, Any]) -> PendingGuardianRequest:
    return PendingGuardianRequest(
        id=str(data.get("id", "")),
        type=GuardianActionType(str(data.get("type", "emergency_bypass"))),
        status=str(data.get("status", "pending")),
        created_at_ms=int(data.get("createdAtMs", 0) or 0),
        app_name=data.get("appName"),
        reason=data.get("reason"),
        duration_minutes=(
            int(data["durationMinutes"])
            if data.get("durationMinutes") is not None
            else None
        ),
    )


class GuardianClient:
    """Synchronous HTTP client for the Momen Pro Guardian accountability server."""

    def __init__(
        self,
        server_url: str = DEFAULT_GUARDIAN_SERVER_URL,
        *,
        timeout: float = 7.0,
        transport: Callable[[str, str, dict[str, Any] | None, float], tuple[int, dict[str, Any]]] | None = None,
    ) -> None:
        self.server_url = normalize_server_url(server_url)
        self.timeout = float(timeout)
        self._transport = transport

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.server_url}{path}"
        if self._transport is not None:
            status, data = self._transport(method, url, payload, self.timeout)
            if status >= 400:
                err_msg = (
                    data.get("error")
                    or data.get("message")
                    or f"Guardian server responded with {status}"
                )
                raise GuardianApiError(str(err_msg), status=status)
            return data

        body_bytes: bytes | None = None
        headers = {
            "Accept": "application/json",
            "User-Agent": "MomenProLinux/1.0",
        }
        if payload is not None:
            body_bytes = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers=headers,
            method=method.upper(),
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            raw_err = ""
            try:
                raw_err = exc.read().decode("utf-8")
            except Exception:
                pass
            parsed_err: dict[str, Any] = {}
            if raw_err.strip():
                try:
                    parsed_err = json.loads(raw_err)
                except ValueError:
                    parsed_err = {}
            msg = (
                parsed_err.get("error")
                or parsed_err.get("message")
                or f"Guardian server responded with {exc.code}"
            )
            raise GuardianApiError(str(msg), status=exc.code) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GuardianApiError(f"Could not reach Guardian server: {exc}") from exc

    def register_profile(
        self,
        *,
        user_name: str = "Momen User",
        friend_name: str = "Accountability Friend",
        permissions: GuardianPermissions | None = None,
        profile_id: str | None = None,
    ) -> RegisterProfileResponse:
        perms = permissions or GuardianPermissions()
        payload: dict[str, Any] = {
            "userName": user_name,
            "friendName": friend_name,
            "permissions": _permissions_to_api(perms),
        }
        if profile_id:
            payload["profileId"] = profile_id
        data = self._request_json("POST", "/api/guardian/register", payload)
        return RegisterProfileResponse(
            profile_id=str(data["profileId"]),
            friend_token=str(data["friendToken"]),
            friend_path=str(data["friendPath"]),
            secret_key_hash=str(data["secretKeyHash"]),
            permissions=_permissions_from_api(data.get("permissions")),
        )

    def rotate_profile(
        self,
        profile_id: str,
        *,
        user_name: str | None = None,
        friend_name: str | None = None,
        permissions: GuardianPermissions | None = None,
    ) -> RegisterProfileResponse:
        payload: dict[str, Any] = {"profileId": profile_id}
        if user_name is not None:
            payload["userName"] = user_name
        if friend_name is not None:
            payload["friendName"] = friend_name
        if permissions is not None:
            payload["permissions"] = _permissions_to_api(permissions)
        data = self._request_json("POST", "/api/guardian/rotate", payload)
        return RegisterProfileResponse(
            profile_id=str(data["profileId"]),
            friend_token=str(data["friendToken"]),
            friend_path=str(data["friendPath"]),
            secret_key_hash=str(data["secretKeyHash"]),
            permissions=_permissions_from_api(data.get("permissions")),
        )

    def sync_status(
        self,
        *,
        profile_id: str,
        enabled: bool,
        blocked_apps_count: int,
        missed_prayers_today: Sequence[str],
        is_locked_for_day: bool,
        anti_uninstall_locked: bool,
        require_install_approval: bool,
        night_curfew_enabled: bool | None = None,
        adult_shield_locked: bool | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "profileId": profile_id,
            "enabled": bool(enabled),
            "blockedAppsCount": int(blocked_apps_count),
            "missedPrayersToday": list(missed_prayers_today),
            "isLockedForDay": bool(is_locked_for_day),
            "antiUninstallLocked": bool(anti_uninstall_locked),
            "requireInstallApproval": bool(require_install_approval),
        }
        if night_curfew_enabled is not None:
            payload["nightCurfewEnabled"] = bool(night_curfew_enabled)
        if adult_shield_locked is not None:
            payload["adultShieldLocked"] = bool(adult_shield_locked)
        return self._request_json("POST", "/api/guardian/status", payload)

    def create_request(
        self,
        *,
        profile_id: str,
        action_type: GuardianActionType,
        app_name: str | None = None,
        reason: str | None = None,
        duration_minutes: int | None = None,
    ) -> PendingGuardianRequest:
        payload: dict[str, Any] = {
            "profileId": profile_id,
            "type": action_type.value,
        }
        if app_name is not None:
            payload["appName"] = app_name
        if reason is not None:
            payload["reason"] = reason
        if duration_minutes is not None:
            payload["durationMinutes"] = int(duration_minutes)
        data = self._request_json("POST", "/api/guardian/request", payload)
        return _request_from_api(data["request"])

    def poll_approvals(
        self,
        profile_id: str,
        ack_ids: Sequence[str] = (),
    ) -> PollResponse:
        encoded_id = urllib.parse.quote(profile_id, safe="")
        query = ""
        cleaned_ack = [item for item in ack_ids if item]
        if cleaned_ack:
            query = "?ack=" + urllib.parse.quote(",".join(cleaned_ack), safe="")
        data = self._request_json("GET", f"/api/guardian/poll/{encoded_id}{query}")
        approvals = [
            PollApprovalGrant(
                id=str(item["id"]),
                request_id=item.get("requestId"),
                action=GuardianActionType(str(item["action"])),
                app_name=item.get("appName"),
                duration_minutes=int(item.get("durationMinutes", 15)),
                created_at_ms=int(item.get("createdAtMs", 0)),
                expires_at_ms=int(item.get("expiresAtMs", 0)),
            )
            for item in data.get("approvals", [])
            if isinstance(item, dict)
        ]
        requests = [
            _request_from_api(item)
            for item in data.get("requests", [])
            if isinstance(item, dict)
        ]
        return PollResponse(
            profile_id=str(data.get("profileId", profile_id)),
            approvals=approvals,
            requests=requests,
        )

    def ack_approvals(self, profile_id: str, approval_ids: Sequence[str]) -> list[str]:
        ids = [item for item in approval_ids if item]
        if not ids:
            return []
        data = self._request_json(
            "POST",
            "/api/guardian/ack",
            {"profileId": profile_id, "approvalIds": ids},
        )
        return [str(item) for item in data.get("consumedIds", [])]

    def verify_key_or_code(
        self,
        *,
        profile_id: str,
        action: GuardianActionType | str = "verify_key",
        secret_key: str | None = None,
        approval_code: str | None = None,
    ) -> VerifyResponse:
        action_str = (
            action.value if isinstance(action, GuardianActionType) else str(action)
        )
        payload: dict[str, Any] = {
            "profileId": profile_id,
            "action": action_str,
        }
        if secret_key is not None:
            payload["secretKey"] = secret_key
        if approval_code is not None:
            payload["approvalCode"] = approval_code
        data = self._request_json("POST", "/api/guardian/verify", payload)
        return VerifyResponse(
            valid=bool(data.get("valid", False)),
            action=str(data.get("action", action_str)),
            method=data.get("method"),
            expires_at_ms=data.get("expiresAtMs"),
        )


# ---------------------------------------------------------------------------
# Local Guardian PIN / Lock State & Offline Verification Helpers
# ---------------------------------------------------------------------------


def set_local_guardian_pin(guardian: GuardianState, pin: str) -> GuardianState:
    """Hash *pin* via SHA-256 and store only the hash on *guardian*."""
    cleaned = pin.strip()
    if not cleaned:
        raise ValueError("Guardian PIN cannot be empty")
    guardian.secret_key_hash = hash_guardian_secret(cleaned)
    return guardian


def verify_local_guardian_pin(guardian: GuardianState, pin: str) -> bool:
    """Verify *pin* offline against *guardian.secret_key_hash*."""
    return verify_guardian_pin(pin, guardian.secret_key_hash)


def has_guardian_lock(guardian: GuardianState) -> bool:
    """Return True if a Guardian PIN or server profile key is configured."""
    return bool(guardian.secret_key_hash)


def apply_approval_grant(
    config: BlockerConfig,
    action: GuardianActionType,
    expires_at_ms: int,
) -> None:
    """Apply a verified Guardian grant to *config* in place."""
    if action == GuardianActionType.EMERGENCY_BYPASS:
        config.guardian.temporary_bypass_until_ms = max(
            int(config.guardian.temporary_bypass_until_ms),
            int(expires_at_ms),
        )
    elif action == GuardianActionType.INSTALL_APP:
        config.guardian.install_approved_until_ms = max(
            int(config.guardian.install_approved_until_ms),
            int(expires_at_ms),
        )
    elif action == GuardianActionType.UNINSTALL_APP:
        config.anti_uninstall_enabled = False


def verify_and_unlock(
    config: BlockerConfig,
    code_or_key: str,
    *,
    action: GuardianActionType = GuardianActionType.EMERGENCY_BYPASS,
    duration_minutes: int = 15,
    client: GuardianClient | None = None,
    now_ms: int | None = None,
) -> tuple[bool, str]:
    """Verify a Friend Secret Key, local PIN, or one-time approval code.

    Mirrors ``BlockerContext.verifyAndUnlock``: verifies against the Guardian server
    when a ``profile_id`` is registered and falls back to offline SHA-256 hash
    verification when unreachable.
    """
    normalized = (code_or_key or "").strip().upper()
    if not normalized:
        return False, "Enter the Friend Secret Key, Guardian PIN, or approval code."

    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    matches_local = verify_guardian_pin(code_or_key, config.guardian.secret_key_hash)

    verified = False
    expires_at_ms = current_ms + max(1, min(240, round(duration_minutes))) * 60_000

    profile_id = config.guardian.profile_id
    if profile_id:
        active_client = client or GuardianClient(config.guardian.server_url)
        try:
            is_secret_key = matches_local or normalized.startswith("MP-")
            res = active_client.verify_key_or_code(
                profile_id=profile_id,
                action=action,
                secret_key=normalized if is_secret_key else None,
                approval_code=None if is_secret_key else normalized,
            )
            verified = bool(res.valid)
            if res.expires_at_ms:
                expires_at_ms = int(res.expires_at_ms)
        except GuardianApiError:
            verified = matches_local
    else:
        verified = matches_local

    if not verified:
        return False, "Invalid or expired Friend Secret Key, PIN, or approval code."

    apply_approval_grant(config, action, expires_at_ms)
    return True, "Guardian verification succeeded."


def setup_or_rotate_guardian_link(
    config: BlockerConfig,
    *,
    user_name: str = "Momen User",
    friend_name: str = "Accountability Friend",
    client: GuardianClient | None = None,
) -> str:
    """Register or rotate a Guardian link on the server and update *config.guardian*."""
    if client is not None:
        active_client = client
        server_url = active_client.server_url
    else:
        server_url = normalize_server_url(config.guardian.server_url)
        active_client = GuardianClient(server_url)
    safe_friend = friend_name.strip() or "Accountability Friend"
    safe_user = user_name.strip() or "Momen User"

    if config.guardian.profile_id:
        try:
            res = active_client.rotate_profile(
                config.guardian.profile_id,
                user_name=safe_user,
                friend_name=safe_friend,
                permissions=config.guardian.permissions,
            )
        except GuardianApiError as exc:
            if exc.status != 404:
                raise
            res = active_client.register_profile(
                user_name=safe_user,
                friend_name=safe_friend,
                permissions=config.guardian.permissions,
            )
    else:
        res = active_client.register_profile(
            user_name=safe_user,
            friend_name=safe_friend,
            permissions=config.guardian.permissions,
        )

    config.guardian.server_url = server_url
    config.guardian.profile_id = res.profile_id
    config.guardian.friend_name = safe_friend
    config.guardian.secret_key_hash = res.secret_key_hash
    config.guardian.permissions = res.permissions
    config.guardian.last_share_path = res.friend_path
    return f"{server_url}{res.friend_path}"


def sync_guardian_status(
    config: BlockerConfig,
    evaluation: ScheduleEvaluation,
    *,
    client: GuardianClient | None = None,
) -> dict[str, Any] | None:
    """Push current Prayer Guard lock status to the Guardian server when linked."""
    profile_id = config.guardian.profile_id
    if not profile_id:
        return None
    active_client = client or GuardianClient(config.guardian.server_url)
    return active_client.sync_status(
        profile_id=profile_id,
        enabled=config.enabled,
        blocked_apps_count=len(config.blocked_apps),
        missed_prayers_today=[p.value for p in evaluation.missed_prayers],
        is_locked_for_day=evaluation.is_locked_for_day,
        anti_uninstall_locked=config.anti_uninstall_enabled,
        require_install_approval=config.require_install_approval,
        night_curfew_enabled=config.night_curfew.enabled,
        adult_shield_locked=config.adult_shield.locked,
    )


def poll_and_apply_approvals(
    config: BlockerConfig,
    *,
    client: GuardianClient | None = None,
) -> tuple[list[PollApprovalGrant], list[PendingGuardianRequest]]:
    """Poll the Guardian server for friend approvals, apply them, and acknowledge."""
    profile_id = config.guardian.profile_id
    if not profile_id:
        return [], []
    active_client = client or GuardianClient(config.guardian.server_url)
    poll = active_client.poll_approvals(profile_id)
    if poll.approvals:
        for grant in poll.approvals:
            apply_approval_grant(config, grant.action, grant.expires_at_ms)
        active_client.ack_approvals(profile_id, [g.id for g in poll.approvals])
    return poll.approvals, poll.requests


def can_disable_blocker(
    config: BlockerConfig,
    evaluation: ScheduleEvaluation,
    *,
    now_ms: int | None = None,
) -> tuple[bool, str | None]:
    """Check whether Prayer Guard may be turned off under current Guardian lock rules."""
    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    has_bypass = config.guardian.temporary_bypass_until_ms > current_ms
    has_prayer_or_day_lock = bool(
        evaluation.active_window or evaluation.is_locked_for_day or evaluation.curfew_active
    )
    if (
        config.enabled
        and has_guardian_lock(config.guardian)
        and (has_prayer_or_day_lock or config.anti_uninstall_enabled)
        and not has_bypass
    ):
        return (
            False,
            "Prayer Guard cannot be disabled while a lock is active. Verify your Guardian PIN or Emergency Bypass first.",
        )
    return True, None


def can_remove_blocked_item(
    config: BlockerConfig,
    evaluation: ScheduleEvaluation,
    *,
    now_ms: int | None = None,
) -> tuple[bool, str | None]:
    """Check whether a blocked app or domain may be removed while locks are active."""
    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    has_bypass = config.guardian.temporary_bypass_until_ms > current_ms
    has_prayer_or_day_lock = bool(
        evaluation.active_window or evaluation.is_locked_for_day or evaluation.curfew_active
    )
    if (
        config.enabled
        and has_guardian_lock(config.guardian)
        and has_prayer_or_day_lock
        and not has_bypass
    ):
        return (
            False,
            "Cannot remove blocked apps or websites while a prayer window or whole-day lock is active without Guardian verification.",
        )
    return True, None


def can_change_window_minutes(
    config: BlockerConfig,
    evaluation: ScheduleEvaluation,
    *,
    now_ms: int | None = None,
) -> tuple[bool, str | None]:
    """Check whether window_minutes may be changed while a lock is active."""
    current_ms = now_epoch_ms() if now_ms is None else int(now_ms)
    has_bypass = config.guardian.temporary_bypass_until_ms > current_ms
    has_prayer_or_day_lock = bool(
        evaluation.active_window or evaluation.is_locked_for_day or evaluation.curfew_active
    )
    if (
        config.enabled
        and has_guardian_lock(config.guardian)
        and has_prayer_or_day_lock
        and not has_bypass
    ):
        return (
            False,
            "Prayer window duration cannot be changed during an active lock without Guardian verification.",
        )
    return True, None
