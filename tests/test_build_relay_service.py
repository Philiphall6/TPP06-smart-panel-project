"""Standalone build tooling: no network or device, no test UI published."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_relay_service as build


class RelayBuildTests(unittest.TestCase):
    def test_mapping_is_a_strict_permutation_before_building(self):
        for value in ("", "113", "012", "1234", "1,2,3", "123;reboot", None):
            with self.subTest(value=value), patch.object(build.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    build.build("absent", "absent", value)
                run.assert_not_called()
        for value in ("123", "132", "213", "231", "312", "321"):
            self.assertEqual(build.parse_key_map(value), value)

    def test_existing_binary_metadata_or_symlink_never_invokes_compiler(self):
        for name in ("tpp06-relay-service", "SHA256SUMS.txt", "build.json"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                directory = Path(folder)
                compiler = directory / "compiler"
                compiler.touch()
                (directory / name).symlink_to(directory / "absent")
                with patch.object(build.subprocess, "run") as run:
                    with self.assertRaises(ValueError):
                        build.build(compiler, directory)
                run.assert_not_called()

    def test_sources_have_no_ui_yaml_or_credentials(self):
        self.assertEqual(len(build.SOURCES), 4)
        for source in build.SOURCES:
            self.assertTrue((build.ROOT / source).is_file())
            self.assertNotIn("vnc", source)
            self.assertNotIn("yaml", source)
        workflow = (build.ROOT / ".github/workflows/compatibility.yml").read_text()
        upload = workflow[workflow.index("- uses: actions/upload-artifact"):]
        self.assertIn("relay-artifact/tpp06-relay-service", upload)
        self.assertNotIn("program", upload)
        self.assertNotIn("**", upload)


if __name__ == "__main__":
    unittest.main()
