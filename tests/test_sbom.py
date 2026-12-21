import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_sbom  # noqa: E402
import build_zip  # noqa: E402
import release_assets  # noqa: E402
import zipfile  # noqa: E402


class SbomTest(unittest.TestCase):
    def test_the_code_only_depends_on_what_the_sbom_lists(self):
        self.assertLessEqual(build_sbom.third_party_imports(), build_sbom.KNOWN_THIRD_PARTY)

    def test_an_unlisted_package_stops_the_build(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rita_detaljplan").mkdir()
            (root / "rita_detaljplan" / "mod.py").write_text("import requests\nimport json\n", encoding="utf-8")
            with self.assertRaises(SystemExit) as stopped:
                build_sbom.check_dependencies(root)
            self.assertIn("requests", str(stopped.exception))

    def test_the_sbom_describes_the_plugin_its_data_and_its_platform(self):
        sbom = build_sbom.build_sbom()
        self.assertEqual((sbom["bomFormat"], sbom["specVersion"]), ("CycloneDX", "1.5"))
        app = sbom["metadata"]["component"]
        self.assertEqual(app["version"], build_zip.version())
        self.assertEqual(app["licenses"][0]["license"]["id"], "GPL-2.0-or-later")
        names = {component["name"] for component in sbom["components"]}
        self.assertTrue({"Planbestämmelsekatalogen", "QGIS", "PySide6"} <= names)
        listed = {ref for entry in sbom["dependencies"] for ref in entry["dependsOn"]}
        self.assertEqual(listed, {component["bom-ref"] for component in sbom["components"]})
        json.dumps(sbom)  # går att skriva som JSON

    def test_every_bundled_file_exists_and_has_a_checksum(self):
        for component in build_sbom.build_sbom()["components"]:
            if component["type"] == "data":
                self.assertEqual(len(component["hashes"][0]["content"]), 64)


    def test_checksums_are_for_the_file_as_it_is_in_the_zip(self):
        """En arbetskopia på Windows har CRLF; zip-filen och SBOM:en har LF, så summan blir densamma överallt."""
        with tempfile.TemporaryDirectory() as folder:
            lf, crlf = Path(folder) / "lf.json", Path(folder) / "crlf.json"
            lf.write_bytes(b'{\n  "a": 1\n}\n')
            crlf.write_bytes(b'{\r\n  "a": 1\r\n}\r\n')
            self.assertEqual(build_sbom.content_sha256(lf), build_sbom.content_sha256(crlf))
            self.assertEqual(build_sbom.content_sha256(lf), build_sbom.sha256(lf))


class ReleaseAssetsTest(unittest.TestCase):
    """tools/release_assets.py: kontrollsumma och materiallista bara för en zip-fil med taggens innehåll."""

    def test_a_zip_with_the_same_content_gets_checksum_and_sbom(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            released = build_zip.build(ROOT, folder / "release")
            sums, sbom = release_assets.make(ROOT, released, folder / "ut")
            self.assertEqual(sums.read_text(encoding="utf-8").split()[0], build_sbom.sha256(released))
            app = json.loads(sbom.read_text(encoding="utf-8"))["metadata"]["component"]
            self.assertEqual(app["hashes"][0]["content"], build_sbom.sha256(released))

    def test_a_zip_that_differs_from_the_tag_is_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            released = build_zip.build(ROOT, folder / "release")
            with zipfile.ZipFile(released, "a") as archive:
                archive.writestr("rita_detaljplan/extra.py", "print('hej')\n")
            with self.assertRaises(SystemExit) as stopped:
                release_assets.make(ROOT, released, folder / "ut")
            self.assertIn("extra.py", str(stopped.exception))
            self.assertFalse((folder / "ut").exists())


if __name__ == "__main__":
    unittest.main()
