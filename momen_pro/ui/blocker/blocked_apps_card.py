"""Installed Linux .desktop application selector card for Prayer Blocker."""

from __future__ import annotations

from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.blocker.linux_apps import get_installed_blocked_apps
from momen_pro.models import BlockedApp


class BlockedAppsCard(Gtk.Box):
    """Picks real installed Linux .desktop apps via momen_pro.blocker.linux_apps."""

    def __init__(
        self,
        *,
        installed_apps: Sequence[BlockedApp] | None = None,
        on_toggle_app: Callable[[BlockedApp], None] | None = None,
        on_select_social_presets: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add_css_class("dark-card")
        self.set_name("blocked-apps-card")

        self._installed_apps: list[BlockedApp] = (
            list(installed_apps)
            if installed_apps is not None
            else get_installed_blocked_apps()
        )
        self._blocked_apps: list[BlockedApp] = []
        self._on_toggle_app = on_toggle_app
        self._on_select_social_presets = on_select_social_presets
        self._social_only = False
        self._query = ""

        # Header
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        kicker = Gtk.Label(label="BLOCKED LINUX APPS")
        kicker.add_css_class("mp-gold-kicker")
        kicker.set_xalign(0.0)
        kicker.set_hexpand(True)
        header_row.append(kicker)

        self.count_badge = Gtk.Label(label="0 selected")
        self.count_badge.add_css_class("gold-pill")
        header_row.append(self.count_badge)
        self.append(header_row)

        subtitle = Gtk.Label(
            label=(
                "Discovered from your XDG .desktop applications. Selected apps are "
                "paused/terminated during prayer windows and whole-day locks."
            )
        )
        subtitle.add_css_class("mp-muted-caption")
        subtitle.set_xalign(0.0)
        subtitle.set_wrap(True)
        self.append(subtitle)

        # Search input
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search installed apps (e.g. Discord, Firefox)…")
        self.search_entry.set_name("blocked-apps-search")
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.append(self.search_entry)

        # Filter + Quick Select Social row
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.social_filter_btn = Gtk.ToggleButton(label="Show Social Only")
        self.social_filter_btn.add_css_class("mp-pill-choice")
        self.social_filter_btn.set_name("filter-social-only")
        self.social_filter_btn.connect("toggled", self._on_social_filter_toggled)
        filter_row.append(self.social_filter_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        filter_row.append(spacer)

        self.quick_social_btn = Gtk.Button(label="+ Quick Select Social")
        self.quick_social_btn.add_css_class("mp-outline-pill-btn")
        self.quick_social_btn.set_name("select-social-presets")
        self.quick_social_btn.connect(
            "clicked",
            lambda _b: self._on_select_social_presets()
            if self._on_select_social_presets
            else None,
        )
        filter_row.append(self.quick_social_btn)
        self.append(filter_row)

        # Scrollable list of installed .desktop apps
        self.list_scroll = Gtk.ScrolledWindow()
        self.list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.list_scroll.set_min_content_height(180)
        self.list_scroll.set_max_content_height(300)

        self.app_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.list_scroll.set_child(self.app_list_box)
        self.append(self.list_scroll)

        self._rebuild_list()

    @property
    def installed_apps(self) -> list[BlockedApp]:
        return list(self._installed_apps)

    def set_installed_apps(self, apps: Sequence[BlockedApp]) -> None:
        self._installed_apps = list(apps)
        self._rebuild_list()

    def update(self, blocked_apps: Sequence[BlockedApp]) -> None:
        self._blocked_apps = list(blocked_apps)
        self.count_badge.set_text(f"{len(self._blocked_apps)} selected")
        self._rebuild_list()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._query = entry.get_text().strip().lower()
        self._rebuild_list()

    def _on_social_filter_toggled(self, btn: Gtk.ToggleButton) -> None:
        self._social_only = btn.get_active()
        btn.set_label("Social Apps Only ✓" if self._social_only else "Show Social Only")
        if self._social_only:
            btn.add_css_class("mp-pill-choice-active")
        else:
            btn.remove_css_class("mp-pill-choice-active")
        self._rebuild_list()

    def _rebuild_list(self) -> None:
        while child := self.app_list_box.get_first_child():
            self.app_list_box.remove(child)

        blocked_ids = {app.app_id for app in self._blocked_apps}
        filtered: list[BlockedApp] = []
        for app in self._installed_apps:
            if (
                self._social_only
                and not app.is_social_hint
                and app.app_id not in blocked_ids
            ):
                continue
            if self._query:
                haystack = f"{app.label} {app.app_id} {app.exec_name}".lower()
                if self._query not in haystack:
                    continue
            filtered.append(app)

        if not filtered:
            empty = Gtk.Label(
                label="No matching Linux applications found. Try clearing your search."
            )
            empty.add_css_class("mp-muted-caption")
            empty.set_margin_top(16)
            empty.set_margin_bottom(16)
            self.app_list_box.append(empty)
            return

        for app in filtered:
            selected = app.app_id in blocked_ids
            row_btn = Gtk.Button()
            row_btn.add_css_class("mp-subrow")
            row_btn.add_css_class("mp-app-row-btn")
            if selected:
                row_btn.add_css_class("mp-subrow-selected")
            row_btn.set_name(f"app-toggle-{app.app_id}")
            row_btn.connect(
                "clicked",
                lambda _b, item=app: self._on_toggle_app(item)
                if self._on_toggle_app
                else None,
            )

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_valign(Gtk.Align.CENTER)

            icon = Gtk.Image.new_from_icon_name(
                app.icon_name or "application-x-executable"
            )
            icon.set_pixel_size(24)
            row.append(icon)

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)

            name_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_lbl = Gtk.Label(label=app.label)
            name_lbl.add_css_class("mp-card-title")
            name_lbl.set_xalign(0.0)
            name_line.append(name_lbl)

            if app.is_social_hint:
                tag = Gtk.Label(label="Social")
                tag.add_css_class("gold-pill")
                name_line.append(tag)
            info.append(name_line)

            meta = f"{app.app_id} · {app.exec_name}" if app.exec_name else app.app_id
            pkg_lbl = Gtk.Label(label=meta)
            pkg_lbl.add_css_class("mp-muted-caption")
            pkg_lbl.set_xalign(0.0)
            pkg_lbl.set_ellipsize(3)  # Pango.EllipsizeMode.END
            info.append(pkg_lbl)
            row.append(info)

            check = Gtk.Label(label="✓" if selected else "")
            check.add_css_class("mp-app-checkbox")
            if selected:
                check.add_css_class("mp-app-checkbox-selected")
            row.append(check)

            row_btn.set_child(row)
            self.app_list_box.append(row_btn)
