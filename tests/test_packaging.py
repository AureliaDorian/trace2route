"""打包元数据的自检：仓库必须能被 pip / GitHub 正常读取。"""

from __future__ import annotations

import pathlib
import sys
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class PackagingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    def test_metadata_is_pep621_complete(self) -> None:
        project = self.pyproject["project"]
        self.assertEqual(project["name"], "trace2route")
        self.assertRegex(project["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(project["requires-python"], ">=3.11")
        self.assertTrue(project["description"].strip())
        self.assertEqual(project["readme"], "README.md")
        self.assertIn("License :: OSI Approved :: MIT License", project["classifiers"])

    def test_no_runtime_dependencies(self) -> None:
        project = self.pyproject["project"]
        self.assertEqual(project.get("dependencies", []), [])
        self.assertEqual(project.get("optional-dependencies", {}), {})

    def test_entry_point_is_importable(self) -> None:
        script = self.pyproject["project"]["scripts"]["t2r"]
        module_name, _, attribute = script.partition(":")
        module = __import__(module_name, fromlist=[attribute])
        self.assertTrue(callable(getattr(module, attribute)))

    def test_license_file_matches_declaration(self) -> None:
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", text)
        license_field = self.pyproject["project"]["license"]
        if isinstance(license_field, dict):
            self.assertEqual(license_field["text"], "MIT")
        else:
            self.assertEqual(license_field, "MIT")

    def test_manifest_ships_docs_and_tests(self) -> None:
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for entry in ("graft docs", "graft tests", "graft examples", "include LICENSE"):
            self.assertIn(entry, manifest)


if __name__ == "__main__":
    unittest.main()
