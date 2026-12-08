"""Markdown-to-HTML renderer with Pygments syntax highlighting and source line maps."""

from __future__ import annotations

import html
from html.parser import HTMLParser
import re
from typing import Dict, List, Optional, Tuple

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name
from pygments.util import ClassNotFound


_DANGEROUS_TAGS = frozenset({"script", "iframe", "object", "embed", "applet", "base", "meta"})
_URL_ATTRS = frozenset({"href", "src", "xlink:href", "action", "formaction"})
_TASK_RE = re.compile(r"^\[( |x|X)\]\s+(.*)$", re.DOTALL)
_NON_SLUG_RE = re.compile(r"[^\w\s-]", re.UNICODE)
_WHITESPACE_RE = re.compile(r"[\s]+")


class _HtmlSanitizer(HTMLParser):
    """Strip unsafe tags, event-handler attributes, and javascript: URLs from inline HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: List[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        lower = tag.lower()
        if lower in _DANGEROUS_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        self._parts.append(self._format_tag(lower, attrs, closing=False))

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        lower = tag.lower()
        if lower in _DANGEROUS_TAGS or self._skip_depth > 0:
            return
        self._parts.append(self._format_tag(lower, attrs, closing=True))

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in _DANGEROUS_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        self._parts.append(f"</{lower}>")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(f"&#{name};")

    @staticmethod
    def _format_tag(
        tag: str, attrs: List[Tuple[str, Optional[str]]], closing: bool
    ) -> str:
        safe_attrs: List[str] = []
        for name, value in attrs:
            attr_name = name.lower()
            if attr_name.startswith("on"):
                continue
            if value is None:
                safe_attrs.append(attr_name)
                continue
            stripped = value.strip().lower()
            if attr_name in _URL_ATTRS and stripped.startswith(("javascript:", "vbscript:")):
                continue
            safe_attrs.append(f'{attr_name}="{html.escape(value, quote=True)}"')
        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        suffix = " /" if closing else ""
        return f"<{tag}{attr_str}{suffix}>"

    def get_html(self) -> str:
        return "".join(self._parts)


def sanitize_html(raw_html: str) -> str:
    """Sanitize raw HTML blocks/inlines while keeping safe formatting tags intact."""
    sanitizer = _HtmlSanitizer()
    sanitizer.feed(raw_html)
    sanitizer.close()
    return sanitizer.get_html()


def _slugify(text: str, seen: Dict[str, int]) -> str:
    base = _NON_SLUG_RE.sub("", text.strip().lower())
    base = _WHITESPACE_RE.sub("-", base).strip("-") or "section"
    count = seen.get(base, 0)
    seen[base] = count + 1
    return base if count == 0 else f"{base}-{count}"


def _highlight_code(code: str, lang: str) -> str:
    lexer = None
    cleaned_lang = lang.strip().split()[0] if lang.strip() else ""
    if cleaned_lang:
        try:
            lexer = get_lexer_by_name(cleaned_lang, stripall=False)
        except ClassNotFound:
            lexer = None
    if lexer is None:
        lexer = TextLexer(stripall=False)

    formatter = HtmlFormatter(cssclass="highlight", wrapcode=True)
    return highlight(code, lexer, formatter)


class MarkdownRenderer:
    """Converts Markdown text into sanitized HTML with Pygments highlighting."""

    def __init__(self) -> None:
        self._md = MarkdownIt("commonmark", {"html": True, "breaks": False, "typographer": False})
        self._md.enable(["table", "strikethrough"])
        self._configure_rules()

    def _configure_rules(self) -> None:
        md = self._md

        def render_fence(tokens, idx, options, env):
            token = tokens[idx]
            highlighted = _highlight_code(token.content, token.info or "")
            if token.map:
                line = token.map[0] + 1
                return f'<div class="code-block" data-source-line="{line}">{highlighted}</div>\n'
            return f'<div class="code-block">{highlighted}</div>\n'

        def render_code_block(tokens, idx, options, env):
            token = tokens[idx]
            highlighted = _highlight_code(token.content, "")
            if token.map:
                line = token.map[0] + 1
                return f'<div class="code-block" data-source-line="{line}">{highlighted}</div>\n'
            return f'<div class="code-block">{highlighted}</div>\n'

        md.renderer.rules["fence"] = render_fence
        md.renderer.rules["code_block"] = render_code_block

        def render_html_block(tokens, idx, options, env):
            return sanitize_html(tokens[idx].content)

        def render_html_inline(tokens, idx, options, env):
            return sanitize_html(tokens[idx].content)

        md.renderer.rules["html_block"] = render_html_block
        md.renderer.rules["html_inline"] = render_html_inline

    def render(self, markdown_text: str) -> str:
        """Render Markdown text to HTML with source-line attributes and task-list checkboxes."""
        env: Dict[str, object] = {}
        tokens = self._md.parse(markdown_text, env)
        slug_counts: Dict[str, int] = {}

        i = 0
        while i < len(tokens):
            token = tokens[i]

            if token.map and token.nesting == 1:
                token.attrSet("data-source-line", str(token.map[0] + 1))

            if token.type == "hr" and token.map:
                token.attrSet("data-source-line", str(token.map[0] + 1))

            if token.type == "heading_open" and i + 1 < len(tokens):
                inline_token = tokens[i + 1]
                heading_text = inline_token.content or ""
                token.attrSet("id", _slugify(heading_text, slug_counts))

            if token.type == "list_item_open" and i + 2 < len(tokens):
                self._apply_task_list_marker(tokens, i)

            i += 1

        return self._md.renderer.render(tokens, self._md.options, env)

    @staticmethod
    def _apply_task_list_marker(tokens, item_open_idx: int) -> None:
        # Structure is typically: list_item_open -> paragraph_open -> inline
        p_open = tokens[item_open_idx + 1]
        inline = tokens[item_open_idx + 2]
        if p_open.type != "paragraph_open" or inline.type != "inline":
            return
        match = _TASK_RE.match(inline.content)
        if not match:
            return

        checked = match.group(1).lower() == "x"
        tokens[item_open_idx].attrJoin("class", "task-list-item")
        checked_attr = ' checked=""' if checked else ""
        checkbox_html = (
            f'<input class="task-list-item-checkbox" type="checkbox" disabled=""{checked_attr}> '
        )

        inline.content = match.group(2)
        if inline.children:
            first_child = inline.children[0]
            if first_child.type == "text":
                child_match = _TASK_RE.match(first_child.content)
                if child_match:
                    first_child.content = child_match.group(2)
            checkbox_token = type(first_child)("html_inline", "", 0)
            checkbox_token.content = checkbox_html
            inline.children.insert(0, checkbox_token)
