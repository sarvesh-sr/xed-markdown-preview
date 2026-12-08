import unittest

from markdown_preview.renderer import MarkdownRenderer, sanitize_html


class TestMarkdownRenderer(unittest.TestCase):
    def setUp(self) -> None:
        self.renderer = MarkdownRenderer()

    def test_headings_get_unique_slug_ids_and_source_lines(self) -> None:
        html_out = self.renderer.render("# Intro\n\n## Intro\n")
        self.assertIn('<h1 data-source-line="1" id="intro">Intro</h1>', html_out)
        self.assertIn('<h2 data-source-line="3" id="intro-1">Intro</h2>', html_out)

    def test_gfm_table_and_strikethrough(self) -> None:
        md = "| Name | Status |\n| --- | --- |\n| Item | ~~old~~ |\n"
        html_out = self.renderer.render(md)
        self.assertIn("<table data-source-line=\"1\">", html_out)
        self.assertIn("<s>old</s>", html_out)

    def test_task_lists(self) -> None:
        md = "- [ ] Todo\n- [x] Done\n"
        html_out = self.renderer.render(md)
        self.assertIn('class="task-list-item"', html_out)
        self.assertIn('type="checkbox" disabled=""', html_out)
        self.assertIn('checked=""', html_out)
        self.assertIn("Todo", html_out)
        self.assertIn("Done", html_out)

    def test_fenced_code_block_uses_pygments(self) -> None:
        md = "```python\ndef hello():\n    return 42\n```\n"
        html_out = self.renderer.render(md)
        self.assertIn('class="code-block" data-source-line="1"', html_out)
        self.assertIn('class="highlight"', html_out)
        self.assertIn("hello", html_out)

    def test_sanitizer_strips_scripts_and_events(self) -> None:
        dirty = '<p onclick="alert(1)">Hello</p><script>evil()</script><a href="javascript:alert(2)">x</a>'
        clean = sanitize_html(dirty)
        self.assertNotIn("<script>", clean)
        self.assertNotIn("evil()", clean)
        self.assertNotIn("onclick", clean)
        self.assertNotIn("javascript:", clean)
        self.assertIn("<p>Hello</p>", clean)


if __name__ == "__main__":
    unittest.main()
