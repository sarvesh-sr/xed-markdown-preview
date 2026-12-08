"""WebKit2-based Markdown preview widget for Xed's right-hand split pane."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Optional
from urllib.parse import urlparse

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gtk, WebKit2  # noqa: E402


_RESOURCES_DIR = Path(__file__).resolve().parent / "resources"
_BG_VAR_RE = re.compile(r"--md-bg:\s*(#[0-9a-fA-F]{3,6})\s*;")


class PreviewPane(Gtk.Box):
    """Encapsulates a WebKit2.WebView configured for live Markdown preview."""

    def __init__(self, window: Optional[Gtk.Window] = None) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._window = window
        self._template_html = (_RESOURCES_DIR / "template.html").read_text(encoding="utf-8")
        self._base_css = (_RESOURCES_DIR / "base.css").read_text(encoding="utf-8")

        self._loaded = False
        self._current_base_uri: Optional[str] = None
        self._last_html: str = ""
        self._last_theme_css: str = ""
        self._pending_html: Optional[str] = None
        self._pending_theme_css: Optional[str] = None

        settings = WebKit2.Settings()
        settings.set_enable_javascript(True)
        settings.set_enable_developer_extras(False)
        settings.set_allow_file_access_from_file_urls(False)
        settings.set_allow_universal_access_from_file_urls(False)
        settings.set_enable_page_cache(False)

        self._webview = WebKit2.WebView.new_with_settings(settings)
        self._webview.set_hexpand(True)
        self._webview.set_vexpand(True)
        self._webview.connect("load-changed", self._on_load_changed)
        self._webview.connect("decide-policy", self._on_decide_policy)

        self.pack_start(self._webview, True, True, 0)
        self.set_size_request(260, -1)
        self.show_all()

    def update_content(self, body_html: str, theme_css: str, base_uri: Optional[str]) -> None:
        """Render or incrementally update Markdown HTML and theme CSS."""
        normalized_base = base_uri or "file:///"
        self._sync_webview_background(theme_css)

        if normalized_base != self._current_base_uri:
            self._loaded = False
            self._current_base_uri = normalized_base
            self._last_html = body_html
            self._last_theme_css = theme_css
            self._pending_html = None
            self._pending_theme_css = None

            full_html = (
                self._template_html.replace("__BASE_CSS__", self._base_css)
                .replace("__THEME_CSS__", theme_css)
                .replace("__INITIAL_HTML__", body_html)
            )
            self._webview.load_html(full_html, normalized_base)
            return

        if not self._loaded:
            self._pending_html = body_html
            self._pending_theme_css = theme_css
            return

        if theme_css != self._last_theme_css:
            self._last_theme_css = theme_css
            self._eval_js(f"window.__xedMdPreview.setThemeCss({json.dumps(theme_css)});")

        if body_html != self._last_html:
            self._last_html = body_html
            self._eval_js(f"window.__xedMdPreview.setContent({json.dumps(body_html)});")

    def update_theme(self, theme_css: str) -> None:
        """Update theme CSS without re-rendering Markdown."""
        self._sync_webview_background(theme_css)
        if theme_css == self._last_theme_css:
            return
        self._last_theme_css = theme_css
        if self._loaded:
            self._eval_js(f"window.__xedMdPreview.setThemeCss({json.dumps(theme_css)});")
        else:
            self._pending_theme_css = theme_css

    def scroll_to_line(self, line: int) -> None:
        """Scroll preview to the element nearest the given 1-based editor line."""
        if self._loaded and line > 0:
            self._eval_js(f"window.__xedMdPreview.scrollToLine({int(line)});")

    def _sync_webview_background(self, theme_css: str) -> None:
        match = _BG_VAR_RE.search(theme_css)
        if not match:
            return
        rgba = Gdk.RGBA()
        if rgba.parse(match.group(1)):
            self._webview.set_background_color(rgba)

    def _eval_js(self, script: str) -> None:
        if hasattr(self._webview, "evaluate_javascript"):
            self._webview.evaluate_javascript(script, -1, None, None, None, None, None)
        else:
            self._webview.run_javascript(script, None, None, None)

    def _on_load_changed(self, _webview: WebKit2.WebView, load_event: WebKit2.LoadEvent) -> None:
        if load_event != WebKit2.LoadEvent.FINISHED:
            return
        self._loaded = True
        if self._pending_theme_css is not None:
            css = self._pending_theme_css
            self._pending_theme_css = None
            self._last_theme_css = css
            self._eval_js(f"window.__xedMdPreview.setThemeCss({json.dumps(css)});")
        if self._pending_html is not None:
            html_str = self._pending_html
            self._pending_html = None
            self._last_html = html_str
            self._eval_js(f"window.__xedMdPreview.setContent({json.dumps(html_str)});")

    def _on_decide_policy(
        self,
        _webview: WebKit2.WebView,
        decision: WebKit2.PolicyDecision,
        decision_type: WebKit2.PolicyDecisionType,
    ) -> bool:
        if decision_type not in (
            WebKit2.PolicyDecisionType.NAVIGATION_ACTION,
            WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION,
        ):
            return False

        action = decision.get_navigation_action()
        request = action.get_request()
        uri = request.get_uri() or ""
        nav_type = action.get_navigation_type()

        # Allow initial load_html navigation
        if nav_type == WebKit2.NavigationType.OTHER and uri == (self._current_base_uri or "about:blank"):
            return False

        parsed = urlparse(uri)
        base_no_frag = (self._current_base_uri or "").split("#", 1)[0]
        uri_no_frag = uri.split("#", 1)[0]

        # Handle in-document #anchor jumps smoothly via JS
        if parsed.fragment and (uri_no_frag == base_no_frag or uri.startswith("#")):
            decision.ignore()
            self._eval_js(f"window.__xedMdPreview.scrollToAnchor({json.dumps(parsed.fragment)});")
            return True

        # Open external links or clicked local links outside the preview pane
        if nav_type == WebKit2.NavigationType.LINK_CLICKED or parsed.scheme in ("http", "https", "mailto"):
            decision.ignore()
            if uri:
                Gtk.show_uri_on_window(self._window, uri, Gtk.get_current_event_time())
            return True

        return False
