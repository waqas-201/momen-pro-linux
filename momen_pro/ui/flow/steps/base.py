"""Base class for Stage Steps inside the onboarding Flow."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import StageBeat, ensure_flow_css


class BaseStep(Gtk.ScrolledWindow):
    """Scrollable, width-clamped Stage Step surface."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__()
        ensure_flow_css()
        self.state = state
        self.beats: list[StageBeat] = []

        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_hexpand(True)
        self.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(480)
        clamp.set_tightening_threshold(360)

        self.content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.content_box.set_valign(Gtk.Align.CENTER)
        self.content_box.set_margin_start(20)
        self.content_box.set_margin_end(20)
        self.content_box.set_margin_top(8)
        self.content_box.set_margin_bottom(8)

        clamp.set_child(self.content_box)
        self.set_child(clamp)

    def register_beat(self, beat: StageBeat) -> StageBeat:
        """Track a StageBeat so FlowView can animate its staggered reveal."""
        self.beats.append(beat)
        return beat

    def set_beat_reveal(self, t: float) -> None:
        for beat in self.beats:
            beat.set_reveal(t)

    def on_enter(self) -> None:
        """Refresh widget state from OnboardingState when this Step becomes visible."""

    def can_continue(self) -> bool:
        """Return False to refuse Forward navigation (Step must explain why)."""
        return True
