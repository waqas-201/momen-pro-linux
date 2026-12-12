"""Guardian Accountability Key & Friend Link configuration card."""

from __future__ import annotations

from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, Gtk

from momen_pro.blocker.guardian_client import normalize_server_url
from momen_pro.models import (
    DEFAULT_GUARDIAN_SERVER_URL,
    GuardianActionType,
    GuardianPermissions,
    GuardianState,
    PendingGuardianRequest,
)

_ACTION_OPTIONS: tuple[tuple[GuardianActionType, str], ...] = (
    (GuardianActionType.EMERGENCY_BYPASS, "Bypass"),
    (GuardianActionType.INSTALL_APP, "Install App"),
    (GuardianActionType.UNINSTALL_APP, "Uninstall"),
)


class GuardianKeyCard(Gtk.Box):
    """Accountability Friend portal, local PIN hash lock, and unlock verification."""

    def __init__(
        self,
        *,
        on_update_friend_name: Callable[[str], None] | None = None,
        on_update_server_url: Callable[[str], None] | None = None,
        on_update_permissions: Callable[[GuardianPermissions], None] | None = None,
        on_toggle_anti_uninstall: Callable[[bool], None] | None = None,
        on_toggle_require_install: Callable[[bool], None] | None = None,
        on_set_local_pin: Callable[[str], None] | None = None,
        on_setup_or_rotate_link: Callable[[], str | None] | None = None,
        on_request_approval: Callable[[GuardianActionType, str, int], None] | None = None,
        on_check_approvals: Callable[[], None] | None = None,
        on_verify_and_unlock: Callable[[GuardianActionType, str, int], bool] | None = None,
        on_feedback: Callable[[bool, str], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("dark-card")
        self.set_name("guardian-key-card")

        self._on_update_friend_name = on_update_friend_name
        self._on_update_server_url = on_update_server_url
        self._on_update_permissions = on_update_permissions
        self._on_toggle_anti_uninstall = on_toggle_anti_uninstall
        self._on_toggle_require_install = on_toggle_require_install
        self._on_set_local_pin = on_set_local_pin
        self._on_setup_or_rotate_link = on_setup_or_rotate_link
        self._on_request_approval = on_request_approval
        self._on_check_approvals = on_check_approvals
        self._on_verify_and_unlock = on_verify_and_unlock
        self._on_feedback = on_feedback

        self._guardian = GuardianState()
        self._selected_action = GuardianActionType.EMERGENCY_BYPASS
        self._bypass_minutes = 15
        self._updating = False

        # Header
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        kicker = Gtk.Label(label="ACCOUNTABILITY KEY & FRIEND LINK")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        kicker.set_hexpand(True)
        header_row.append(kicker)

        self.server_toggle_btn = Gtk.ToggleButton(label="Server URL")
        self.server_toggle_btn.add_css_class("mp-outline-pill-btn")
        self.server_toggle_btn.set_name("toggle-server-config")
        self.server_toggle_btn.connect("toggled", self._on_server_toggle)
        header_row.append(self.server_toggle_btn)
        self.append(header_row)

        subtitle = Gtk.Label(
            label=(
                "Your trusted friend holds the secret key on their web link (or set an "
                "offline Guardian PIN). Only a one-way SHA-256 hash is stored locally."
            )
        )
        subtitle.add_css_class("mp-muted-caption")
        subtitle.set_xalign(0.0)
        subtitle.set_wrap(True)
        self.append(subtitle)

        # Server URL box (hidden until toggled)
        self.server_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.server_box.set_visible(False)
        srv_lbl = Gtk.Label(label="Guardian Server URL")
        srv_lbl.add_css_class("mp-card-title")
        srv_lbl.set_xalign(0.0)
        self.server_box.append(srv_lbl)
        self.server_entry = Gtk.Entry()
        self.server_entry.set_placeholder_text(DEFAULT_GUARDIAN_SERVER_URL)
        self.server_entry.set_name("guardian-server-url-input")
        self.server_entry.connect("changed", self._on_server_changed)
        self.server_box.append(self.server_entry)
        self.append(self.server_box)

        # Friend Name input
        friend_lbl = Gtk.Label(label="Accountability Friend Name")
        friend_lbl.add_css_class("mp-card-title")
        friend_lbl.set_xalign(0.0)
        self.append(friend_lbl)

        self.friend_entry = Gtk.Entry()
        self.friend_entry.set_placeholder_text("e.g. Bilal, Sister Sarah, Abu Bakr")
        self.friend_entry.set_name("guardian-friend-name-input")
        self.friend_entry.connect("changed", self._on_friend_changed)
        self.append(self.friend_entry)

        # Friend Portal Permissions
        perm_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        perm_section.add_css_class("mp-subrow")
        perm_title = Gtk.Label(label="Friend Portal Permissions")
        perm_title.add_css_class("mp-gold-caption")
        perm_title.set_xalign(0.0)
        perm_section.append(perm_title)

        self._perm_emergency_sw = self._add_toggle_row(
            perm_section,
            "Emergency Bypass Approval",
            "Friend can grant a short temporary unlock when urgent.",
            "perm-emergency-bypass",
            lambda val: self._emit_permissions(allow_emergency_bypass=val),
        )
        self._perm_install_sw = self._add_toggle_row(
            perm_section,
            "New App Install Approval",
            "Friend can approve temporary package installations.",
            "perm-install-approval",
            lambda val: self._emit_permissions(allow_app_install_approval=val),
        )
        self._perm_uninstall_sw = self._add_toggle_row(
            perm_section,
            "Uninstall & Guard Unlock",
            "Friend can authorize disabling tamper locks.",
            "perm-uninstall-approval",
            lambda val: self._emit_permissions(allow_uninstall_approval=val),
        )
        self._perm_missed_sw = self._add_toggle_row(
            perm_section,
            "Share Missed Prayers Today",
            "Show today's missed prayer names on your friend's portal.",
            "perm-view-missed",
            lambda val: self._emit_permissions(can_view_missed_prayers=val),
        )
        self.append(perm_section)

        # Tamper locks section
        tamper_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        tamper_section.add_css_class("mp-subrow")
        tamper_title = Gtk.Label(label="Tamper & Guard Locks")
        tamper_title.add_css_class("mp-gold-caption")
        tamper_title.set_xalign(0.0)
        tamper_section.append(tamper_title)

        self._anti_uninstall_sw = self._add_toggle_row(
            tamper_section,
            "Anti-Uninstall / Lock Guard",
            "Prevents disabling Prayer Guard without Guardian verification.",
            "anti-uninstall-switch",
            lambda val: self._on_toggle_anti_uninstall(val)
            if self._on_toggle_anti_uninstall
            else None,
        )
        self._require_install_sw = self._add_toggle_row(
            tamper_section,
            "Require Friend Approval for New Apps",
            "Tracks app-install approvals from your Guardian portal.",
            "require-install-switch",
            lambda val: self._on_toggle_require_install(val)
            if self._on_toggle_require_install
            else None,
        )
        self.append(tamper_section)

        # Generate Friend Link button + Offline Local PIN row
        self.generate_btn = Gtk.Button(label="Generate Friend Accountability Link")
        self.generate_btn.add_css_class("cta-button-gold")
        self.generate_btn.set_name("generate-rotate-link-btn")
        self.generate_btn.connect("clicked", self._handle_generate_link)
        self.append(self.generate_btn)

        pin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.pin_entry = Gtk.PasswordEntry()
        self.pin_entry.set_show_peek_icon(True)
        self.pin_entry.set_hexpand(True)
        self.pin_entry.set_property("placeholder-text", "Or set offline Guardian PIN (SHA-256)…")
        self.pin_entry.set_name("guardian-local-pin-input")
        pin_row.append(self.pin_entry)

        self.set_pin_btn = Gtk.Button(label="Set PIN")
        self.set_pin_btn.add_css_class("mp-outline-pill-btn")
        self.set_pin_btn.set_name("guardian-set-pin-btn")
        self.set_pin_btn.connect("clicked", self._handle_set_pin)
        pin_row.append(self.set_pin_btn)
        self.append(pin_row)

        self.hash_note = Gtk.Label(label="")
        self.hash_note.add_css_class("mp-muted-caption")
        self.hash_note.set_xalign(0.0)
        self.hash_note.set_visible(False)
        self.append(self.hash_note)

        # Share link box
        self.share_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.share_box.add_css_class("mp-subrow-selected")
        self.share_box.add_css_class("mp-subrow")
        self.share_box.set_name("share-link-box")
        self.share_box.set_visible(False)

        self.share_title = Gtk.Label(label="Friend Link Ready")
        self.share_title.add_css_class("mp-gold-caption")
        self.share_title.set_xalign(0.0)
        self.share_box.append(self.share_title)

        self.share_url_label = Gtk.Label(label="")
        self.share_url_label.set_selectable(True)
        self.share_url_label.set_xalign(0.0)
        self.share_url_label.set_wrap(True)
        self.share_url_label.set_name("share-link-url")
        self.share_box.append(self.share_url_label)

        share_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.open_link_btn = Gtk.Button(label="Open Link")
        self.open_link_btn.add_css_class("mp-gold-small-btn")
        self.open_link_btn.set_name("share-link-btn")
        self.open_link_btn.connect("clicked", self._handle_open_link)
        share_btns.append(self.open_link_btn)

        self.copy_link_btn = Gtk.Button(label="Copy URL")
        self.copy_link_btn.add_css_class("mp-outline-pill-btn")
        self.copy_link_btn.set_name("copy-link-btn")
        self.copy_link_btn.connect("clicked", self._handle_copy_link)
        share_btns.append(self.copy_link_btn)
        self.share_box.append(share_btns)
        self.append(self.share_box)

        # Request approval or Verify key section
        verify_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        verify_section.add_css_class("mp-subrow")
        v_title = Gtk.Label(label="Request Approval or Enter Friend Key / PIN")
        v_title.add_css_class("mp-gold-caption")
        v_title.set_xalign(0.0)
        verify_section.append(v_title)

        action_tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        action_tabs.set_homogeneous(True)
        self._action_buttons: dict[GuardianActionType, Gtk.Button] = {}
        for act, label in _ACTION_OPTIONS:
            btn = Gtk.Button(label=label)
            btn.add_css_class("mp-pill-choice")
            btn.set_name(f"action-tab-{act.value}")
            btn.connect("clicked", lambda _b, a=act: self._select_action(a))
            action_tabs.append(btn)
            self._action_buttons[act] = btn
        verify_section.append(action_tabs)

        self.duration_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dur_lbl = Gtk.Label(label="Bypass duration:")
        dur_lbl.add_css_class("mp-muted-caption")
        self.duration_row.append(dur_lbl)
        self._duration_buttons: dict[int, Gtk.Button] = {}
        for mins in (10, 15, 30):
            dbtn = Gtk.Button(label=f"{mins}m")
            dbtn.add_css_class("mp-pill-choice")
            dbtn.connect("clicked", lambda _b, m=mins: self._select_duration(m))
            self.duration_row.append(dbtn)
            self._duration_buttons[mins] = dbtn
        verify_section.append(self.duration_row)

        self.reason_entry = Gtk.Entry()
        self.reason_entry.set_placeholder_text("Brief reason for your friend (optional)")
        self.reason_entry.set_name("request-reason-input")
        verify_section.append(self.reason_entry)

        req_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.request_btn = Gtk.Button(label="Request Approval via Friend Portal")
        self.request_btn.add_css_class("mp-outline-pill-btn")
        self.request_btn.set_hexpand(True)
        self.request_btn.set_name("send-approval-request-btn")
        self.request_btn.connect("clicked", self._handle_send_request)
        req_row.append(self.request_btn)

        self.check_approvals_btn = Gtk.Button(label="Check Approvals")
        self.check_approvals_btn.add_css_class("mp-outline-pill-btn")
        self.check_approvals_btn.set_name("check-approvals-btn")
        self.check_approvals_btn.connect("clicked", self._handle_check_approvals)
        req_row.append(self.check_approvals_btn)
        verify_section.append(req_row)

        self.pending_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.pending_box.set_visible(False)
        self.pending_box.set_name("pending-requests-box")
        verify_section.append(self.pending_box)

        key_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.key_entry = Gtk.Entry()
        self.key_entry.set_hexpand(True)
        self.key_entry.set_placeholder_text("Enter Friend Key (MP-…), Code, or PIN")
        self.key_entry.set_name("friend-key-input")
        self.key_entry.connect("activate", lambda _e: self._handle_verify())
        key_row.append(self.key_entry)

        self.verify_btn = Gtk.Button(label="Verify")
        self.verify_btn.add_css_class("mp-gold-small-btn")
        self.verify_btn.set_name("verify-unlock-btn")
        self.verify_btn.connect("clicked", lambda _b: self._handle_verify())
        key_row.append(self.verify_btn)
        verify_section.append(key_row)

        self.append(verify_section)
        self._sync_action_ui()

    def _add_toggle_row(
        self,
        parent: Gtk.Box,
        title: str,
        description: str,
        widget_name: str,
        callback: Callable[[bool], None],
    ) -> Gtk.Switch:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_valign(Gtk.Align.CENTER)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        col.set_hexpand(True)
        lbl = Gtk.Label(label=title)
        lbl.add_css_class("mp-card-title")
        lbl.set_xalign(0.0)
        col.append(lbl)
        desc = Gtk.Label(label=description)
        desc.add_css_class("mp-muted-caption")
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        col.append(desc)
        row.append(col)

        sw = Gtk.Switch()
        sw.set_name(widget_name)
        sw.set_valign(Gtk.Align.CENTER)
        sw.connect(
            "state-set",
            lambda _s, state: self._on_switch_changed(state, callback),
        )
        row.append(sw)
        parent.append(row)
        return sw

    def _on_switch_changed(
        self,
        state: bool,
        callback: Callable[[bool], None],
    ) -> bool:
        if self._updating:
            return False
        callback(bool(state))
        return True

    def _emit_permissions(
        self,
        *,
        allow_emergency_bypass: bool | None = None,
        allow_app_install_approval: bool | None = None,
        allow_uninstall_approval: bool | None = None,
        can_view_missed_prayers: bool | None = None,
    ) -> None:
        if self._on_update_permissions is None:
            return
        cur = self._guardian.permissions
        updated = GuardianPermissions(
            allow_uninstall_approval=(
                cur.allow_uninstall_approval
                if allow_uninstall_approval is None
                else allow_uninstall_approval
            ),
            allow_emergency_bypass=(
                cur.allow_emergency_bypass
                if allow_emergency_bypass is None
                else allow_emergency_bypass
            ),
            allow_app_install_approval=(
                cur.allow_app_install_approval
                if allow_app_install_approval is None
                else allow_app_install_approval
            ),
            can_view_missed_prayers=(
                cur.can_view_missed_prayers
                if can_view_missed_prayers is None
                else can_view_missed_prayers
            ),
        )
        self._on_update_permissions(updated)

    def _on_server_toggle(self, btn: Gtk.ToggleButton) -> None:
        show = btn.get_active()
        self.server_box.set_visible(show)
        btn.set_label("Hide Server" if show else "Server URL")

    def _on_server_changed(self, entry: Gtk.Entry) -> None:
        if not self._updating and self._on_update_server_url is not None:
            self._on_update_server_url(entry.get_text())

    def _on_friend_changed(self, entry: Gtk.Entry) -> None:
        if not self._updating and self._on_update_friend_name is not None:
            self._on_update_friend_name(entry.get_text())

    def _handle_generate_link(self, _btn: Gtk.Button) -> None:
        if self._on_setup_or_rotate_link is not None:
            self._on_setup_or_rotate_link()

    def _handle_set_pin(self, _btn: Gtk.Button) -> None:
        pin = self.pin_entry.get_text().strip()
        if not pin:
            if self._on_feedback is not None:
                self._on_feedback(False, "Enter a non-empty Guardian PIN first.")
            return
        if self._on_set_local_pin is not None:
            self._on_set_local_pin(pin)
        self.pin_entry.set_text("")

    def _share_url(self) -> str | None:
        if not self._guardian.last_share_path:
            return None
        return f"{normalize_server_url(self._guardian.server_url)}{self._guardian.last_share_path}"

    def _handle_copy_link(self, _btn: Gtk.Button) -> None:
        url = self._share_url()
        if not url:
            return
        display = Gdk.Display.get_default()
        if display is not None:
            clipboard = display.get_clipboard()
            clipboard.set(url)
            self.copy_link_btn.set_label("✓ Copied")
            if self._on_feedback is not None:
                self._on_feedback(True, "Friend accountability URL copied to clipboard.")

    def _handle_open_link(self, _btn: Gtk.Button) -> None:
        url = self._share_url()
        if not url:
            return
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
        except Exception as exc:
            if self._on_feedback is not None:
                self._on_feedback(False, f"Could not open URL: {exc}")

    def _select_action(self, action: GuardianActionType) -> None:
        self._selected_action = action
        self._sync_action_ui()

    def _select_duration(self, minutes: int) -> None:
        self._bypass_minutes = minutes
        self._sync_action_ui()

    def _sync_action_ui(self) -> None:
        for act, btn in self._action_buttons.items():
            if act == self._selected_action:
                btn.add_css_class("mp-pill-choice-active")
            else:
                btn.remove_css_class("mp-pill-choice-active")

        self.duration_row.set_visible(
            self._selected_action == GuardianActionType.EMERGENCY_BYPASS
        )
        for mins, btn in self._duration_buttons.items():
            if mins == self._bypass_minutes:
                btn.add_css_class("mp-pill-choice-active")
            else:
                btn.remove_css_class("mp-pill-choice-active")

        self.reason_entry.set_placeholder_text(
            "App name to install (e.g. Steam, Discord)"
            if self._selected_action == GuardianActionType.INSTALL_APP
            else "Brief reason for your friend (optional)"
        )

    def _handle_send_request(self, _btn: Gtk.Button) -> None:
        if self._on_request_approval is not None:
            self._on_request_approval(
                self._selected_action,
                self.reason_entry.get_text().strip(),
                self._bypass_minutes,
            )

    def _handle_check_approvals(self, _btn: Gtk.Button) -> None:
        if self._on_check_approvals is not None:
            self._on_check_approvals()

    def _handle_verify(self) -> None:
        code = self.key_entry.get_text().strip()
        if not code:
            return
        if self._on_verify_and_unlock is not None:
            ok = self._on_verify_and_unlock(
                self._selected_action,
                code,
                self._bypass_minutes,
            )
            if ok:
                self.key_entry.set_text("")
                self.reason_entry.set_text("")

    def update(
        self,
        *,
        guardian: GuardianState,
        anti_uninstall_enabled: bool,
        require_install_approval: bool,
        pending_requests: Sequence[PendingGuardianRequest] = (),
    ) -> None:
        self._guardian = guardian
        self._updating = True
        try:
            if self.friend_entry.get_text() != guardian.friend_name:
                self.friend_entry.set_text(guardian.friend_name)
            if self.server_entry.get_text() != guardian.server_url:
                self.server_entry.set_text(guardian.server_url)

            perms = guardian.permissions
            for sw, val in (
                (self._perm_emergency_sw, perms.allow_emergency_bypass),
                (self._perm_install_sw, perms.allow_app_install_approval),
                (self._perm_uninstall_sw, perms.allow_uninstall_approval),
                (self._perm_missed_sw, perms.can_view_missed_prayers),
                (self._anti_uninstall_sw, anti_uninstall_enabled),
                (self._require_install_sw, require_install_approval),
            ):
                sw.set_active(val)
                sw.set_state(val)
        finally:
            self._updating = False

        has_profile = bool(guardian.profile_id and guardian.secret_key_hash)
        has_hash = bool(guardian.secret_key_hash)
        self.generate_btn.set_label(
            "Generate New Link / Rotate Key"
            if has_profile
            else "Generate Friend Accountability Link"
        )
        self.request_btn.set_sensitive(has_profile)
        self.check_approvals_btn.set_sensitive(has_profile)

        if has_hash and guardian.secret_key_hash:
            self.hash_note.set_text(
                f"SHA-256 lock active: {guardian.secret_key_hash[:16]}…"
                + (" · Anti-uninstall armed" if anti_uninstall_enabled else "")
            )
            self.hash_note.set_visible(True)
        else:
            self.hash_note.set_visible(False)

        share_url = self._share_url()
        if share_url:
            friend = guardian.friend_name.strip() or "your friend"
            self.share_title.set_text(f"Friend Link Ready — Send to {friend}")
            self.share_url_label.set_text(share_url)
            self.copy_link_btn.set_label("Copy URL")
            self.share_box.set_visible(True)
        else:
            self.share_box.set_visible(False)

        while child := self.pending_box.get_first_child():
            self.pending_box.remove(child)
        if pending_requests:
            self.pending_box.set_visible(True)
            for req in list(pending_requests)[:3]:
                app_txt = f" ({req.app_name})" if req.app_name else ""
                lbl = Gtk.Label(
                    label=f"• Pending {req.type.value.replace('_', ' ')}{app_txt} — waiting on friend"
                )
                lbl.add_css_class("mp-gold-caption")
                lbl.set_xalign(0.0)
                self.pending_box.append(lbl)
        else:
            self.pending_box.set_visible(False)
