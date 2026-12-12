"""Shared Chrome and Stage UI components for the Momen Pro onboarding Flow.

Ports:
- QuranicReflection (src/components/QuranicReflection.tsx)
- BrandHeader (src/components/BrandHeader.tsx)
- StepProgress (src/components/StepProgress.tsx)
- BottomCTA (src/components/BottomCTA.tsx)
- StageBeat (src/flow/StageBeat.tsx)
"""

from __future__ import annotations

import math
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gtk, Pango

from momen_pro.theme import LOGO_PATH

TOTAL_STEPS = 7

_FLOW_CSS = """
.flow-quran-pill {
  background-color: rgba(255, 253, 249, 0.96);
  border: 1px solid rgba(200, 168, 107, 0.45);
  border-radius: 999px;
  padding: 3px 11px;
}
.flow-quran-pill-star {
  color: #C8A86B;
  font-size: 10px;
}
.flow-quran-pill-text {
  color: #083B32;
  font-size: 10.5px;
  font-weight: 500;
}
.flow-quran-arabic {
  font-family: "Amiri", "Noto Naskh Arabic", serif;
  font-size: 22px;
  color: #083B32;
}
.flow-quran-translation {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-style: italic;
  font-size: 14px;
  color: #57534E;
}
.flow-step-title {
  font-family: "Cormorant Garamond", "Georgia", "Noto Serif", serif;
  font-weight: 600;
  font-size: 24px;
  color: #083B32;
  letter-spacing: -0.2px;
}
.flow-school-arabic {
  font-family: "Amiri", "Noto Naskh Arabic", serif;
  font-size: 18px;
  color: #C8A86B;
}
.flow-step-subtitle {
  font-size: 13px;
  color: #57534E;
}
.flow-header-back {
  background-color: transparent;
  border: none;
  box-shadow: none;
  color: #083B32;
  font-weight: 500;
  font-size: 13px;
  padding: 6px 10px;
  border-radius: 999px;
}
.flow-header-back:hover {
  background-color: rgba(244, 237, 223, 0.7);
}
.flow-progress-title {
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.6px;
  color: #083B32;
}
.flow-progress-count {
  font-size: 10px;
  color: #78716C;
}
.flow-cta-pill {
  background-color: #083B32;
  color: #FFFDF9;
  border: 1px solid rgba(200, 168, 107, 0.45);
  border-radius: 999px;
  min-height: 48px;
  padding: 10px 24px;
  font-weight: 600;
  font-size: 14.5px;
}
.flow-cta-pill:hover {
  background-color: #125246;
}
.flow-cta-arrow {
  color: #C8A86B;
  font-weight: 700;
  font-size: 15px;
}
.flow-option-card {
  background-color: #FFFFFF;
  border: 1px solid #E7E4DA;
  border-radius: 12px;
  padding: 10px 14px;
  color: #083B32;
}
.flow-option-card:hover {
  background-color: #FAF6EE;
  border-color: rgba(200, 168, 107, 0.55);
}
.flow-option-card-active {
  background-color: #F5EFE3;
  border: 1.5px solid #C8A86B;
  border-radius: 12px;
  padding: 10px 14px;
  color: #083B32;
}
.flow-target-badge {
  background-color: #EAE5D8;
  border-radius: 999px;
  min-width: 28px;
  min-height: 28px;
  color: #083B32;
  font-family: "Cormorant Garamond", "Georgia", serif;
  font-weight: 600;
  font-size: 15px;
}
.flow-check-circle {
  border: 1.2px solid #DFDCD2;
  border-radius: 999px;
  min-width: 18px;
  min-height: 18px;
}
.flow-check-circle-active {
  background-color: #083B32;
  border: 1.2px solid #083B32;
  border-radius: 999px;
  min-width: 18px;
  min-height: 18px;
  color: #FFFFFF;
}
.flow-input-card {
  background-color: #FFFFFF;
  border: 1px solid #DFDCD2;
  border-radius: 12px;
  padding: 8px 14px;
}
.flow-input-card-focused {
  background-color: #FCFAF6;
  border: 1.5px solid #C8A86B;
  border-radius: 12px;
  padding: 8px 14px;
}
.flow-input-card-invalid {
  background-color: #FDF6F3;
  border: 1.5px solid #B4462F;
  border-radius: 12px;
  padding: 8px 14px;
}
.flow-clean-entry {
  background-color: transparent;
  border: none;
  box-shadow: none;
  color: #083B32;
  font-weight: 600;
  font-size: 17px;
}
.flow-clean-entry:focus {
  outline: none;
}
.flow-stepper-btn {
  background-color: #F4EDDF;
  border: none;
  border-radius: 999px;
  min-width: 32px;
  min-height: 32px;
  color: #083B32;
  font-weight: 700;
}
.flow-stepper-btn:hover {
  background-color: #EAE0CC;
}
.flow-quick-pill {
  background-color: #FFFFFF;
  border: 1px solid #E7E4DA;
  border-radius: 8px;
  padding: 5px 10px;
  color: #78716C;
  font-size: 12px;
  font-weight: 500;
}
.flow-quick-pill-active {
  background-color: #F5EFE3;
  border: 1.2px solid #C8A86B;
  border-radius: 8px;
  padding: 5px 10px;
  color: #083B32;
  font-size: 12px;
  font-weight: 600;
}
.flow-quick-pill-dark-active {
  background-color: #083B32;
  border: 1.2px solid #083B32;
  border-radius: 8px;
  padding: 5px 10px;
  color: #FFFFFF;
  font-size: 12px;
  font-weight: 600;
}
.flow-guidance-banner {
  background-color: rgba(200, 168, 107, 0.11);
  border: 1px solid rgba(200, 168, 107, 0.32);
  border-radius: 10px;
  padding: 8px 12px;
  color: #083B32;
  font-size: 11.5px;
}
.flow-error-banner {
  background-color: rgba(180, 70, 47, 0.09);
  border: 1px solid rgba(180, 70, 47, 0.38);
  border-radius: 10px;
  padding: 8px 12px;
  color: #8E3524;
  font-size: 11.5px;
  font-weight: 500;
}
.flow-section-label {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 1.1px;
  color: #083B32;
  opacity: 0.85;
}
.flow-summary-card {
  background-color: #FFFFFF;
  border: 1px solid #DFDCD2;
  border-radius: 14px;
  padding: 14px 16px;
}
.flow-summary-header {
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.8px;
  color: #C8A86B;
}
.flow-success-seal {
  background-color: #F4EDDF;
  border: 1.2px solid #C8A86B;
  border-radius: 999px;
  min-width: 40px;
  min-height: 40px;
  color: #083B32;
}
.flow-gold-btn {
  background-color: #C8A86B;
  color: #061612;
  border-radius: 12px;
  border: none;
  padding: 10px 16px;
  font-weight: 700;
  font-size: 13px;
}
.flow-gold-btn:hover {
  background-color: #D4B577;
}
.flow-link-btn {
  background-color: transparent;
  border: none;
  box-shadow: none;
  color: #083B32;
  font-size: 12px;
  font-weight: 500;
  text-decoration: underline;
}
.flow-completion-backdrop {
  background-color: rgba(4, 26, 22, 0.72);
}
.flow-completion-card {
  background-color: #FFFDF9;
  border: 1px solid rgba(200, 168, 107, 0.45);
  border-radius: 24px;
  padding: 28px;
}
.flow-splash-skip {
  background-color: transparent;
  border: none;
  box-shadow: none;
  color: rgba(10, 56, 48, 0.65);
  font-size: 12px;
  font-weight: 500;
}
.flow-splash-skip:hover {
  color: #083B32;
}
.flow-divider-line {
  background-color: rgba(200, 168, 107, 0.65);
  min-height: 1px;
  min-width: 48px;
}
"""

_flow_css_loaded_displays: set[int] = set()


def ensure_flow_css() -> None:
    """Install Flow-specific CSS rules on the default Gdk.Display once."""
    display = Gdk.Display.get_default()
    if display is None:
        return
    disp_id = id(display)
    if disp_id in _flow_css_loaded_displays:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_FLOW_CSS)
    else:
        provider.load_from_data(_FLOW_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
    )
    _flow_css_loaded_displays.add(disp_id)


class QuranicReflection(Gtk.Box):
    """Centered Arabic ayah, Surah reference pill, and italic translation."""

    def __init__(self, arabic_text: str, reference: str, translation: str) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ensure_flow_css()
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)

        arabic_lbl = Gtk.Label(label=arabic_text)
        arabic_lbl.add_css_class("flow-quran-arabic")
        arabic_lbl.set_justify(Gtk.Justification.CENTER)
        arabic_lbl.set_wrap(True)
        arabic_lbl.set_direction(Gtk.TextDirection.RTL)
        self.append(arabic_lbl)

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        pill.add_css_class("flow-quran-pill")
        pill.set_halign(Gtk.Align.CENTER)

        star = Gtk.Label(label="✦")
        star.add_css_class("flow-quran-pill-star")
        ref_lbl = Gtk.Label(label=reference)
        ref_lbl.add_css_class("flow-quran-pill-text")
        pill.append(star)
        pill.append(ref_lbl)
        self.append(pill)

        trans_lbl = Gtk.Label(label=translation)
        trans_lbl.add_css_class("flow-quran-translation")
        trans_lbl.set_justify(Gtk.Justification.CENTER)
        trans_lbl.set_wrap(True)
        trans_lbl.set_max_width_chars(46)
        self.append(trans_lbl)


class BrandHeader(Gtk.Box):
    """Persistent Flow header with Back button and centered brand logo."""

    def __init__(
        self,
        *,
        on_back: Callable[[], None] | None = None,
        back_text: str = "Back",
        show_back: bool = True,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ensure_flow_css()
        self._on_back = on_back
        self.set_hexpand(True)
        self.set_size_request(-1, 56)
        self.set_margin_start(14)
        self.set_margin_end(14)
        self.set_margin_top(6)

        self._left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self._left_box.set_size_request(86, -1)
        self._left_box.set_halign(Gtk.Align.START)
        self._left_box.set_valign(Gtk.Align.CENTER)

        self._back_btn = Gtk.Button()
        self._back_btn.add_css_class("flow-header-back")
        self._back_btn.set_name("header-back-button")
        btn_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._chevron = Gtk.Image.new_from_icon_name("go-previous-symbolic")
        self._chevron.set_pixel_size(14)
        self._back_label = Gtk.Label(label=back_text)
        btn_inner.append(self._chevron)
        btn_inner.append(self._back_label)
        self._back_btn.set_child(btn_inner)
        self._back_btn.connect("clicked", self._handle_back)
        self._left_box.append(self._back_btn)

        center_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        center_box.set_hexpand(True)
        center_box.set_halign(Gtk.Align.CENTER)
        center_box.set_valign(Gtk.Align.CENTER)

        if LOGO_PATH.exists():
            logo = Gtk.Image.new_from_file(str(LOGO_PATH))
            logo.set_pixel_size(62)
            logo.set_halign(Gtk.Align.CENTER)
            logo.set_valign(Gtk.Align.CENTER)
            center_box.append(logo)
        else:
            fallback = Gtk.Label(label="Momen Pro")
            fallback.add_css_class("flow-step-title")
            center_box.append(fallback)

        right_spacer = Gtk.Box()
        right_spacer.set_size_request(86, -1)

        self.append(self._left_box)
        self.append(center_box)
        self.append(right_spacer)

        self.set_back_state(back_text=back_text, show_back=show_back)

    def _handle_back(self, _btn: Gtk.Button) -> None:
        if self._on_back is not None:
            self._on_back()

    def set_back_state(self, *, back_text: str = "Back", show_back: bool = True) -> None:
        self._back_label.set_text(back_text)
        self._chevron.set_visible(back_text != "Done")
        self._back_btn.set_visible(show_back and self._on_back is not None)


class _SegmentedTrack(Gtk.DrawingArea):
    """Continuous-scrubbing segmented progress bar rendered with Cairo."""

    def __init__(self, total_steps: int = TOTAL_STEPS) -> None:
        super().__init__()
        self.total_steps = total_steps
        self._position = 1.0
        self.set_hexpand(True)
        self.set_size_request(-1, 8)
        self.set_draw_func(self._on_draw)

    @property
    def position(self) -> float:
        return self._position

    def set_position(self, value: float) -> None:
        self._position = max(0.0, min(float(self.total_steps + 1), float(value)))
        self.queue_draw()

    def _on_draw(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        width: int,
        height: int,
    ) -> None:
        if width <= 4 or self.total_steps <= 0:
            return
        gap = 4.0
        bar_h = 3.5
        y = (height - bar_h) / 2.0
        seg_w = (width - gap * (self.total_steps - 1)) / self.total_steps
        if seg_w <= 1.0:
            return
        radius = bar_h / 2.0

        for idx in range(self.total_steps):
            x = idx * (seg_w + gap)
            # Track background (#DFDCD2)
            self._pill_path(cr, x, y, seg_w, bar_h, radius)
            cr.set_source_rgb(223 / 255.0, 220 / 255.0, 210 / 255.0)
            cr.fill()

            ratio = max(0.0, min(1.0, self._position - idx))
            if ratio > 0.001:
                fill_w = max(bar_h, seg_w * ratio)
                self._pill_path(cr, x, y, min(seg_w, fill_w), bar_h, radius)
                cr.set_source_rgb(8 / 255.0, 59 / 255.0, 50 / 255.0)
                cr.fill()

    @staticmethod
    def _pill_path(
        cr: cairo.Context, x: float, y: float, w: float, h: float, r: float
    ) -> None:
        r = min(r, w / 2.0, h / 2.0)
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2.0, math.pi / 2.0)
        cr.arc(x + r, y + r, r, math.pi / 2.0, 3.0 * math.pi / 2.0)
        cr.close_path()


class StepProgress(Gtk.Box):
    """Anchored step title, count label, and continuous 7-segment progress track."""

    def __init__(self, total_steps: int = TOTAL_STEPS) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        ensure_flow_css()
        self.total_steps = total_steps
        self.set_name("flow-progress")
        self.set_margin_start(20)
        self.set_margin_end(20)
        self.set_margin_top(2)
        self.set_margin_bottom(4)

        label_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        label_row.set_hexpand(True)

        self._title_stack = Gtk.Stack()
        self._title_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._title_stack.set_transition_duration(200)
        self._title_stack.set_hexpand(True)
        self._title_stack.set_halign(Gtk.Align.START)

        self._title_a = Gtk.Label()
        self._title_a.add_css_class("flow-progress-title")
        self._title_a.set_halign(Gtk.Align.START)

        self._title_b = Gtk.Label()
        self._title_b.add_css_class("flow-progress-title")
        self._title_b.set_halign(Gtk.Align.START)

        self._title_stack.add_named(self._title_a, "a")
        self._title_stack.add_named(self._title_b, "b")
        self._use_a = True

        self._count_label = Gtk.Label(label=f"1 of {total_steps}")
        self._count_label.add_css_class("flow-progress-count")
        self._count_label.set_halign(Gtk.Align.END)

        label_row.append(self._title_stack)
        label_row.append(self._count_label)
        self.append(label_row)

        self._track = _SegmentedTrack(total_steps=total_steps)
        self.append(self._track)

    @property
    def position(self) -> float:
        return self._track.position

    def set_labels(self, title: str, count_label: str, *, animate: bool = True) -> None:
        self._title_stack.set_transition_type(
            Gtk.StackTransitionType.CROSSFADE if animate else Gtk.StackTransitionType.NONE
        )
        self._title_stack.set_transition_duration(200 if animate else 0)
        upper = title.upper()
        active = self._title_a if self._use_a else self._title_b
        if active.get_text() != upper:
            self._use_a = not self._use_a
            nxt = self._title_a if self._use_a else self._title_b
            nxt_name = "a" if self._use_a else "b"
            nxt.set_text(upper)
            self._title_stack.set_visible_child_name(nxt_name)
        self._count_label.set_text(count_label)

    def set_progress(self, from_step: float, to_step: float, t: float) -> None:
        clamped_t = max(0.0, min(1.0, float(t)))
        self._track.set_position(from_step + (to_step - from_step) * clamped_t)


class BottomCTA(Gtk.Box):
    """Anchored primary CTA pill button with in-place cross-fading label."""

    def __init__(
        self,
        title: str = "Continue",
        *,
        on_press: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        ensure_flow_css()
        self._on_press = on_press
        self.set_name("flow-cta")
        self.set_margin_start(20)
        self.set_margin_end(20)
        self.set_margin_top(10)
        self.set_margin_bottom(20)

        self._button = Gtk.Button()
        self._button.add_css_class("flow-cta-pill")
        self._button.set_hexpand(True)
        self._button.connect("clicked", self._handle_click)

        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        inner.set_halign(Gtk.Align.CENTER)
        inner.set_valign(Gtk.Align.CENTER)

        self._label_stack = Gtk.Stack()
        self._label_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._label_stack.set_transition_duration(220)
        self._label_a = Gtk.Label(label=title)
        self._label_b = Gtk.Label(label=title)
        self._label_stack.add_named(self._label_a, "a")
        self._label_stack.add_named(self._label_b, "b")
        self._use_a = True
        self._current_title = title

        arrow = Gtk.Label(label="→")
        arrow.add_css_class("flow-cta-arrow")

        inner.append(self._label_stack)
        inner.append(arrow)
        self._button.set_child(inner)
        self.append(self._button)

    def _handle_click(self, _btn: Gtk.Button) -> None:
        if self._on_press is not None:
            self._on_press()

    def set_label(
        self, title: str, *, button_name: str | None = None, animate: bool = True
    ) -> None:
        self._label_stack.set_transition_type(
            Gtk.StackTransitionType.CROSSFADE if animate else Gtk.StackTransitionType.NONE
        )
        self._label_stack.set_transition_duration(220 if animate else 0)
        if button_name:
            self._button.set_name(button_name)
        if title == self._current_title:
            return
        self._current_title = title
        self._use_a = not self._use_a
        nxt = self._label_a if self._use_a else self._label_b
        nxt_name = "a" if self._use_a else "b"
        nxt.set_text(title)
        self._label_stack.set_visible_child_name(nxt_name)

    @property
    def current_label(self) -> str:
        return self._current_title

    @property
    def button(self) -> Gtk.Button:
        return self._button


class StageBeat(Gtk.Box):
    """Staggered arrival beat inside a Step (beat=1 settles immediately; beat=2 lags)."""

    STAGGER = 0.18

    def __init__(self, *, beat: int = 2, spacing: int = 10) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        self.beat = beat
        self.set_hexpand(True)

    def set_reveal(self, t: float) -> None:
        """Apply staggered opacity reveal from flight progress t in [0, 1]."""
        if self.beat == 1:
            self.set_opacity(1.0)
            return
        if t >= 1.0:
            self.set_opacity(1.0)
            return
        if t <= self.STAGGER:
            self.set_opacity(0.0)
            return
        p = (t - self.STAGGER) / (1.0 - self.STAGGER)
        self.set_opacity(max(0.0, min(1.0, p)))
