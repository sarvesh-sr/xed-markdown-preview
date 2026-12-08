"""Xed WindowActivatable plugin for live theme-matched Markdown preview."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Optional

import gi

gi.require_version("GLib", "2.0")
gi.require_version("GObject", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Xed", "1.0")
from gi.repository import GLib, GObject, Gtk, Xed  # noqa: E402

from .preview_pane import PreviewPane  # noqa: E402
from .renderer import MarkdownRenderer  # noqa: E402
from .theme import ThemeManager  # noqa: E402


_MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown", ".mdown", ".mkd", ".mkdn", ".mdwn", ".mdtxt"})
_ICON_CANDIDATES = ("xsi-view-right-pane-symbolic", "xsi-view-dual-symbolic", "view-dual-symbolic")


def _resolve_toolbar_icon() -> str:
    theme = Gtk.IconTheme.get_default()
    if theme is not None:
        for name in _ICON_CANDIDATES:
            if theme.has_icon(name):
                return name
    return _ICON_CANDIDATES[-1]

_UI_XML = """<ui>
  <menubar name="MenuBar">
    <menu name="ViewMenu" action="View">
      <placeholder name="ViewOps_1">
        <menuitem name="MarkdownPreviewMenuItem" action="MarkdownPreviewToggle"/>
      </placeholder>
    </menu>
  </menubar>
</ui>"""


def is_markdown_document(doc: Optional[Xed.Document]) -> bool:
    """Return True for Markdown files or untitled/plain buffers."""
    if doc is None:
        return False
    lang = doc.get_language()
    if lang is not None and lang.get_id() == "markdown":
        return True
    location = doc.get_location()
    if location is None:
        # Allow live previewing scratch / unsaved buffers as Markdown
        return lang is None
    path = location.get_path() or location.get_uri() or ""
    return Path(path).suffix.lower() in _MARKDOWN_EXTENSIONS


def get_document_base_uri(doc: Optional[Xed.Document]) -> str:
    """Return a directory file:// URI for resolving relative image paths."""
    if doc is None:
        return "file:///"
    location = doc.get_location()
    if location is None:
        return "file:///"
    parent = location.get_parent()
    if parent is None:
        return "file:///"
    uri = parent.get_uri()
    return uri if uri.endswith("/") else f"{uri}/"


class MarkdownPreviewPlugin(GObject.Object, Xed.WindowActivatable):
    """Adds a right-hand Markdown preview split pane and toolbar toggle to Xed."""

    __gtype_name__ = "MarkdownPreviewPlugin"
    window = GObject.Property(type=Xed.Window)

    def __init__(self) -> None:
        super().__init__()
        self._renderer = MarkdownRenderer()
        self._theme_manager = ThemeManager()

        self._action_group: Optional[Gtk.ActionGroup] = None
        self._toggle_action: Optional[Gtk.ToggleAction] = None
        self._ui_id: int = 0

        self._toolbar_box: Optional[Gtk.Box] = None
        self._toolbar_sep: Optional[Gtk.Separator] = None
        self._toolbar_group: Optional[Gtk.Box] = None
        self._toolbar_button: Optional[Gtk.ToggleButton] = None
        self._toolbar_btn_handler: int = 0
        self._syncing_toggle = False

        self._preview_paned: Optional[Gtk.Paned] = None
        self._parent_paned: Optional[Gtk.Paned] = None
        self._editor_container: Optional[Gtk.Widget] = None
        self._preview_pane: Optional[PreviewPane] = None
        self._initial_split_applied = False

        self._active_doc: Optional[Xed.Document] = None
        self._active_view: Optional[Xed.View] = None
        self._active_vadj: Optional[Gtk.Adjustment] = None

        self._doc_handlers: list[int] = []
        self._view_handlers: list[int] = []
        self._vadj_handler: int = 0
        self._window_handlers: list[int] = []
        self._settings_handler: int = 0
        self._gtk_settings_handlers: list[int] = []

        self._render_timeout_id: int = 0
        self._scroll_timeout_id: int = 0

    def do_activate(self) -> None:
        self._insert_ui()
        self._mount_split_pane()

        self._window_handlers = [
            self.window.connect("active-tab-changed", self._on_active_tab_changed),
            self.window.connect("style-updated", self._on_theme_changed),
        ]

        if self._theme_manager.editor_settings is not None:
            self._settings_handler = self._theme_manager.editor_settings.connect(
                "changed", self._on_editor_settings_changed
            )

        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            self._gtk_settings_handlers = [
                gtk_settings.connect("notify::gtk-theme-name", self._on_theme_changed),
                gtk_settings.connect(
                    "notify::gtk-application-prefer-dark-theme", self._on_theme_changed
                ),
            ]

        self._bind_active_tab()
        self.do_update_state()

    def do_deactivate(self) -> None:
        self._cancel_timers()
        self._unbind_active_tab()

        for hid in self._window_handlers:
            if self.window.handler_is_connected(hid):
                self.window.disconnect(hid)
        self._window_handlers.clear()

        if self._settings_handler and self._theme_manager.editor_settings is not None:
            if self._theme_manager.editor_settings.handler_is_connected(self._settings_handler):
                self._theme_manager.editor_settings.disconnect(self._settings_handler)
            self._settings_handler = 0

        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            for hid in self._gtk_settings_handlers:
                if gtk_settings.handler_is_connected(hid):
                    gtk_settings.disconnect(hid)
        self._gtk_settings_handlers.clear()

        self._unmount_split_pane()
        self._remove_ui()

    def do_update_state(self) -> None:
        has_doc = self.window.get_active_document() is not None
        if self._action_group is not None:
            self._action_group.set_sensitive(has_doc)
        if self._toolbar_button is not None:
            self._toolbar_button.set_sensitive(has_doc)

    # ------------------------------------------------------------------
    # Toolbar & Menu UI
    # ------------------------------------------------------------------
    def _insert_ui(self) -> None:
        manager = self.window.get_ui_manager()
        self._action_group = Gtk.ActionGroup(name="XedMarkdownPreviewActions")

        icon_name = _resolve_toolbar_icon()
        toggle = Gtk.ToggleAction(
            name="MarkdownPreviewToggle",
            label="_Markdown Preview",
            tooltip="Toggle Markdown Preview (Ctrl+Shift+M)",
            stock_id=None,
        )
        toggle.set_icon_name(icon_name)
        toggle.set_is_important(False)
        toggle.connect("toggled", self._on_preview_toggled)

        self._toggle_action = toggle
        self._action_group.add_action_with_accel(toggle, "<Ctrl><Shift>M")
        manager.insert_action_group(self._action_group, -1)
        self._ui_id = manager.add_ui_from_string(_UI_XML)
        manager.ensure_update()

        self._insert_toolbar_button(icon_name)

    def _find_primary_toolbar_box(self) -> Optional[Gtk.Box]:
        def find_toolbar(widget: Gtk.Widget) -> Optional[Gtk.Toolbar]:
            if isinstance(widget, Gtk.Toolbar):
                return widget
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    found = find_toolbar(child)
                    if found is not None:
                        return found
            return None

        toolbar = find_toolbar(self.window)
        if toolbar is None:
            return None
        for item in toolbar.get_children():
            if isinstance(item, Gtk.ToolItem):
                child = item.get_child()
                if isinstance(child, Gtk.Box):
                    return child
        return None

    def _insert_toolbar_button(self, icon_name: str) -> None:
        toolbar_box = self._find_primary_toolbar_box()
        if toolbar_box is None:
            return

        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        btn = Gtk.ToggleButton()
        btn.set_relief(Gtk.ReliefStyle.NONE)
        ctx = btn.get_style_context()
        ctx.add_class("flat")
        ctx.add_class("image-button")
        btn.set_tooltip_text("Toggle Markdown Preview (Ctrl+Shift+M)")
        image = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.MENU)
        btn.add(image)

        self._toolbar_btn_handler = btn.connect("toggled", self._on_toolbar_button_toggled)
        group.pack_start(btn, False, False, 0)

        toolbar_box.pack_start(sep, False, False, 0)
        toolbar_box.pack_start(group, False, False, 0)
        sep.show()
        group.show_all()

        self._toolbar_box = toolbar_box
        self._toolbar_sep = sep
        self._toolbar_group = group
        self._toolbar_button = btn

    def _remove_toolbar_button(self) -> None:
        if self._toolbar_button is not None and self._toolbar_btn_handler:
            if self._toolbar_button.handler_is_connected(self._toolbar_btn_handler):
                self._toolbar_button.disconnect(self._toolbar_btn_handler)
            self._toolbar_btn_handler = 0
        if self._toolbar_box is not None:
            if self._toolbar_sep is not None and self._toolbar_sep.get_parent() == self._toolbar_box:
                self._toolbar_box.remove(self._toolbar_sep)
                self._toolbar_sep.destroy()
            if self._toolbar_group is not None and self._toolbar_group.get_parent() == self._toolbar_box:
                self._toolbar_box.remove(self._toolbar_group)
                self._toolbar_group.destroy()
        self._toolbar_box = None
        self._toolbar_sep = None
        self._toolbar_group = None
        self._toolbar_button = None

    def _remove_ui(self) -> None:
        self._remove_toolbar_button()
        manager = self.window.get_ui_manager()
        if self._ui_id:
            manager.remove_ui(self._ui_id)
            self._ui_id = 0
        if self._action_group is not None:
            manager.remove_action_group(self._action_group)
            self._action_group = None
            self._toggle_action = None
        manager.ensure_update()

    # ------------------------------------------------------------------
    # Right-hand Split Pane Management
    # ------------------------------------------------------------------
    def _mount_split_pane(self) -> None:
        bottom_panel = self.window.get_bottom_panel()
        parent_paned = bottom_panel.get_parent() if bottom_panel else None
        if not isinstance(parent_paned, Gtk.Paned):
            return

        editor_widget = parent_paned.get_child1()
        if editor_widget is None:
            return

        self._parent_paned = parent_paned
        self._editor_container = editor_widget

        preview_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        preview_paned.set_wide_handle(True)
        preview_pane = PreviewPane(window=self.window)
        preview_pane.set_no_show_all(True)
        preview_pane.hide()

        parent_paned.remove(editor_widget)
        preview_paned.pack1(editor_widget, resize=True, shrink=False)
        preview_paned.pack2(preview_pane, resize=True, shrink=False)
        parent_paned.pack1(preview_paned, resize=True, shrink=False)
        preview_paned.show()

        self._preview_paned = preview_paned
        self._preview_pane = preview_pane

    def _unmount_split_pane(self) -> None:
        if self._preview_paned is None or self._parent_paned is None or self._editor_container is None:
            return

        editor = self._editor_container
        preview = self._preview_pane
        preview_paned = self._preview_paned
        parent_paned = self._parent_paned

        if preview is not None:
            preview_paned.remove(preview)
            preview.destroy()

        if editor.get_parent() == preview_paned:
            preview_paned.remove(editor)
        if preview_paned.get_parent() == parent_paned:
            parent_paned.remove(preview_paned)
        preview_paned.destroy()

        parent_paned.pack1(editor, resize=True, shrink=False)
        editor.show()

        self._preview_paned = None
        self._preview_pane = None
        self._parent_paned = None
        self._editor_container = None
        self._initial_split_applied = False

    def _is_preview_visible(self) -> bool:
        return bool(self._toggle_action and self._toggle_action.get_active())

    def _on_toolbar_button_toggled(self, button: Gtk.ToggleButton) -> None:
        if self._syncing_toggle or self._toggle_action is None:
            return
        self._syncing_toggle = True
        try:
            self._toggle_action.set_active(button.get_active())
        finally:
            self._syncing_toggle = False

    def _on_preview_toggled(self, action: Gtk.ToggleAction) -> None:
        if self._toolbar_button is not None and not self._syncing_toggle:
            self._syncing_toggle = True
            try:
                self._toolbar_button.set_active(action.get_active())
            finally:
                self._syncing_toggle = False

        if self._preview_pane is None or self._preview_paned is None:
            return

        if action.get_active():
            self._preview_pane.show()
            if not self._initial_split_applied:
                self._initial_split_applied = True
                GLib.idle_add(self._set_default_split_position)
            self._render_now()
            self._sync_scroll_now()
        else:
            self._cancel_timers()
            self._preview_pane.hide()

    def _set_default_split_position(self) -> bool:
        if self._preview_paned is not None:
            width = self._preview_paned.get_allocated_width()
            if width > 400:
                self._preview_paned.set_position(width // 2)
        return False

    # ------------------------------------------------------------------
    # Active Tab / Document / Theme Tracking
    # ------------------------------------------------------------------
    def _on_active_tab_changed(self, _window: Xed.Window, _tab: Xed.Tab) -> None:
        self._bind_active_tab()
        self.do_update_state()
        if self._is_preview_visible():
            self._render_now()
            self._sync_scroll_now()

    def _bind_active_tab(self) -> None:
        self._unbind_active_tab()
        doc = self.window.get_active_document()
        view = self.window.get_active_view()

        self._active_doc = doc
        self._active_view = view

        if doc is not None:
            self._doc_handlers = [
                doc.connect("changed", self._on_document_changed),
                doc.connect("notify::style-scheme", self._on_theme_changed),
                doc.connect("notify::language", self._on_document_changed),
            ]

        if view is not None:
            self._view_handlers = [
                view.connect("style-updated", self._on_theme_changed),
            ]
            vadj = view.get_vadjustment()
            if vadj is not None:
                self._active_vadj = vadj
                self._vadj_handler = vadj.connect("value-changed", self._on_view_scrolled)

    def _unbind_active_tab(self) -> None:
        if self._active_doc is not None:
            for hid in self._doc_handlers:
                if self._active_doc.handler_is_connected(hid):
                    self._active_doc.disconnect(hid)
        self._doc_handlers.clear()
        self._active_doc = None

        if self._active_view is not None:
            for hid in self._view_handlers:
                if self._active_view.handler_is_connected(hid):
                    self._active_view.disconnect(hid)
        self._view_handlers.clear()
        self._active_view = None

        if self._active_vadj is not None and self._vadj_handler:
            if self._active_vadj.handler_is_connected(self._vadj_handler):
                self._active_vadj.disconnect(self._vadj_handler)
        self._vadj_handler = 0
        self._active_vadj = None

    def _on_document_changed(self, *_args) -> None:
        if not self._is_preview_visible():
            return
        if self._render_timeout_id:
            GLib.source_remove(self._render_timeout_id)
        self._render_timeout_id = GLib.timeout_add(160, self._on_render_timeout)

    def _on_render_timeout(self) -> bool:
        self._render_timeout_id = 0
        self._render_now()
        return False

    def _on_editor_settings_changed(self, _settings, key: str) -> None:
        if key in ("scheme", "prefer-dark-theme", "editor-font", "use-default-font", "tabs-size"):
            self._on_theme_changed()

    def _on_theme_changed(self, *_args) -> None:
        if not self._is_preview_visible() or self._preview_pane is None:
            return
        theme_css = self._theme_manager.build_theme_css(
            doc=self._active_doc,
            view=self._active_view,
            window=self.window,
        )
        self._preview_pane.update_theme(theme_css)

    def _on_view_scrolled(self, *_args) -> None:
        if not self._is_preview_visible():
            return
        if self._scroll_timeout_id:
            GLib.source_remove(self._scroll_timeout_id)
        self._scroll_timeout_id = GLib.timeout_add(60, self._on_scroll_timeout)

    def _on_scroll_timeout(self) -> bool:
        self._scroll_timeout_id = 0
        self._sync_scroll_now()
        return False

    def _sync_scroll_now(self) -> None:
        if self._preview_pane is None or self._active_view is None:
            return
        if not is_markdown_document(self._active_doc):
            return
        rect = self._active_view.get_visible_rect()
        text_iter, _ = self._active_view.get_line_at_y(rect.y)
        self._preview_pane.scroll_to_line(text_iter.get_line() + 1)

    def _render_now(self) -> None:
        if self._preview_pane is None:
            return
        doc = self._active_doc
        theme_css = self._theme_manager.build_theme_css(
            doc=doc,
            view=self._active_view,
            window=self.window,
        )

        if doc is None:
            body_html = '<p style="opacity:0.7">No active document.</p>'
            base_uri = "file:///"
        elif not is_markdown_document(doc):
            name = html.escape(doc.get_short_name_for_display() or "Current file")
            body_html = (
                f'<p style="opacity:0.75"><strong>{name}</strong> is not a Markdown file. '
                "Open a <code>.md</code> file or switch to a Markdown tab to preview it here.</p>"
            )
            base_uri = get_document_base_uri(doc)
        else:
            start, end = doc.get_bounds()
            text = doc.get_text(start, end, True)
            body_html = self._renderer.render(text)
            base_uri = get_document_base_uri(doc)

        self._preview_pane.update_content(body_html, theme_css, base_uri)

    def _cancel_timers(self) -> None:
        if self._render_timeout_id:
            GLib.source_remove(self._render_timeout_id)
            self._render_timeout_id = 0
        if self._scroll_timeout_id:
            GLib.source_remove(self._scroll_timeout_id)
            self._scroll_timeout_id = 0
