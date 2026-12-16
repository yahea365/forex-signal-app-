from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.audit_native_bundle import audit_bundle


class NativeBundleAuditTests(unittest.TestCase):
    def make_bundle(self, root: Path) -> Path:
        (root / "static").mkdir(parents=True)
        (root / "static" / "runtime-config.js").write_text(
            'window.FX_RUNTIME_CONFIG={"apiBaseUrl":"","offlineMode":true,"backendStatus":"not_configured"};',
            encoding="utf-8",
        )
        (root / "static" / "app.css").write_text(
            "body{background:url('./pixel.svg')} @import './theme.css';", encoding="utf-8"
        )
        (root / "static" / "theme.css").write_text("body{color:white}", encoding="utf-8")
        (root / "static" / "pixel.svg").write_text("<svg/>", encoding="utf-8")
        (root / "index.html").write_text(
            '<link href="./static/app.css"><iframe data-src="./yas.html"></iframe>', encoding="utf-8"
        )
        (root / "yas.html").write_text('<link href="./static/app.css">', encoding="utf-8")
        return root

    def test_root_and_nested_yas_pages_resolve_their_own_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_bundle(Path(tmp) / "www")
            (root / "yas").mkdir()
            (root / "yas.html").write_text('<link href="static/app.css"><script src="static/yas.js"></script>', encoding="utf-8")
            (root / "yas" / "index.html").write_text('<link href="../static/app.css">', encoding="utf-8")
            (root / "static" / "yas.js").write_text("void 0;", encoding="utf-8")
            report = audit_bundle(root)
            self.assertTrue(report["ok"], report["errors"])

    def test_root_page_with_nested_route_paths_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_bundle(Path(tmp) / "www")
            (root / "yas.html").write_text('<link href="../static/app.css">', encoding="utf-8")
            report = audit_bundle(root)
            self.assertFalse(report["ok"])
            self.assertTrue(any("خارج از webDir" in error for error in report["errors"]))

    def test_missing_html_and_css_assets_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_bundle(Path(tmp) / "www")
            (root / "yas.html").write_text('<script src="static/missing.js"></script>', encoding="utf-8")
            (root / "static" / "broken.css").write_text("body{background:url('./missing.png')}", encoding="utf-8")
            report = audit_bundle(root)
            self.assertFalse(report["ok"])
            self.assertTrue(any("missing.js" in error for error in report["errors"]))
            self.assertTrue(any("missing.png" in error for error in report["errors"]))

    def test_missing_asset_inside_inline_style_block_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_bundle(Path(tmp) / "www")
            (root / "index.html").write_text(
                '<style>.hero{background:url("./static/missing-inline.png")}</style>',
                encoding="utf-8",
            )
            report = audit_bundle(root)
            self.assertFalse(report["ok"])
            self.assertTrue(any("missing-inline.png" in error for error in report["errors"]))

    def test_css_comments_are_ignored_but_live_missing_assets_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_bundle(Path(tmp) / "www")
            (root / "static" / "comments.css").write_text(
                '/* url("./removed-comment.png") */ '
                '/* @import "./removed-comment.css"; */ '
                'body{background:url("./live-missing.png")}',
                encoding="utf-8",
            )
            report = audit_bundle(root)
            self.assertFalse(report["ok"])
            self.assertFalse(any("removed-comment" in error for error in report["errors"]))
            self.assertTrue(any("live-missing.png" in error for error in report["errors"]))

    def test_manifest_is_written_only_for_a_clean_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_bundle(Path(tmp) / "www")
            manifest = Path(tmp) / "manifest.json"
            report = audit_bundle(root, manifest)
            self.assertTrue(report["ok"], report["errors"])
            self.assertTrue(manifest.is_file())


if __name__ == "__main__":
    unittest.main()
