"""Step 7: School of Jurisprudence (Fiqh) & Local Prayer Horizon (PrayerSettingsStep)."""

from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from momen_pro.core.dhikr_data import FIQH_OPTIONS as SCHOOLS
from momen_pro.core.location import (
    POPULAR_CITIES,
    CityLocation,
    detect_location,
    search_cities,
)
from momen_pro.models import Coordinates, Fiqh, OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep

PopularCity = CityLocation


class PrayerSettingsStep(BaseStep):
    """Step 7 of 7: Select Fiqh madhab and local prayer horizon city/coordinates."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._school_cards: dict[Fiqh, tuple[Gtk.Button, Gtk.Label]] = {}
        self._location_error: str | None = None

        self.content_box.append(
            QuranicReflection(
                arabic_text="فَأَقِمْ وَجْهَكَ لِلدِّينِ حَنِيفًا",
                reference="Surah Ar-Rum · 30:30 · excerpt",
                translation="“So direct your face toward the religion, upright in faith.”",
            )
        )

        beat1 = self.register_beat(StageBeat(beat=1, spacing=4))
        beat1.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="Your Tradition & Horizon")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(
            label="Prayer times depend on your local horizon and school of jurisprudence."
        )
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        beat1.append(title)
        beat1.append(sub)
        self.content_box.append(beat1)

        beat2 = self.register_beat(StageBeat(beat=2, spacing=8))

        # Fiqh Section
        fiqh_lbl = Gtk.Label(label="SCHOOL OF JURISPRUDENCE (FIQH)")
        fiqh_lbl.add_css_class("flow-section-label")
        fiqh_lbl.set_halign(Gtk.Align.START)
        beat2.append(fiqh_lbl)

        grid = Gtk.Grid()
        grid.set_row_spacing(6)
        grid.set_column_spacing(8)
        grid.set_row_homogeneous(True)
        grid.set_column_homogeneous(True)

        for idx, school in enumerate(SCHOOLS):
            btn = Gtk.Button()
            btn.set_name(f"fiqh-option-{school.key.value}")
            btn.connect("clicked", self._on_select_fiqh, school.key)

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            ar = Gtk.Label(label=school.arabic)
            ar.add_css_class("flow-school-arabic")
            ar.set_hexpand(True)
            ar.set_halign(Gtk.Align.START)

            check = Gtk.Label(label="✓")
            check.add_css_class("flow-check-circle-active")
            check.set_valign(Gtk.Align.CENTER)
            top.append(ar)
            top.append(check)

            lbl = Gtk.Label(label=school.label)
            lbl.add_css_class("card-option-label")
            lbl.set_halign(Gtk.Align.START)

            note = Gtk.Label(label=school.timing_note)
            note.add_css_class("subheading")
            note.set_halign(Gtk.Align.START)
            note.set_wrap(True)

            card.append(top)
            card.append(lbl)
            card.append(note)
            btn.set_child(card)
            grid.attach(btn, idx % 2, idx // 2, 1, 1)
            self._school_cards[school.key] = (btn, check)

        beat2.append(grid)

        # Location Section
        loc_lbl = Gtk.Label(label="LOCAL PRAYER HORIZON")
        loc_lbl.add_css_class("flow-section-label")
        loc_lbl.set_halign(Gtk.Align.START)
        beat2.append(loc_lbl)

        loc_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        loc_card.add_css_class("flow-summary-card")

        # Unset box
        self._unset_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.enable_location_btn = Gtk.Button(label="🧭  Enable Device Location")
        self.enable_location_btn.add_css_class("flow-gold-btn")
        self.enable_location_btn.set_name("enable-device-location-btn")
        self.enable_location_btn.connect("clicked", self._on_detect_location)

        self.choose_city_btn = Gtk.Button(label="or select city manually")
        self.choose_city_btn.add_css_class("flow-link-btn")
        self.choose_city_btn.set_name("choose-city-manually-btn")
        self.choose_city_btn.connect("clicked", self._on_open_city_picker)

        self._unset_box.append(self.enable_location_btn)
        self._unset_box.append(self.choose_city_btn)
        loc_card.append(self._unset_box)

        # Detected box
        self._detected_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pin_lbl = Gtk.Label(label="📍")
        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info_col.set_hexpand(True)
        self._city_name_lbl = Gtk.Label()
        self._city_name_lbl.add_css_class("card-option-label-selected")
        self._city_name_lbl.set_halign(Gtk.Align.START)
        sub_det = Gtk.Label(label="Precision coordinates active · Calculated offline")
        sub_det.add_css_class("subheading")
        sub_det.set_halign(Gtk.Align.START)
        info_col.append(self._city_name_lbl)
        info_col.append(sub_det)

        self.change_city_btn = Gtk.Button(label="Change")
        self.change_city_btn.add_css_class("flow-link-btn")
        self.change_city_btn.set_name("change-city-btn")
        self.change_city_btn.connect("clicked", self._on_open_city_picker)

        self._detected_box.append(pin_lbl)
        self._detected_box.append(info_col)
        self._detected_box.append(self.change_city_btn)
        loc_card.append(self._detected_box)

        self._loc_error_lbl = Gtk.Label()
        self._loc_error_lbl.add_css_class("flow-error-banner")
        self._loc_error_lbl.set_wrap(True)
        self._loc_error_lbl.set_visible(False)
        loc_card.append(self._loc_error_lbl)

        privacy = Gtk.Label(
            label="🛡 Coordinates stay strictly on device to compute sun angles offline."
        )
        privacy.add_css_class("subheading")
        privacy.set_wrap(True)
        privacy.set_halign(Gtk.Align.START)
        loc_card.append(privacy)

        beat2.append(loc_card)
        self.content_box.append(beat2)
        self.on_enter()

    def select_fiqh(self, fiqh: Fiqh) -> None:
        self.state.fiqh = fiqh
        self._refresh()

    def select_city(self, city: PopularCity) -> None:
        self.state.coordinates = Coordinates(city.latitude, city.longitude)
        self.state.location_name = f"{city.name}, {city.country}"
        self._location_error = None
        self._refresh()

    def _on_select_fiqh(self, _btn: Gtk.Button, fiqh: Fiqh) -> None:
        self.select_fiqh(fiqh)

    def _on_detect_location(self, _btn: Gtk.Button) -> None:
        self._location_error = None
        self.enable_location_btn.set_sensitive(False)
        self.enable_location_btn.set_label("Detecting location…")

        def _worker() -> None:
            result = detect_location(timeout_seconds=3.0)
            GLib.idle_add(self._apply_detected_location, result)

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_detected_location(self, result: object) -> bool:
        self.enable_location_btn.set_sensitive(True)
        self.enable_location_btn.set_label("🧭  Enable Device Location")
        if result is not None and hasattr(result, "coordinates"):
            self.state.coordinates = result.coordinates
            self.state.location_name = result.location_name or "Current Location"
            self._location_error = None
        else:
            self._location_error = (
                "Could not detect device location automatically. Please select your city manually."
            )
        self._refresh()
        return GLib.SOURCE_REMOVE

    def _on_open_city_picker(self, _btn: Gtk.Button) -> None:
        dialog = Adw.Dialog()
        dialog.set_title("Select Your City")
        dialog.set_content_width(360)
        dialog.set_content_height(440)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_start(16)
        box.set_margin_end(16)
        box.set_margin_top(16)
        box.set_margin_bottom(16)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        h_lbl = Gtk.Label(label="Select Your City")
        h_lbl.add_css_class("flow-step-title")
        h_lbl.set_hexpand(True)
        h_lbl.set_halign(Gtk.Align.START)
        close_btn = Gtk.Button(label="✕")
        close_btn.add_css_class("flow-stepper-btn")
        close_btn.connect("clicked", lambda _b: dialog.close())
        header.append(h_lbl)
        header.append(close_btn)
        box.append(header)

        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search city or country...")
        box.append(search)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        scrolled.set_child(list_box)
        box.append(scrolled)

        def populate(query: str = "") -> None:
            while child := list_box.get_first_child():
                list_box.remove(child)
            for city in search_cities(query):
                row_btn = Gtk.Button(label=f"📍  {city.name}, {city.country}")
                row_btn.add_css_class("flow-option-card")
                row_btn.connect(
                    "clicked",
                    lambda _b, c=city: (self.select_city(c), dialog.close()),
                )
                list_box.append(row_btn)

        search.connect("search-changed", lambda e: populate(e.get_text()))
        populate()

        dialog.set_child(box)
        root = self.get_root()
        if isinstance(root, Gtk.Widget):
            dialog.present(root)

    def on_enter(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        for fiqh_key, (btn, check) in self._school_cards.items():
            active = self.state.fiqh == fiqh_key
            btn.remove_css_class("flow-option-card")
            btn.remove_css_class("flow-option-card-active")
            btn.add_css_class(
                "flow-option-card-active" if active else "flow-option-card"
            )
            check.set_visible(active)

        has_loc = bool(self.state.coordinates and self.state.location_name)
        self._unset_box.set_visible(not has_loc)
        self._detected_box.set_visible(has_loc)
        if has_loc:
            self._city_name_lbl.set_text(self.state.location_name)

        if self._location_error:
            self._loc_error_lbl.set_text(self._location_error)
            self._loc_error_lbl.set_visible(True)
        else:
            self._loc_error_lbl.set_visible(False)
