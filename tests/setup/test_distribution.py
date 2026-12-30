"""Validate the public artifact's language entries, local links and integrity."""
import importlib.util
import re
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("walkie_package", ROOT / "scripts/package_setup.py")
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class DistributionTests(unittest.TestCase):
    def test_public_pages_have_no_missing_local_links_in_the_bundle(self):
        files = package.payload()
        for name, content in files.items():
            if not name.endswith(".md"):
                continue
            text = content.decode()
            links = re.findall(r"\]\(([^)]+)\)", text)
            links += re.findall(r'(?:href|src|srcset)="([^"]+)"', text)
            for link in links:
                if "://" in link or link.startswith("#"):
                    continue
                target = (ROOT / name).parent / link.split("#")[0]
                relative = target.resolve().relative_to(ROOT).as_posix()
                with self.subTest(page=name, link=link):
                    self.assertIn(relative, files)

    def test_packaging_preserves_inputs_and_their_aliases(self):
        from io import StringIO
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "README.md"
            source.write_bytes(b"original")
            alias = root / "alias.zip"
            alias.hardlink_to(source)
            link = root / "link.zip"
            link.symlink_to(source)
            with patch.object(package, "ROOT", root), patch.object(package, "payload", side_effect=lambda: {
                    "README.md": source.read_bytes()}):
                for output in (source, alias, link):
                    with self.subTest(output=output), patch("sys.argv", ["package_setup.py", str(output)]), \
                            patch("sys.stderr", new_callable=StringIO):
                        with self.assertRaises(SystemExit) as error:
                            package.main()
                        self.assertEqual(error.exception.code, 2)
                        self.assertEqual(source.read_bytes(), b"original")

    def test_language_entries_and_pinned_release_are_consistent(self):
        files = package.payload()
        for name in ("README.md", "README.zh-CN.md", "README.ja.md"):
            text = files[name].decode()
            self.assertIn("v0.4.0-preview.1", text)
            for other in ("README.md", "README.zh-CN.md", "README.ja.md"):
                if other != name:
                    self.assertIn(other, text)
            self.assertIn("wordmark-dark.svg", text)
            self.assertIn("wordmark-light.svg", text)
        self.assertIn("scripts/voxt_install.py", " ".join(files))

    def test_manifest_requires_a_nonempty_map_and_typed_records(self):
        import hashlib
        import json

        record = {"bytes": True, "sha256": hashlib.sha256(b"x").hexdigest()}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.zip"
            for files in ({}, [], {"file": None}, {"file": record}):
                with self.subTest(files=files):
                    with zipfile.ZipFile(path, "w") as archive:
                        archive.writestr("manifest.json", json.dumps({"files": files}))
                        if files:
                            archive.writestr("file", b"x")
                    with self.assertRaises(ValueError):
                        package.verify(path)

    def test_corrupted_archive_is_rejected_by_manifest_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "corrupt.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("manifest.json", '{"files":{"README.md":{"bytes":1,"sha256":"wrong"}}}')
                archive.writestr("README.md", b"x")
            with self.assertRaises(ValueError):
                package.verify(path)
