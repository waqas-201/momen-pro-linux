"""Splash view for Momen Pro (shown before the Flow begins).

Ports src/screens/SplashScreen.tsx. The Splash is not a Step and owns no
progress-bar segment.
"""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from momen_pro.theme import LOGO_PATH
from momen_pro.ui.flow.components import ensure_flow_css
from momen_pro.ui.flow.graphics import ArchWatermark


def _make_gold_divider() -> Gtk.Box:
    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    row.set_halign(Gtk.Align.CENTER)

    left_line = Gtk.Box()
    left_line.add_css_class("flow-divider-line")
    left_line.set_valign(Gtk.Align.CENTER)

    star = Gtk.Label(label="✦")
    star.add_css_class("flow-quran-pill-star")

    right_line = Gtk.Box()
    right_line.add_css_class("flow-divider-line")
    right_line.set_valign(Gtk.Align.CENTER)

    row.append(left_line)
    row.append(star)
    row.append(right_line)
    return row


class SplashView(Gtk.Overlay):
    """Opening sanctuary screen with Begin with Bismillah CTA and Skip link."""

    def __init__(
        self,
        *,
        on_start: Callable[[], None] | None = None,
        on_skip: Callable[[], None] | None = None,
        on_sign_in: Callable[[], None] | None = None,
        on_complete: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        ensure_flow_css()
        self.add_css_class("splash-surface")
        self.set_hexpand(True)
        self.set_vexpand(True)

        self._on_start = on_start or on_complete
        self._on_skip = on_skip or self._on_start
        self._on_sign_in = on_sign_in or self._on_start

        # Background ambient arches
        arch = ArchWatermark(has_inner_dashed=True)
        self.set_child(arch)

        # Foreground layout
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.set_hexpand(True)
        root.set_vexpand(True)
        self.add_overlay(root)

        # Top Bar with Skip
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        top_bar.set_margin_top(16)
        top_bar.set_margin_end(20)
        top_bar.set_halign(Gtk.Align.END)

        self.skip_button = Gtk.Button(label="Skip")
        self.skip_button.add_css_class("flow-splash-skip")
        self.skip_button.set_name("splash-skip-button")
        self.skip_button.connect("clicked", self._handle_skip)
        top_bar.append(self.skip_button)
        root.append(top_bar)

        # Center Content Section
        center_clamp = Adw.Clamp()
        center_clamp.set_maximum_size(460)
        center_clamp.set_vexpand(True)

        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        center.set_valign(Gtk.Align.CENTER)
        center.set_halign(Gtk.Align.CENTER)
        center.set_margin_start(24)
        center.set_margin_end(24)

        if LOGO_PATH.exists():
            logo = Gtk.Picture.new_for_filename(str(LOGO_PATH))
            logo.set_content_fit(Gtk.ContentFit.CONTAIN)
            logo.set_size_request(148, 114)
            logo.set_halign(Gtk.Align.CENTER)
            center.append(logo)

        center.append(_make_gold_divider())

        arabic = Gtk.Label(label="أَلَا بِذِكْرِ اللَّهِ تَطْمَئِنُّ الْقُلُوبُ")
        arabic.add_css_class("arabic-splash")
        arabic.set_justify(Gtk.Justification.CENTER)
        arabic.set_wrap(True)
        arabic.set_direction(Gtk.TextDirection.RTL)
        center.append(arabic)

        center.append(_make_gold_divider())

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        pill.add_css_class("flow-quran-pill")
        pill.set_halign(Gtk.Align.CENTER)
        p_star = Gtk.Label(label="✦")
        p_star.add_css_class("flow-quran-pill-star")
        p_text = Gtk.Label(label="Surah Ar-Ra'd • 13:28")
        p_text.add_css_class("flow-quran-pill-text")
        pill.append(p_star)
        pill.append(p_text)
        center.append(pill)

        translation = Gtk.Label(
            label="“Verily, in the remembrance of Allah do\nhearts find rest.”"
        )
        translation.add_css_class("verse-translation-splash")
        translation.set_justify(Gtk.Justification.CENTER)
        translation.set_wrap(True)
        translation.set_margin_top(4)
        center.append(translation)

        center_clamp.set_child(center)
        root.append(center_clamp)

        # Bottom Section
        bottom_clamp = Adw.Clamp()
        bottom_clamp.set_maximum_size(460)

        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bottom.set_margin_start(22)
        bottom.set_margin_end(22)
        bottom.set_margin_bottom(24)

        self.begin_button = Gtk.Button()
        self.begin_button.add_css_class("flow-cta-pill")
        self.begin_button.set_name("splash-begin-button")
        self.begin_button.set_hexpand(True)
        cta_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        cta_inner.set_halign(Gtk.Align.CENTER)
        cta_lbl = Gtk.Label(label="Begin with Bismillah")
        cta_arr = Gtk.Label(label="→")
        cta_arr.add_css_class("flow-cta-arrow")
        cta_inner.append(cta_lbl)
        cta_inner.append(cta_arr)
        self.begin_button.set_child(cta_inner)
        self.begin_button.connect("clicked", self._handle_start)
        bottom.append(self.begin_button)

        login_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        login_row.set_halign(Gtk.Align.CENTER)
        traveler_lbl = Gtk.Label(label="Already a traveler? ")
        traveler_lbl.add_css_class("subheading")
        self.sign_in_button = Gtk.Button(label="Sign In")
        self.sign_in_button.add_css_class("flow-link-btn")
        self.sign_in_button.connect("clicked", self._handle_sign_in)
        login_row.append(traveler_lbl)
        login_row.append(self.sign_in_button)
        bottom.append(login_row)

        bottom_clamp.set_child(bottom)
        root.append(bottom_clamp)

    def _handle_start(self, _btn: Gtk.Button) -> None:
        if self._on_start is not None:
            self._on_start()

    def _handle_skip(self, _btn: Gtk.Button) -> None:
        if self._on_skip is not None:
            self._on_skip()

    def _handle_sign_in(self, _btn: Gtk.Button) -> None:
        if self._on_sign_in is not None:
            self._on_sign_in()
