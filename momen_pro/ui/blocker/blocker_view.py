"""Prayer Guard & Accountability Key surface."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from momen_pro.blocker.adult_shield import AdultShieldEnforcer
from momen_pro.blocker.guardian_client import (
    GuardianApiError,
    GuardianClient,
    can_change_window_minutes,
    can_disable_blocker,
    can_remove_blocked_item,
    normalize_server_url,
    poll_and_apply_approvals,
    set_local_guardian_pin,
    setup_or_rotate_guardian_link,
    sync_guardian_status,
    verify_and_unlock,
)
from momen_pro.blocker.hosts_blocker import HostsBlocker
from momen_pro.blocker.linux_apps import get_installed_blocked_apps
from momen_pro.blocker.schedule import (
    evaluate_blocker_schedule,
    now_epoch_ms,
    remaining_bypass_minutes,
)
from momen_pro.core.storage import Storage, get_storage
from momen_pro.models import (
    DEFAULT_BLOCKED_WEBSITES,
    BlockedApp,
    BlockerConfig,
    BlockedWebsite,
    GuardianActionType,
    GuardianPermissions,
    OnboardingState,
    PendingGuardianRequest,
    PrayerName,
    ScheduleEvaluation,
)
from momen_pro.ui.blocker.adult_shield_card import AdultShieldCard
from momen_pro.ui.blocker.blocked_apps_card import BlockedAppsCard
from momen_pro.ui.blocker.guardian_key_card import GuardianKeyCard
from momen_pro.ui.blocker.night_curfew_card import NightCurfewCard
from momen_pro.ui.blocker.permissions_card import PermissionsSetupCard
from momen_pro.ui.blocker.prayer_window_card import PrayerWindowCard
from momen_pro.ui.blocker.status_banner import GuardStatusBanner
from momen_pro.ui.blocker.website_blocker_card import WebsiteBlockerCard


class BlockerView(Gtk.ScrolledWindow):
    """Full Prayer Guard configuration surface for Linux."""

    def __init__(
        self,
        *,
        storage: Storage | None = None,
        config: BlockerConfig | None = None,
        onboarding: OnboardingState | None = None,
        offered_prayers: Sequence[PrayerName] = (),
        installed_apps: Sequence[BlockedApp] | None = None,
        hosts_blocker: HostsBlocker | None = None,
        adult_shield_enforcer: AdultShieldEnforcer | None = None,
        guardian_client: GuardianClient | None = None,
        on_config_changed: Callable[[BlockerConfig], None] | None = None,
        on_preview_overlay: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.add_css_class("blocker-surface")
        self.set_name("blocker-screen")

        self.storage = storage or get_storage()
        self.config: BlockerConfig = (
            config if config is not None else self.storage.load_blocker_config()
        )
        self.onboarding: OnboardingState = (
            onboarding if onboarding is not None else self.storage.load_onboarding()
        )
        self._offered_prayers: list[PrayerName] = list(offered_prayers)
        self.hosts_blocker = hosts_blocker or HostsBlocker()
        self.adult_shield_enforcer = adult_shield_enforcer or AdultShieldEnforcer()
        self._guardian_client = guardian_client
        self._on_config_changed = on_config_changed
        self._on_preview_overlay = on_preview_overlay
        self._pending_requests: list[PendingGuardianRequest] = []
        self._evaluation: ScheduleEvaluation | None = None

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        clamp.set_tightening_threshold(460)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.body.set_margin_top(20)
        self.body.set_margin_bottom(32)
        self.body.set_margin_start(20)
        self.body.set_margin_end(20)

        # Header
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        kicker = Gtk.Label(label="PRAYER GUARD")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        header.append(kicker)

        title = Gtk.Label(label="Focus & Accountability")
        title.add_css_class("mp-home-greeting")
        title.set_xalign(0.0)
        header.append(title)

        subtitle = Gtk.Label(
            label=(
                "Guard your prayer times by pausing distracting Linux apps & websites "
                "and entrusting overrides to a trusted friend."
            )
        )
        subtitle.add_css_class("mp-muted-caption")
        subtitle.set_xalign(0.0)
        subtitle.set_wrap(True)
        header.append(subtitle)
        self.body.append(header)

        # Status Banner
        self.status_banner = GuardStatusBanner(
            on_toggle_enabled=self.set_enabled,
            on_preview_overlay=on_preview_overlay,
        )
        self.body.append(self.status_banner)

        # Top feedback banner
        self.feedback_banner = Gtk.Label(label="")
        self.feedback_banner.add_css_class("mp-feedback-banner")
        self.feedback_banner.set_xalign(0.0)
        self.feedback_banner.set_wrap(True)
        self.feedback_banner.set_visible(False)
        self.feedback_banner.set_name("blocker-top-feedback")
        self.body.append(self.feedback_banner)

        # Permissions / systemd / hosts elevation card
        self.permissions_card = PermissionsSetupCard(
            hosts_blocker=self.hosts_blocker,
            on_feedback=self._show_feedback,
        )
        self.body.append(self.permissions_card)

        # Prayer window card
        self.prayer_window_card = PrayerWindowCard(
            on_change_window_minutes=self.set_window_minutes,
            on_toggle_block_on_missed=self.set_block_on_missed_prayer,
        )
        self.body.append(self.prayer_window_card)

        # Night Curfew (11 PM -> Fajr) card
        self.night_curfew_card = NightCurfewCard(
            on_toggle_enabled=self.set_night_curfew_enabled,
            on_change_start_time=self.set_night_curfew_start,
            on_toggle_block_browsers=self.set_night_curfew_block_browsers,
        )
        self.body.append(self.night_curfew_card)

        # Irreversible Adult & Anti-VPN Shield card
        self.adult_shield_card = AdultShieldCard(
            on_enable_permanently=self.enable_adult_shield_permanently,
            on_apply_system_shield=self.apply_adult_shield_system,
        )
        self.body.append(self.adult_shield_card)

        # Blocked Linux apps card
        self.blocked_apps_card = BlockedAppsCard(
            installed_apps=installed_apps,
            on_toggle_app=self.toggle_blocked_app,
            on_select_social_presets=self.select_social_presets,
        )
        self.body.append(self.blocked_apps_card)

        # Blocked Websites (/etc/hosts) card
        self.website_blocker_card = WebsiteBlockerCard(
            hosts_blocker=self.hosts_blocker,
            on_add_website=self.add_blocked_website,
            on_toggle_website=self.toggle_blocked_website,
            on_remove_website=self.remove_blocked_website,
            on_select_presets=self.select_website_presets,
            on_toggle_hosts_enabled=self.set_hosts_blocking_enabled,
            on_feedback=self._show_feedback,
        )
        self.body.append(self.website_blocker_card)

        # Guardian Key card
        self.guardian_card = GuardianKeyCard(
            on_update_friend_name=self.update_friend_name,
            on_update_server_url=self.update_server_url,
            on_update_permissions=self.update_guardian_permissions,
            on_toggle_anti_uninstall=self.set_anti_uninstall_enabled,
            on_toggle_require_install=self.set_require_install_approval,
            on_set_local_pin=self.set_local_pin,
            on_setup_or_rotate_link=self.setup_or_rotate_link,
            on_request_approval=self.request_guardian_approval,
            on_check_approvals=self.check_guardian_approvals,
            on_verify_and_unlock=self.verify_and_unlock_action,
            on_feedback=self._show_feedback,
        )
        self.body.append(self.guardian_card)

        clamp.set_child(self.body)
        self.set_child(clamp)

        self.refresh()

    @property
    def evaluation(self) -> ScheduleEvaluation:
        if self._evaluation is None:
            self._evaluation = self._evaluate()
        return self._evaluation

    def _evaluate(self, now: datetime | None = None) -> ScheduleEvaluation:
        return evaluate_blocker_schedule(
            self._offered_prayers,
            window_minutes=self.config.window_minutes,
            block_on_missed_prayer=self.config.block_on_missed_prayer,
            window_config=self.config.prayer_windows,
            night_curfew=self.config.night_curfew,
            coordinates=self.onboarding.coordinates,
            fiqh=self.onboarding.fiqh,
            calculation_method=self.onboarding.calculation_method,
            now=now,
        )

    def _save_and_notify(self) -> None:
        self.storage.save_blocker_config(self.config)
        self.refresh()
        if self._on_config_changed is not None:
            self._on_config_changed(self.config)
        self._sync_status_async()

    def _sync_status_async(self) -> None:
        if not self.config.guardian.profile_id:
            return
        cfg = self.config
        ev = self.evaluation
        client = self._active_client()
        if self._guardian_client is not None:
            try:
                sync_guardian_status(cfg, ev, client=client)
            except GuardianApiError:
                pass
            return

        def _worker() -> None:
            try:
                sync_guardian_status(cfg, ev, client=client)
            except GuardianApiError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _show_feedback(self, ok: bool, message: str) -> None:
        self.feedback_banner.set_text(message)
        self.feedback_banner.remove_css_class("mp-feedback-success")
        self.feedback_banner.remove_css_class("mp-feedback-error")
        self.feedback_banner.add_css_class(
            "mp-feedback-success" if ok else "mp-feedback-error"
        )
        self.feedback_banner.set_visible(True)

    def refresh(
        self,
        *,
        config: BlockerConfig | None = None,
        onboarding: OnboardingState | None = None,
        offered_prayers: Sequence[PrayerName] | None = None,
        now: datetime | None = None,
    ) -> None:
        if config is not None:
            self.config = config
        if onboarding is not None:
            self.onboarding = onboarding
        if offered_prayers is not None:
            self._offered_prayers = list(offered_prayers)

        ev = self._evaluate(now=now)
        self._evaluation = ev
        bypass_min = remaining_bypass_minutes(
            self.config.guardian.temporary_bypass_until_ms
        )
        install_min = remaining_bypass_minutes(
            self.config.guardian.install_approved_until_ms
        )
        sites_count = sum(1 for w in self.config.blocked_websites if w.enabled)

        self.status_banner.update(
            enabled=self.config.enabled,
            active_window=ev.active_window,
            is_locked_for_day=ev.is_locked_for_day,
            missed_prayer_labels=ev.missed_prayer_labels,
            blocked_apps_count=len(self.config.blocked_apps),
            blocked_sites_count=sites_count,
            temporary_bypass_remaining_min=bypass_min,
            install_pass_remaining_min=install_min,
            anti_uninstall_enabled=self.config.anti_uninstall_enabled,
            curfew_active=ev.curfew_active,
            curfew_remaining_minutes=ev.curfew_remaining_minutes,
            curfew_end_label=ev.curfew_end_label,
            curfew_enabled=self.config.night_curfew.enabled,
            adult_shield_locked=self.config.adult_shield.locked,
        )
        self.prayer_window_card.update(
            window_minutes=self.config.window_minutes,
            block_on_missed_prayer=self.config.block_on_missed_prayer,
            daily_windows=ev.daily_windows,
            missed_prayers=ev.missed_prayers,
            missed_prayer_labels=ev.missed_prayer_labels,
        )
        self.night_curfew_card.update(
            night_curfew=self.config.night_curfew,
            curfew_active=ev.curfew_active,
            curfew_remaining_minutes=ev.curfew_remaining_minutes,
            curfew_end_label=ev.curfew_end_label,
        )
        self.adult_shield_card.update(adult_shield=self.config.adult_shield)
        self.blocked_apps_card.update(self.config.blocked_apps)
        self.website_blocker_card.update(
            self.config.blocked_websites,
            hosts_blocking_enabled=self.config.hosts_blocking_enabled,
        )
        self.guardian_card.update(
            guardian=self.config.guardian,
            anti_uninstall_enabled=self.config.anti_uninstall_enabled,
            require_install_approval=self.config.require_install_approval,
            pending_requests=self._pending_requests,
        )

    # -- Mutations ------------------------------------------------------------

    def set_enabled(self, enabled: bool) -> bool:
        if not enabled:
            allowed, err = can_disable_blocker(self.config, self.evaluation)
            if not allowed:
                self._show_feedback(False, err or "Cannot disable Prayer Guard right now.")
                self.refresh()
                return False
        self.config.enabled = bool(enabled)
        self._save_and_notify()
        self._show_feedback(
            True,
            "Prayer Guard enabled." if self.config.enabled else "Prayer Guard paused.",
        )
        return True

    def set_window_minutes(self, minutes: int) -> bool:
        allowed, err = can_change_window_minutes(self.config, self.evaluation)
        if not allowed:
            self._show_feedback(False, err or "Cannot change window duration right now.")
            return False
        clamped = max(1, min(240, int(minutes)))
        self.config.window_minutes = clamped
        self.config.prayer_windows.window_minutes = clamped
        self._save_and_notify()
        return True

    def set_block_on_missed_prayer(self, enabled: bool) -> bool:
        if not enabled and self.evaluation.is_locked_for_day:
            allowed, err = can_disable_blocker(self.config, self.evaluation)
            if not allowed:
                self._show_feedback(False, err or "Whole-day lock is active.")
                self.refresh()
                return False
        self.config.block_on_missed_prayer = bool(enabled)
        self.config.prayer_windows.block_on_missed_prayer = bool(enabled)
        self._save_and_notify()
        return True

    def set_night_curfew_enabled(self, enabled: bool) -> bool:
        if not enabled and self.evaluation.curfew_active:
            allowed, err = can_disable_blocker(self.config, self.evaluation)
            if not allowed:
                self._show_feedback(False, err or "Night Curfew is currently active.")
                self.refresh()
                return False
        self.config.night_curfew.enabled = bool(enabled)
        if enabled and not self.config.enabled:
            self.config.enabled = True
        self._save_and_notify()
        self._show_feedback(
            True,
            "Night Curfew armed (browsers locked until Fajr)."
            if self.config.night_curfew.enabled
            else "Night Curfew paused.",
        )
        return True

    def set_night_curfew_start(self, hour: int, minute: int) -> None:
        self.config.night_curfew.start_hour = max(0, min(23, int(hour)))
        self.config.night_curfew.start_minute = max(0, min(59, int(minute)))
        self._save_and_notify()

    def set_night_curfew_block_browsers(self, enabled: bool) -> None:
        self.config.night_curfew.block_browsers = bool(enabled)
        self._save_and_notify()

    def enable_adult_shield_permanently(self) -> bool:
        """Irreversibly lock Adult Content & Anti-VPN Shield and apply OS enforcement."""
        if not self.config.adult_shield.locked:
            self.config.adult_shield.locked = True
            self.config.adult_shield.locked_at_ms = now_epoch_ms()
        if not self.config.enabled:
            self.config.enabled = True
        self._save_and_notify()
        return self.apply_adult_shield_system()

    def apply_adult_shield_system(self) -> bool:
        res = self.adult_shield_enforcer.apply_system_shield(self.config.adult_shield)
        self.refresh()
        if res.success:
            self._show_feedback(
                True,
                "Adult & Anti-VPN Shield permanently locked and applied system-wide.",
            )
            return True
        self._show_feedback(
            False,
            f"Shield locked in Momen Pro, but OS rules need root: {res.error}",
        )
        return False

    def toggle_blocked_app(self, app: BlockedApp) -> bool:
        exists = any(a.app_id == app.app_id for a in self.config.blocked_apps)
        if exists:
            allowed, err = can_remove_blocked_item(self.config, self.evaluation)
            if not allowed:
                self._show_feedback(False, err or "Cannot remove app during active lock.")
                return False
            self.config.blocked_apps = [
                a for a in self.config.blocked_apps if a.app_id != app.app_id
            ]
        else:
            self.config.blocked_apps.append(app)
        self._save_and_notify()
        return True

    def select_social_presets(self) -> None:
        apps = (
            self.blocked_apps_card.installed_apps
            or get_installed_blocked_apps()
        )
        existing_ids = {a.app_id for a in self.config.blocked_apps}
        added = 0
        for app in apps:
            if app.is_social_hint and app.app_id not in existing_ids:
                self.config.blocked_apps.append(app)
                existing_ids.add(app.app_id)
                added += 1
        self._save_and_notify()
        self._show_feedback(
            True,
            f"Added {added} social app(s) to Prayer Guard."
            if added
            else "All detected social apps are already selected.",
        )

    def add_blocked_website(self, website: BlockedWebsite) -> None:
        if any(w.domain == website.domain for w in self.config.blocked_websites):
            self._show_feedback(False, f"{website.domain} is already in your list.")
            return
        self.config.blocked_websites.append(website)
        self._save_and_notify()
        self._show_feedback(True, f"Added {website.domain} to blocked websites.")

    def toggle_blocked_website(self, domain: str) -> bool:
        target = next(
            (w for w in self.config.blocked_websites if w.domain == domain), None
        )
        if target is None:
            return False
        if target.enabled:
            allowed, err = can_remove_blocked_item(self.config, self.evaluation)
            if not allowed:
                self._show_feedback(False, err or "Cannot pause website during active lock.")
                return False
        target.enabled = not target.enabled
        self._save_and_notify()
        return True

    def remove_blocked_website(self, domain: str) -> bool:
        allowed, err = can_remove_blocked_item(self.config, self.evaluation)
        if not allowed:
            self._show_feedback(False, err or "Cannot remove website during active lock.")
            return False
        self.config.blocked_websites = [
            w for w in self.config.blocked_websites if w.domain != domain
        ]
        self._save_and_notify()
        return True

    def select_website_presets(self) -> None:
        existing = {w.domain for w in self.config.blocked_websites}
        added = 0
        for site in DEFAULT_BLOCKED_WEBSITES:
            if site.domain not in existing:
                self.config.blocked_websites.append(
                    BlockedWebsite(
                        domain=site.domain,
                        label=site.label,
                        enabled=True,
                        include_subdomains=site.include_subdomains,
                    )
                )
                existing.add(site.domain)
                added += 1
        self._save_and_notify()
        self._show_feedback(
            True,
            f"Added {added} social website preset(s)."
            if added
            else "All social website presets are already added.",
        )

    def set_hosts_blocking_enabled(self, enabled: bool) -> None:
        self.config.hosts_blocking_enabled = bool(enabled)
        self._save_and_notify()

    def update_friend_name(self, name: str) -> None:
        self.config.guardian.friend_name = name
        self.storage.save_blocker_config(self.config)

    def update_server_url(self, url: str) -> None:
        self.config.guardian.server_url = url
        self.storage.save_blocker_config(self.config)

    def update_guardian_permissions(self, perms: GuardianPermissions) -> None:
        self.config.guardian.permissions = perms
        self._save_and_notify()

    def set_anti_uninstall_enabled(self, enabled: bool) -> bool:
        if not enabled and self.config.anti_uninstall_enabled and self.config.guardian.secret_key_hash:
            self._show_feedback(
                False,
                "Use 'Uninstall' verification with your Friend Key or PIN to disable tamper lock.",
            )
            self.refresh()
            return False
        self.config.anti_uninstall_enabled = bool(enabled)
        self._save_and_notify()
        return True

    def set_require_install_approval(self, enabled: bool) -> None:
        self.config.require_install_approval = bool(enabled)
        self._save_and_notify()

    def set_local_pin(self, pin: str) -> None:
        set_local_guardian_pin(self.config.guardian, pin)
        self._save_and_notify()
        self._show_feedback(True, "Offline Guardian PIN SHA-256 hash saved.")

    def _active_client(self) -> GuardianClient:
        if self._guardian_client is not None:
            return self._guardian_client
        return GuardianClient(normalize_server_url(self.config.guardian.server_url))

    def setup_or_rotate_link(self) -> str | None:
        client = self._active_client()
        try:
            url = setup_or_rotate_guardian_link(
                self.config,
                user_name=self.onboarding.user_name or "Momen User",
                friend_name=self.config.guardian.friend_name or "Accountability Friend",
                client=client,
            )
            self._save_and_notify()
            self._show_feedback(True, f"Friend Accountability Link ready: {url}")
            return url
        except GuardianApiError as exc:
            self._show_feedback(False, exc.message)
            return None

    def request_guardian_approval(
        self,
        action: GuardianActionType,
        reason_or_app: str,
        duration_minutes: int,
    ) -> None:
        profile_id = self.config.guardian.profile_id
        if not profile_id:
            self._show_feedback(False, "Generate a Friend Accountability Link first.")
            return
        client = self._active_client()

        def _worker() -> None:
            try:
                req = client.create_request(
                    profile_id=profile_id,
                    action_type=action,
                    app_name=reason_or_app if action == GuardianActionType.INSTALL_APP else None,
                    reason=reason_or_app if action != GuardianActionType.INSTALL_APP else None,
                    duration_minutes=duration_minutes
                    if action == GuardianActionType.EMERGENCY_BYPASS
                    else 15,
                )

                def _ok() -> bool:
                    self._pending_requests.insert(0, req)
                    self.refresh()
                    self._show_feedback(True, "Approval request sent to your friend's portal.")
                    return False

                GLib.idle_add(_ok)
            except GuardianApiError as exc:
                msg = exc.message
                GLib.idle_add(lambda: (self._show_feedback(False, msg), False)[1])

        if self._guardian_client is not None:
            # Synchronous path for injected mock client in unit tests
            try:
                req = client.create_request(
                    profile_id=profile_id,
                    action_type=action,
                    app_name=reason_or_app if action == GuardianActionType.INSTALL_APP else None,
                    reason=reason_or_app if action != GuardianActionType.INSTALL_APP else None,
                    duration_minutes=duration_minutes
                    if action == GuardianActionType.EMERGENCY_BYPASS
                    else 15,
                )
                self._pending_requests.insert(0, req)
                self.refresh()
                self._show_feedback(True, "Approval request sent to your friend's portal.")
            except GuardianApiError as exc:
                self._show_feedback(False, exc.message)
        else:
            threading.Thread(target=_worker, daemon=True).start()

    def check_guardian_approvals(self) -> None:
        profile_id = self.config.guardian.profile_id
        if not profile_id:
            self._show_feedback(False, "Generate a Friend Accountability Link first.")
            return
        client = self._active_client()

        def _apply_result(approvals, requests) -> None:
            self._pending_requests = [r for r in requests if r.status == "pending"]
            if approvals:
                self.storage.save_blocker_config(self.config)
                self.refresh()
                if self._on_config_changed is not None:
                    self._on_config_changed(self.config)
                self._show_feedback(
                    True,
                    f"Applied {len(approvals)} friend approval(s) from Guardian portal.",
                )
            else:
                self.refresh()
                self._show_feedback(True, "Synced with Guardian portal — no new approvals yet.")

        if self._guardian_client is not None:
            try:
                approvals, requests = poll_and_apply_approvals(self.config, client=client)
                _apply_result(approvals, requests)
            except GuardianApiError as exc:
                self._show_feedback(False, exc.message)
            return

        def _worker() -> None:
            try:
                approvals, requests = poll_and_apply_approvals(self.config, client=client)
                GLib.idle_add(lambda: (_apply_result(approvals, requests), False)[1])
            except GuardianApiError as exc:
                msg = exc.message
                GLib.idle_add(lambda: (self._show_feedback(False, msg), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    def verify_and_unlock_action(
        self,
        action: GuardianActionType,
        code_or_key: str,
        duration_minutes: int,
    ) -> bool:
        ok, msg = verify_and_unlock(
            self.config,
            code_or_key,
            action=action,
            duration_minutes=duration_minutes,
            client=self._guardian_client,
        )
        if ok:
            self._save_and_notify()
        self._show_feedback(ok, msg)
        return ok
