"""Step 6: Believer Name & Validation Gate (UsernameStep)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from momen_pro.core.dhikr_data import (
    NAME_MAX_LENGTH,
    QURANIC_REFLECTIONS,
    USERNAME_STEP,
    validate_username,
)
from momen_pro.models import OnboardingState
from momen_pro.ui.flow.components import QuranicReflection, StageBeat
from momen_pro.ui.flow.steps.base import BaseStep

_DEFAULT_GUIDANCE = (
    "You can always update this anytime in your profile settings."
)


class UsernameStep(BaseStep):
    """Step 6 of 7: Capture and validate the believer's name (gates Forward)."""

    def __init__(self, state: OnboardingState) -> None:
        super().__init__(state)
        self._updating = False
        self._touched = False
        self._focused = False
        self._error_message: str | None = None

        refl = QURANIC_REFLECTIONS["username"]
        self.content_box.append(
            QuranicReflection(
                arabic_text=refl.arabic_text,
                reference=refl.reference,
                translation=refl.translation,
            )
        )

        q_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        q_box.set_halign(Gtk.Align.CENTER)
        title = Gtk.Label(label="What should we call you?")
        title.add_css_class("flow-step-title")
        title.set_justify(Gtk.Justification.CENTER)
        title.set_wrap(True)
        sub = Gtk.Label(
            label="Your name personalizes your daily intentions and sacred journey."
        )
        sub.add_css_class("flow-step-subtitle")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)
        q_box.append(title)
        q_box.append(sub)
        self.content_box.append(q_box)

        beat = self.register_beat(StageBeat(beat=2, spacing=12))

        self.input_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.input_card.add_css_class("flow-input-card")

        user_icon = Gtk.Image.new_from_icon_name("avatar-default-symbolic")
        user_icon.set_pixel_size(18)

        self.entry = Gtk.Entry()
        self.entry.add_css_class("flow-clean-entry")
        self.entry.set_name("username-input")
        self.entry.set_hexpand(True)
        self.entry.set_max_length(NAME_MAX_LENGTH)
        self.entry.set_placeholder_text("Enter your name")
        self.entry.connect("changed", self._on_changed)

        focus_ctrl = Gtk.EventControllerFocus.new()
        focus_ctrl.connect("enter", self._on_focus_in)
        focus_ctrl.connect("leave", self._on_focus_out)
        self.entry.add_controller(focus_ctrl)

        self.input_card.append(user_icon)
        self.input_card.append(self.entry)
        beat.append(self.input_card)

        self.banner_label = Gtk.Label(label=_DEFAULT_GUIDANCE)
        self.banner_label.set_name("username-banner")
        self.banner_label.set_justify(Gtk.Justification.CENTER)
        self.banner_label.set_wrap(True)
        beat.append(self.banner_label)

        self.content_box.append(beat)
        self.on_enter()

    @property
    def error_message(self) -> str | None:
        return self._error_message

    def _on_focus_in(self, _ctrl: Gtk.EventControllerFocus) -> None:
        self._focused = True
        self._refresh_styles()

    def _on_focus_out(self, _ctrl: Gtk.EventControllerFocus) -> None:
        self._focused = False
        self._touched = True
        ok, err = validate_username(self.entry.get_text())
        self._error_message = None if ok else err
        self._refresh_styles()

    def _on_changed(self, entry: Gtk.Entry) -> None:
        if self._updating:
            return
        text = entry.get_text()
        self.state.user_name = text
        if self._touched or self._error_message is not None:
            ok, err = validate_username(text)
            self._error_message = None if ok else err
        self._refresh_styles()

    def can_continue(self) -> bool:
        self._touched = True
        text = self.entry.get_text()
        ok, err = validate_username(text)
        if ok:
            self._error_message = None
            self.state.user_name = text.strip()
            self._refresh_styles()
            return True

        self._error_message = err or "Please tell us your name."
        self._refresh_styles()
        self.entry.grab_focus()
        return False

    def on_enter(self) -> None:
        self._updating = True
        try:
            self.entry.set_text(self.state.user_name)
        finally:
            self._updating = False
        self._refresh_styles()

    def _refresh_styles(self) -> None:
        for cls in (
            "flow-input-card",
            "flow-input-card-focused",
            "flow-input-card-invalid",
        ):
            self.input_card.remove_css_class(cls)

        if self._error_message:
            self.input_card.add_css_class("flow-input-card-invalid")
            self.banner_label.remove_css_class("flow-guidance-banner")
            self.banner_label.add_css_class("flow-error-banner")
            self.banner_label.set_text(self._error_message)
        else:
            self.input_card.add_css_class(
                "flow-input-card-focused" if self._focused else "flow-input-card"
            )
            self.banner_label.remove_css_class("flow-error-banner")
            self.banner_label.add_css_class("flow-guidance-banner")
            self.banner_label.set_text(_DEFAULT_GUIDANCE)
