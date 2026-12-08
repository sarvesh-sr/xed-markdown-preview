"""Theme resolver mapping GTK StyleContext + GtkSource.StyleScheme to CSS."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Optional, Tuple

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkSource", "4")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, Gtk, GtkSource, Pango  # noqa: E402

from pygments.formatters import HtmlFormatter  # noqa: E402
from pygments.style import Style  # noqa: E402
from pygments.token import Comment, Error, Generic, Keyword, Name, Number, Operator, String, Token  # noqa: E402


EDITOR_SCHEMA_ID = "org.x.editor.preferences.editor"
_HEX_6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_HEX_3_RE = re.compile(r"^#[0-9a-fA-F]{3}$")


@dataclass(frozen=True)
class PaletteColors:
    bg: str
    fg: str
    muted_fg: str
    border: str
    surface: str
    code_bg: str
    code_fg: str
    heading: str
    link: str
    blockquote_border: str
    blockquote_fg: str
    selection_bg: str
    selection_fg: str


def normalize_hex_color(value: Optional[str]) -> Optional[str]:
    """Convert any GTK/Pango/CSS color string into '#rrggbb', or None if invalid/transparent."""
    if not value:
        return None
    val = value.strip()
    if _HEX_6_RE.match(val):
        return val.lower()
    if _HEX_3_RE.match(val):
        r, g, b = val[1], val[2], val[3]
        return f"#{r}{r}{g}{g}{b}{b}".lower()
    if val.startswith("#rgba("):
        val = val[1:]

    rgba = Gdk.RGBA()
    if rgba.parse(val):
        if rgba.alpha <= 0.05:
            return None
        r = max(0, min(255, round(rgba.red * 255)))
        g = max(0, min(255, round(rgba.green * 255)))
        b = max(0, min(255, round(rgba.blue * 255)))
        return f"#{r:02x}{g:02x}{b:02x}"
    return None


def _rgba_to_hex(rgba: Gdk.RGBA) -> Optional[str]:
    if rgba.alpha <= 0.05:
        return None
    r = max(0, min(255, round(rgba.red * 255)))
    g = max(0, min(255, round(rgba.green * 255)))
    b = max(0, min(255, round(rgba.blue * 255)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def blend_hex(c1: str, c2: str, ratio_c2: float) -> str:
    """Blend c1 toward c2 by ratio_c2 in [0.0, 1.0]."""
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    t = max(0.0, min(1.0, ratio_c2))
    r = round(r1 * (1.0 - t) + r2 * t)
    g = round(g1 * (1.0 - t) + g2 * t)
    b = round(b1 * (1.0 - t) + b2 * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def relative_luminance(hex_color: str) -> float:
    """Compute WCAG relative luminance in [0.0, 1.0]."""
    r, g, b = [c / 255.0 for c in _hex_to_rgb(hex_color)]

    def lin(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def is_dark_color(hex_color: str) -> bool:
    return relative_luminance(hex_color) < 0.4


def parse_pango_font(font_str: Optional[str]) -> Tuple[str, str]:
    """Return (css_font_family, css_font_size) from a Pango font string."""
    if not font_str:
        return '"Monospace", monospace', "15px"
    desc = Pango.FontDescription.from_string(font_str)
    family = desc.get_family() or "Monospace"
    size_pts = desc.get_size() / Pango.SCALE if desc.get_size() > 0 else 12
    # Convert pt to px (~96 DPI -> 1.333x), keeping readable body size
    px = max(11, round(size_pts * 1.25))
    safe_family = family.replace('"', '\\"')
    return f'"{safe_family}", monospace', f"{px}px"


def _lookup_style_color(ctx: Optional[Gtk.StyleContext], *names: str) -> Optional[str]:
    if ctx is None:
        return None
    for name in names:
        found, rgba = ctx.lookup_color(name)
        if found:
            hex_val = _rgba_to_hex(rgba)
            if hex_val:
                return hex_val
    return None


def _style_prop(scheme: Optional[GtkSource.StyleScheme], style_id: str) -> Optional[GtkSource.Style]:
    if scheme is None:
        return None
    return scheme.get_style(style_id)


def _format_pygments_rule(
    scheme: Optional[GtkSource.StyleScheme],
    style_ids: Tuple[str, ...],
    fallback_fg: Optional[str] = None,
) -> str:
    """Build a Pygments style string like 'bold italic #rrggbb' from GtkSource styles."""
    fg: Optional[str] = None
    bg: Optional[str] = None
    bold = False
    italic = False
    underline = False

    for sid in style_ids:
        st = _style_prop(scheme, sid)
        if st is None:
            continue
        if fg is None and st.props.foreground_set:
            fg = normalize_hex_color(st.props.foreground)
        if bg is None and st.props.background_set:
            bg = normalize_hex_color(st.props.background)
        if st.props.bold_set and st.props.bold:
            bold = True
        if st.props.italic_set and st.props.italic:
            italic = True
        if st.props.underline_set and st.props.underline:
            underline = True
        if fg is not None:
            break

    if fg is None:
        fg = fallback_fg

    parts = []
    if bold:
        parts.append("bold")
    if italic:
        parts.append("italic")
    if underline:
        parts.append("underline")
    if fg:
        parts.append(fg)
    if bg:
        parts.append(f"bg:{bg}")
    return " ".join(parts)


def build_pygments_css(
    scheme: Optional[GtkSource.StyleScheme], default_fg: str, default_bg: str
) -> str:
    """Generate Pygments CSS classes matched to the active GtkSource.StyleScheme."""
    token_map: Dict[object, str] = {
        Token: default_fg,
        Comment: _format_pygments_rule(scheme, ("def:comment",), blend_hex(default_fg, default_bg, 0.45)),
        Comment.Hashbang: _format_pygments_rule(scheme, ("def:shebang", "def:comment")),
        Comment.Preproc: _format_pygments_rule(scheme, ("def:preprocessor", "def:comment")),
        Comment.Special: _format_pygments_rule(scheme, ("def:doc-comment-element", "def:comment")),
        Keyword: _format_pygments_rule(scheme, ("def:keyword", "def:statement")),
        Keyword.Constant: _format_pygments_rule(scheme, ("def:constant", "def:keyword", "def:statement")),
        Keyword.Type: _format_pygments_rule(scheme, ("def:type", "def:keyword")),
        Operator: _format_pygments_rule(scheme, ("def:operator", "def:statement")),
        Operator.Word: _format_pygments_rule(scheme, ("def:keyword", "def:statement")),
        Name.Builtin: _format_pygments_rule(scheme, ("def:builtin", "def:type", "def:identifier")),
        Name.Function: _format_pygments_rule(scheme, ("def:function", "def:identifier")),
        Name.Class: _format_pygments_rule(scheme, ("def:type", "def:identifier")),
        Name.Namespace: _format_pygments_rule(scheme, ("def:preprocessor", "def:identifier")),
        Name.Decorator: _format_pygments_rule(scheme, ("def:preprocessor", "def:special-char")),
        Name.Constant: _format_pygments_rule(scheme, ("def:constant",)),
        Name.Variable: _format_pygments_rule(scheme, ("def:identifier", "sh:variable")),
        Name.Tag: _format_pygments_rule(scheme, ("xml:tags", "def:type", "def:statement")),
        Name.Attribute: _format_pygments_rule(scheme, ("xml:attribute-name", "def:identifier")),
        String: _format_pygments_rule(scheme, ("def:string", "def:constant")),
        String.Doc: _format_pygments_rule(scheme, ("def:doc-comment-element", "def:comment", "def:string")),
        String.Escape: _format_pygments_rule(scheme, ("def:special-char", "def:constant")),
        Number: _format_pygments_rule(scheme, ("def:number", "def:decimal", "def:floating-point", "def:constant")),
        Generic.Heading: _format_pygments_rule(scheme, ("def:heading",)),
        Generic.Subheading: _format_pygments_rule(scheme, ("def:heading",)),
        Generic.Emph: _format_pygments_rule(scheme, ("def:emphasis",)),
        Generic.Strong: _format_pygments_rule(scheme, ("def:strong-emphasis",)),
        Generic.Inserted: _format_pygments_rule(scheme, ("diff:added-line", "def:type")),
        Generic.Deleted: _format_pygments_rule(scheme, ("diff:removed-line", "def:statement")),
        Error: _format_pygments_rule(scheme, ("def:error",)),
    }

    cleaned_styles = {tok: spec for tok, spec in token_map.items() if spec}

    dynamic_style = type(
        "XedDynamicGtkSourceStyle",
        (Style,),
        {
            "background_color": default_bg,
            "default_style": default_fg,
            "styles": cleaned_styles,
        },
    )

    formatter = HtmlFormatter(style=dynamic_style, cssclass="highlight")
    return formatter.get_style_defs(".markdown-body .code-block .highlight")


def resolve_palette(
    scheme: Optional[GtkSource.StyleScheme],
    view_ctx: Optional[Gtk.StyleContext] = None,
    window_ctx: Optional[Gtk.StyleContext] = None,
    prefer_dark: bool = False,
) -> PaletteColors:
    """Resolve theme colors from GtkSource.StyleScheme + GTK StyleContext."""
    default_light_bg, default_light_fg = "#ffffff", "#2e3436"
    default_dark_bg, default_dark_fg = "#2b2b2b", "#eeeeec"

    gtk_bg = (
        _lookup_style_color(view_ctx, "theme_base_color", "base_color", "theme_bg_color", "bg_color")
        or _lookup_style_color(window_ctx, "theme_base_color", "theme_bg_color")
    )
    if gtk_bg is None and view_ctx is not None:
        gtk_bg = _rgba_to_hex(view_ctx.get_background_color(Gtk.StateFlags.NORMAL))

    gtk_fg = (
        _lookup_style_color(view_ctx, "theme_text_color", "text_color", "theme_fg_color", "fg_color")
        or _lookup_style_color(window_ctx, "theme_text_color", "theme_fg_color")
    )
    if gtk_fg is None and view_ctx is not None:
        gtk_fg = _rgba_to_hex(view_ctx.get_color(Gtk.StateFlags.NORMAL))

    if gtk_bg is None:
        gtk_bg = default_dark_bg if prefer_dark else default_light_bg
    if gtk_fg is None:
        gtk_fg = default_dark_fg if is_dark_color(gtk_bg) else default_light_fg

    text_style = _style_prop(scheme, "text")
    scheme_bg = (
        normalize_hex_color(text_style.props.background)
        if text_style and text_style.props.background_set
        else None
    )
    scheme_fg = (
        normalize_hex_color(text_style.props.foreground)
        if text_style and text_style.props.foreground_set
        else None
    )

    bg = scheme_bg or gtk_bg
    fg = scheme_fg or gtk_fg
    dark = is_dark_color(bg)

    # Ensure readable contrast if a scheme set only fg or bg against GTK theme
    if is_dark_color(fg) == dark:
        fg = default_dark_fg if dark else default_light_fg

    muted_fg = blend_hex(fg, bg, 0.35)
    border = (
        _lookup_style_color(window_ctx, "borders")
        or _lookup_style_color(view_ctx, "borders")
        or blend_hex(bg, fg, 0.16)
    )
    if is_dark_color(border) == dark and abs(relative_luminance(border) - relative_luminance(bg)) < 0.04:
        border = blend_hex(bg, fg, 0.18)

    surface = blend_hex(bg, fg, 0.05 if not dark else 0.07)

    # Only adopt scheme's current-line for code_bg if scheme owns its text background
    # or its luminance aligns with the active light/dark polarity.
    code_bg = blend_hex(bg, fg, 0.045 if not dark else 0.08)
    cur_line = _style_prop(scheme, "current-line")
    if cur_line and cur_line.props.background_set:
        cur_bg = normalize_hex_color(cur_line.props.background)
        if cur_bg and (scheme_bg is not None or is_dark_color(cur_bg) == dark):
            code_bg = cur_bg

    inline_code_style = _style_prop(scheme, "def:inline-code") or _style_prop(
        scheme, "def:preformatted-section"
    )
    code_fg = (
        normalize_hex_color(inline_code_style.props.foreground)
        if inline_code_style and inline_code_style.props.foreground_set
        else None
    ) or fg

    heading_style = _style_prop(scheme, "def:heading")
    heading = (
        normalize_hex_color(heading_style.props.foreground)
        if heading_style and heading_style.props.foreground_set
        else None
    ) or fg

    sel_bg = (
        _lookup_style_color(view_ctx, "theme_selected_bg_color", "selected_bg_color")
        or _lookup_style_color(window_ctx, "theme_selected_bg_color", "selected_bg_color")
        or ("#5294e2" if dark else "#3584e4")
    )
    sel_fg = (
        _lookup_style_color(view_ctx, "theme_selected_fg_color", "selected_fg_color")
        or _lookup_style_color(window_ctx, "theme_selected_fg_color", "selected_fg_color")
        or "#ffffff"
    )

    link_style = _style_prop(scheme, "def:link-text") or _style_prop(scheme, "def:net-address")
    link = (
        (
            normalize_hex_color(link_style.props.foreground)
            if link_style and link_style.props.foreground_set
            else None
        )
        or _lookup_style_color(view_ctx, "link_color")
        or _lookup_style_color(window_ctx, "link_color")
        or sel_bg
    )
    # Keep link readable if scheme's link color clashes with background
    if abs(relative_luminance(link) - relative_luminance(bg)) < 0.08:
        link = "#729fcf" if dark else "#1b6acb"

    blockquote_border = blend_hex(border, link, 0.35)
    blockquote_fg = muted_fg

    return PaletteColors(
        bg=bg,
        fg=fg,
        muted_fg=muted_fg,
        border=border,
        surface=surface,
        code_bg=code_bg,
        code_fg=code_fg,
        heading=heading,
        link=link,
        blockquote_border=blockquote_border,
        blockquote_fg=blockquote_fg,
        selection_bg=sel_bg,
        selection_fg=sel_fg,
    )


class ThemeManager:
    """Resolves complete CSS (custom variables + Pygments styles) for Xed documents."""

    def __init__(self) -> None:
        schema_source = Gio.SettingsSchemaSource.get_default()
        if schema_source and schema_source.lookup(EDITOR_SCHEMA_ID, True):
            self.editor_settings: Optional[Gio.Settings] = Gio.Settings.new(EDITOR_SCHEMA_ID)
        else:
            self.editor_settings = None
        self._scheme_manager = GtkSource.StyleSchemeManager.get_default()

    def get_active_scheme(self, doc: Optional[GtkSource.Buffer] = None) -> Optional[GtkSource.StyleScheme]:
        if doc is not None:
            scheme = doc.get_style_scheme()
            if scheme is not None:
                return scheme
        if self.editor_settings is not None:
            scheme_id = self.editor_settings.get_string("scheme")
            if scheme_id:
                scheme = self._scheme_manager.get_scheme(scheme_id)
                if scheme is not None:
                    return scheme
        return self._scheme_manager.get_scheme("xed")

    def get_editor_preferences(self) -> Tuple[bool, str, int]:
        """Return (prefer_dark, editor_font_str, tabs_size)."""
        if self.editor_settings is None:
            return False, "Monospace 12", 4
        prefer_dark = self.editor_settings.get_boolean("prefer-dark-theme")
        use_default = self.editor_settings.get_boolean("use-default-font")
        editor_font = "Monospace 12" if use_default else self.editor_settings.get_string("editor-font")
        tabs_size = self.editor_settings.get_uint("tabs-size") or 4
        return prefer_dark, editor_font, tabs_size

    def build_theme_css(
        self,
        doc: Optional[GtkSource.Buffer] = None,
        view: Optional[Gtk.Widget] = None,
        window: Optional[Gtk.Widget] = None,
    ) -> str:
        """Build CSS string combining GTK theme, font settings, and GtkSource.StyleScheme."""
        scheme = self.get_active_scheme(doc)
        prefer_dark, editor_font, tabs_size = self.get_editor_preferences()

        view_ctx = view.get_style_context() if view is not None else None
        window_ctx = window.get_style_context() if window is not None else None

        palette = resolve_palette(
            scheme=scheme,
            view_ctx=view_ctx,
            window_ctx=window_ctx,
            prefer_dark=prefer_dark,
        )
        mono_font, font_size = parse_pango_font(editor_font)
        pygments_css = build_pygments_css(scheme, default_fg=palette.fg, default_bg=palette.code_bg)

        css_vars = f""":root {{
  --md-bg: {palette.bg};
  --md-fg: {palette.fg};
  --md-muted-fg: {palette.muted_fg};
  --md-border: {palette.border};
  --md-surface: {palette.surface};
  --md-code-bg: {palette.code_bg};
  --md-code-fg: {palette.code_fg};
  --md-heading: {palette.heading};
  --md-link: {palette.link};
  --md-blockquote-border: {palette.blockquote_border};
  --md-blockquote-fg: {palette.blockquote_fg};
  --md-selection-bg: {palette.selection_bg};
  --md-selection-fg: {palette.selection_fg};
  --md-mono-font: {mono_font};
  --md-font-size: {font_size};
  --md-tab-size: {tabs_size};
}}"""
        return f"{css_vars}\n\n{pygments_css}\n"
