import ctypes
import unittest

import gi

gi.require_version("GIRepository", "2.0")
from gi.repository import GIRepository  # noqa: E402

ctypes.CDLL("/usr/lib/x86_64-linux-gnu/xed/libxed.so", mode=ctypes.RTLD_GLOBAL)
GIRepository.Repository.get_default().prepend_search_path(
    "/usr/lib/x86_64-linux-gnu/xed/girepository-1.0"
)

from markdown_preview import (  # noqa: E402
    MarkdownPreviewPlugin,
    get_document_base_uri,
    is_markdown_document,
)


class _DummyLang:
    def __init__(self, lang_id: str) -> None:
        self._id = lang_id

    def get_id(self) -> str:
        return self._id


class _DummyFile:
    def __init__(self, path: str, uri: str, parent_uri: str) -> None:
        self._path = path
        self._uri = uri
        self._parent_uri = parent_uri

    def get_path(self) -> str:
        return self._path

    def get_uri(self) -> str:
        return self._uri

    def get_parent(self):
        return _DummyFile("", self._parent_uri, "")


class _DummyDoc:
    def __init__(self, lang_id=None, path=None, uri=None, parent_uri="file:///tmp/") -> None:
        self._lang = _DummyLang(lang_id) if lang_id else None
        self._loc = _DummyFile(path, uri or f"file://{path}", parent_uri) if path else None

    def get_language(self):
        return self._lang

    def get_location(self):
        return self._loc


class TestPluginHelpers(unittest.TestCase):
    def test_plugin_class_implements_window_activatable(self) -> None:
        self.assertTrue(hasattr(MarkdownPreviewPlugin, "do_activate"))
        self.assertTrue(hasattr(MarkdownPreviewPlugin, "do_deactivate"))
        self.assertTrue(hasattr(MarkdownPreviewPlugin, "do_update_state"))

    def test_is_markdown_document(self) -> None:
        self.assertFalse(is_markdown_document(None))
        self.assertTrue(is_markdown_document(_DummyDoc(lang_id="markdown")))
        self.assertTrue(is_markdown_document(_DummyDoc(path="/tmp/README.md")))
        self.assertTrue(is_markdown_document(_DummyDoc(path="/tmp/notes.markdown")))
        self.assertTrue(is_markdown_document(_DummyDoc()))  # untitled scratch buffer
        self.assertFalse(is_markdown_document(_DummyDoc(lang_id="python", path="/tmp/app.py")))

    def test_get_document_base_uri(self) -> None:
        self.assertEqual(get_document_base_uri(None), "file:///")
        doc = _DummyDoc(path="/home/user/docs/guide.md", parent_uri="file:///home/user/docs")
        self.assertEqual(get_document_base_uri(doc), "file:///home/user/docs/")


if __name__ == "__main__":
    unittest.main()
