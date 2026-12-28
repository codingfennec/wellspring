"""Tests for mdtoc: anchors, TOC generation, anchor checking, and the CLI."""
import contextlib
import io
import os
import tempfile
import unittest

from mdtoc import anchor, broken_anchors, main, make_toc


class AnchorTest(unittest.TestCase):
    def test_spaces_and_punctuation(self):
        self.assertEqual(anchor("Hello, World!"), "hello-world")

    def test_strips_code_and_emphasis(self):
        self.assertEqual(anchor("Use `git` and *force*"), "use-git-and-force")

    def test_keeps_hyphens_and_underscores(self):
        self.assertEqual(anchor("foo_bar-baz"), "foo_bar-baz")


class TocTest(unittest.TestCase):
    def test_levels_indent_and_order(self):
        doc = "# A\n\ntext\n\n## B\n### C\n## D"
        self.assertEqual(make_toc(doc.splitlines()),
                         "- [A](#a)\n  - [B](#b)\n    - [C](#c)\n  - [D](#d)")

    def test_skips_headings_inside_code_fences(self):
        doc = "# Real\n\n```\n# fake\n```\n~~~\n# also fake\n~~~\n# Real2"
        self.assertEqual(make_toc(doc.splitlines()),
                         "- [Real](#real)\n- [Real2](#real2)")

    def test_trailing_hash_syntax_is_trimmed(self):
        self.assertEqual(make_toc(["## Title ##"]), "  - [Title](#title)")

    def test_no_headings_yields_empty_string(self):
        self.assertEqual(make_toc(["just text"]), "")


class CheckTest(unittest.TestCase):
    def test_finds_broken_anchors_with_line_numbers(self):
        doc = "# A\n\n[ok](#a)\n[bad](#nope)\n\n```\n[ignored](#also-bad)\n```"
        self.assertEqual(broken_anchors(doc.splitlines()), [("nope", 4)])

    def test_clean_document_has_no_broken_links(self):
        doc = "# A\n\n## B\n\n[link](#b) and [other](#a)"
        self.assertEqual(broken_anchors(doc.splitlines()), [])


class CliTest(unittest.TestCase):
    def setUp(self):
        fh = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
        fh.write("# A\n\n## B\n\n[bad](#c)\n")
        fh.close()
        self.path = fh.name

    def tearDown(self):
        os.unlink(self.path)

    def test_toc_mode_prints_toc(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main([self.path])
        self.assertEqual(rc, 0)
        self.assertEqual(out.getvalue().splitlines(),
                         ["- [A](#a)", "  - [B](#b)"])

    def test_check_mode_reports_and_fails(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = main([self.path, "--check"])
        self.assertEqual(rc, 1)
        self.assertIn("#c", err.getvalue())
        self.assertIn(self.path, err.getvalue())


if __name__ == "__main__":
    unittest.main()
