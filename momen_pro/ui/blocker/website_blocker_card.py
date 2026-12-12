"""Website / domain blocker card backed by HostsBlocker (/etc/hosts)."""

from __future__ import annotations

from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.blocker.hosts_blocker import (
    HostsBlocker,
    is_valid_domain,
    normalize_domain,
)
from momen_pro.models import DEFAULT_BLOCKED_WEBSITES, BlockedWebsite


class WebsiteBlockerCard(Gtk.Box):
    """Configures blocked domains and applies/clears # BEGIN MOMEN-PRO in /etc/hosts."""

    def __init__(
        self,
        *,
        hosts_blocker: HostsBlocker | None = None,
        on_add_website: Callable[[BlockedWebsite], None] | None = None,
        on_toggle_website: Callable[[str], None] | None = None,
        on_remove_website: Callable[[str], None] | None = None,
        on_select_presets: Callable[[], None] | None = None,
        on_toggle_hosts_enabled: Callable[[bool], None] | None = None,
        on_feedback: Callable[[bool, str], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("dark-card")
        self.set_name("website-blocker-card")

        self.hosts_blocker = hosts_blocker or HostsBlocker()
        self._on_add_website = on_add_website
        self._on_toggle_website = on_toggle_website
        self._on_remove_website = on_remove_website
        self._on_select_presets = on_select_presets
        self._on_toggle_hosts_enabled = on_toggle_hosts_enabled
        self._on_feedback = on_feedback

        self._websites: list[BlockedWebsite] = []
        self._updating_switch = False

        # Header
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        kicker = Gtk.Label(label="BLOCKED WEBSITES (/etc/hosts)")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        kicker.set_hexpand(True)
        header_row.append(kicker)

        self.count_badge = Gtk.Label(label="0 domains")
        self.count_badge.add_css_class("gold-pill")
        header_row.append(self.count_badge)
        self.append(header_row)

        # Master hosts toggle
        toggle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        toggle_row.set_valign(Gtk.Align.CENTER)
        t_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_col.set_hexpand(True)
        t_title = Gtk.Label(label="Enable /etc/hosts Domain Blocking")
        t_title.add_css_class("mp-card-title")
        t_title.set_xalign(0.0)
        t_col.append(t_title)

        t_desc = Gtk.Label(
            label="Redirects selected domains and www. subdomains to 127.0.0.1 during active prayer locks."
        )
        t_desc.add_css_class("mp-muted-caption")
        t_desc.set_xalign(0.0)
        t_desc.set_wrap(True)
        t_col.append(t_desc)
        toggle_row.append(t_col)

        self.hosts_switch = Gtk.Switch()
        self.hosts_switch.set_name("hosts-blocking-switch")
        self.hosts_switch.set_valign(Gtk.Align.CENTER)
        self.hosts_switch.connect("state-set", self._handle_hosts_switch)
        toggle_row.append(self.hosts_switch)
        self.append(toggle_row)

        # Add domain input row
        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.domain_entry = Gtk.Entry()
        self.domain_entry.set_hexpand(True)
        self.domain_entry.set_placeholder_text("Add domain (e.g. instagram.com, x.com)…")
        self.domain_entry.set_name("website-domain-input")
        self.domain_entry.connect("activate", lambda _e: self._handle_add_clicked())
        add_row.append(self.domain_entry)

        self.add_btn = Gtk.Button(label="Add")
        self.add_btn.add_css_class("mp-gold-small-btn")
        self.add_btn.set_name("website-domain-add-btn")
        self.add_btn.connect("clicked", lambda _b: self._handle_add_clicked())
        add_row.append(self.add_btn)
        self.append(add_row)

        # Quick presets + Apply/Clear actions
        actions_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.presets_btn = Gtk.Button(label="+ Add Social Presets")
        self.presets_btn.add_css_class("mp-outline-pill-btn")
        self.presets_btn.set_name("website-presets-btn")
        self.presets_btn.connect(
            "clicked",
            lambda _b: self._on_select_presets() if self._on_select_presets else None,
        )
        actions_row.append(self.presets_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions_row.append(spacer)

        self.apply_btn = Gtk.Button(label="Apply Hosts")
        self.apply_btn.add_css_class("mp-outline-pill-btn")
        self.apply_btn.set_name("website-apply-hosts-btn")
        self.apply_btn.connect("clicked", lambda _b: self._apply_hosts())
        actions_row.append(self.apply_btn)

        self.clear_btn = Gtk.Button(label="Clear Hosts")
        self.clear_btn.add_css_class("mp-outline-pill-btn")
        self.clear_btn.set_name("website-clear-hosts-btn")
        self.clear_btn.connect("clicked", lambda _b: self._clear_hosts())
        actions_row.append(self.clear_btn)
        self.append(actions_row)

        self.hosts_status_label = Gtk.Label(label="")
        self.hosts_status_label.add_css_class("mp-muted-caption")
        self.hosts_status_label.set_xalign(0.0)
        self.append(self.hosts_status_label)

        self.sites_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.append(self.sites_list_box)

    def _handle_hosts_switch(self, _sw: Gtk.Switch, state: bool) -> bool:
        if self._updating_switch:
            return False
        if self._on_toggle_hosts_enabled is not None:
            self._on_toggle_hosts_enabled(bool(state))
        return True

    def _handle_add_clicked(self) -> None:
        raw = self.domain_entry.get_text()
        domain = normalize_domain(raw)
        if not is_valid_domain(domain):
            if self._on_feedback is not None:
                self._on_feedback(False, f"Enter a valid domain name (got '{raw.strip()}').")
            return
        site = BlockedWebsite(domain=domain, label=domain, enabled=True, include_subdomains=True)
        self.domain_entry.set_text("")
        if self._on_add_website is not None:
            self._on_add_website(site)

    def _apply_hosts(self) -> None:
        res = self.hosts_blocker.apply_block(self._websites)
        if self._on_feedback is not None:
            if res.success:
                count = len(res.domains)
                self._on_feedback(
                    True,
                    f"Updated hosts file with {count} blocked domain entries."
                    if count
                    else "Cleared managed domains from hosts file.",
                )
            else:
                self._on_feedback(False, res.error or "Failed to update hosts file.")
        self._refresh_hosts_status()

    def _clear_hosts(self) -> None:
        res = self.hosts_blocker.clear_block()
        if self._on_feedback is not None:
            if res.success:
                self._on_feedback(True, "Cleared # BEGIN MOMEN-PRO entries from hosts file.")
            else:
                self._on_feedback(False, res.error or "Failed to clear hosts file.")
        self._refresh_hosts_status()

    def _refresh_hosts_status(self) -> None:
        active = self.hosts_blocker.get_blocked_domains()
        if active:
            self.hosts_status_label.set_text(
                f"Active in {self.hosts_blocker.hosts_path}: {', '.join(active[:4])}"
                + (f" (+{len(active) - 4} more)" if len(active) > 4 else "")
            )
        else:
            self.hosts_status_label.set_text(
                f"No active Momen Pro entries in {self.hosts_blocker.hosts_path}."
            )

    def update(
        self,
        websites: Sequence[BlockedWebsite],
        *,
        hosts_blocking_enabled: bool,
    ) -> None:
        self._websites = list(websites)
        enabled_count = sum(1 for w in self._websites if w.enabled)
        self.count_badge.set_text(
            f"{enabled_count} active" if self._websites else "0 domains"
        )

        self._updating_switch = True
        self.hosts_switch.set_active(hosts_blocking_enabled)
        self.hosts_switch.set_state(hosts_blocking_enabled)
        self._updating_switch = False

        self._refresh_hosts_status()

        while child := self.sites_list_box.get_first_child():
            self.sites_list_box.remove(child)

        if not self._websites:
            hint = Gtk.Label(
                label=(
                    "No websites added yet. Click '+ Add Social Presets' to add "
                    + ", ".join(s.domain for s in DEFAULT_BLOCKED_WEBSITES[:4])
                    + "…"
                )
            )
            hint.add_css_class("mp-muted-caption")
            hint.set_xalign(0.0)
            hint.set_wrap(True)
            self.sites_list_box.append(hint)
            return

        for site in self._websites:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.add_css_class("mp-subrow")
            if site.enabled:
                row.add_css_class("mp-subrow-selected")
            row.set_valign(Gtk.Align.CENTER)

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            info.set_hexpand(True)
            lbl = Gtk.Label(label=site.label or site.domain)
            lbl.add_css_class("mp-card-title")
            lbl.set_xalign(0.0)
            info.append(lbl)

            sub = Gtk.Label(
                label=f"{site.domain} (+ www.)" if site.include_subdomains else site.domain
            )
            sub.add_css_class("mp-muted-caption")
            sub.set_xalign(0.0)
            info.append(sub)
            row.append(info)

            toggle_btn = Gtk.Button(label="Enabled" if site.enabled else "Paused")
            toggle_btn.add_css_class(
                "status-badge-success" if site.enabled else "mp-status-pill-open"
            )
            toggle_btn.set_name(f"website-toggle-{site.domain}")
            toggle_btn.connect(
                "clicked",
                lambda _b, d=site.domain: self._on_toggle_website(d)
                if self._on_toggle_website
                else None,
            )
            row.append(toggle_btn)

            remove_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            remove_btn.add_css_class("flat")
            remove_btn.set_name(f"website-remove-{site.domain}")
            remove_btn.set_tooltip_text(f"Remove {site.domain}")
            remove_btn.connect(
                "clicked",
                lambda _b, d=site.domain: self._on_remove_website(d)
                if self._on_remove_website
                else None,
            )
            row.append(remove_btn)
            self.sites_list_box.append(row)
