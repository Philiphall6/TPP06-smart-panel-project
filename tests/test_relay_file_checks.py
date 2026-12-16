"""Minimal-PATH applet tests, temporary files only; no panel access."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import tpp06_relay_tools as tools
from test_tpp06_assistant_relays import FakeSession, MAC, BOOT


class FileCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tpp06-file-checks-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.directory = self.root / "private-tools"
        self.directory.mkdir(mode=0o700)
        self.tool = self.directory / "busybox"
        self.file = self.root / "sample"
        self.file.write_bytes(b"abc")
        # Real native applets emulate the private binary; only UID is mocked.
        # Hashes/size below are pinned to THIS fixture, not bypassed.
        self.tool.write_text('''#!/bin/sh
test "${0##*/}" = busybox || exit 90
echo "$1" >> "$TPP06_TEST_CALLS"
applet=$1
shift
case "$applet" in
 stat) /usr/bin/stat "$@" | /usr/bin/sed 's/^[0-9]*:/0:/' ;;
 sha256sum) /usr/bin/sha256sum "$@" ;;
 *) exit 91 ;;
esac
''')
        self.tool.chmod(0o700)
        self.library = tools.LIBRARY.read_text().replace(
            "a64974c6ab29d50735cf9d027358ae3a", hashlib.md5(self.tool.read_bytes()).hexdigest()).replace(
            tools.jobs.PINS["nandtool"], hashlib.sha256(self.tool.read_bytes()).hexdigest()).replace(
            "1109128", str(self.tool.stat().st_size))
        (self.bin / "md5sum").symlink_to(shutil.which("md5sum"))
        self.env = {**os.environ, "PATH": str(self.bin), "TPP06_RELAY_TOOLS_DIR": str(self.directory),
                    "TPP06_TEST_CALLS": str(self.root / "calls")}

    def run_script(self, code="relay_file_checks_init"):
        return subprocess.run(["/bin/sh"], input=self.library + "\n" + code, env=self.env,
                              capture_output=True, text=True, timeout=5)

    def test_both_embedded_boot_copies_match_canonical_library(self):
        canonical = tools.LIBRARY.read_text().strip()
        for name in ("device/tpp06-multiboot.sh", "device/tpp06-relay-start.sh"):
            content = (ROOT / name).read_text()
            self.assertEqual(content.count(canonical), 1, name)

    def test_minimal_shell_uses_only_private_read_only_applets(self):
        result = self.run_script(f'relay_file_checks_init && relay_stat -c "%s" "{self.file}" && relay_sha256sum "{self.file}"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("3\n", result.stdout)
        self.assertIn(hashlib.sha256(b"abc").hexdigest(), result.stdout)
        self.assertEqual(set((self.root / "calls").read_text().splitlines()), {"stat", "sha256sum"})

    def test_missing_tool_and_corruption_are_rejected_before_execution(self):
        self.tool.write_text("#!/bin/sh\necho unsafe\n")
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "calls").exists())
        self.tool.unlink()
        self.assertNotEqual(self.run_script().returncode, 0)

    def test_permissions_and_hard_links_are_refused(self):
        for failure in ("file-mode", "directory-mode", "hard-link", "symlink"):
            with self.subTest(failure=failure):
                self.tool.chmod(0o700)
                self.directory.chmod(0o700)
                link = self.root / "extra"
                if failure == "file-mode": self.tool.chmod(0o777)
                if failure == "directory-mode": self.directory.chmod(0o755)
                if failure == "hard-link": os.link(self.tool, link)
                if failure == "symlink":
                    self.tool.rename(link)
                    self.tool.symlink_to(link)
                self.assertNotEqual(self.run_script().returncode, 0)
                if failure == "hard-link": link.unlink()
                if failure == "symlink":
                    self.tool.unlink()
                    link.rename(self.tool)

    def test_directory_symlink_and_missing_md5_fail_closed(self):
        self.env["TPP06_RELAY_TOOLS_DIR"] = str(self.root / "link")
        (self.root / "link").symlink_to(self.directory, target_is_directory=True)
        self.assertNotEqual(self.run_script().returncode, 0)
        self.env["TPP06_RELAY_TOOLS_DIR"] = str(self.directory)
        (self.bin / "md5sum").unlink()
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_broken_native_sha_never_silently_falls_back(self):
        (self.bin / "stat").symlink_to(shutil.which("stat"))
        broken = self.bin / "sha256sum"
        broken.write_text("#!/bin/sh\necho 0000\n")
        broken.chmod(0o700)
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_native_tools_need_no_private_installation(self):
        self.env["PATH"] = os.environ["PATH"]
        self.tool.unlink()
        self.assertEqual(self.run_script().returncode, 0)


class ToolPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tpp06-tools-preparation-")
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.artifacts = self.parent / "artifacts"
        self.artifacts.mkdir()
        self.source = self.artifacts / "nandtool"
        self.source.write_bytes(b"synthetic pinned auxiliary tool")
        self.state = {"MAC": MAC, "BOOT": BOOT, "esphome_actif": True, "application_tuya_active": False}
        for mock in (patch.object(tools, "SIZE", self.source.stat().st_size),
                     patch.dict(tools.jobs.PINS, nandtool=hashlib.sha256(self.source.read_bytes()).hexdigest()),
                     patch.object(tools.jobs, "identity", side_effect=lambda session: dict(self.state))):
            mock.start()
            self.addCleanup(mock.stop)
        self.session = FakeSession()
        self.original = dict(self.session.files)

    def prepare(self, parent=None):
        return tools.prepare(self.session, parent or self.parent, self.artifacts)

    def test_full_readback_precedes_first_execution_and_system_files_are_untouched(self):
        events = []
        download, run = self.session.download, self.session.run_root
        def read(remote, local):
            download(remote, local)
            events.append("download")
        def execute(script, **kwargs):
            if ' stat -c ' in script and '/busybox"' in script:
                events.append("execute")
            return run(script, **kwargs)
        self.session.download, self.session.run_root = read, execute
        result = self.prepare()
        self.assertEqual(result["etat"], "relay-tools-ready")
        self.assertFalse(result["redemarrage_envoye"])
        self.assertLess(events.index("download"), events.index("execute"))
        self.assertEqual(self.session.files[tools.BINARY], self.source.read_bytes())
        for path, data in self.original.items(): self.assertEqual(self.session.files[path], data)
        scripts = "\n".join(self.session.scripts)
        for action in ("--serve-switch", "--supervise-switch", "/sbin/reboot", "kill ", "/sys/class/gpio", "/dev/input", "ln "):
            self.assertNotIn(action, scripts)
        self.assertEqual([p.rsplit('/', 1)[1] for p in self.session.uploads], ["busybox"])
        for script in self.session.scripts:
            subprocess.run(["/bin/sh", "-n"], input=script, text=True, check=True, capture_output=True)

    def test_corrupt_readback_stops_before_chmod_and_execution(self):
        def broken(remote, local): Path(local).write_bytes(b"not the pinned bytes")
        self.session.download = broken
        with self.assertRaises(tools.jobs.AssistantError): self.prepare()
        self.assertNotIn(tools.BINARY, self.session.files)
        self.assertTrue(self.session.lock)
        self.assertFalse(any(script.startswith("chmod") or "# BEGIN TPP06_RELAY_FILE_CHECKS" in script for script in self.session.scripts))

    def test_lost_reply_at_each_write_keeps_active_controller_unchanged(self):
        self.prepare()
        for step in range(1, self.session.writes + 1):
            with self.subTest(step=step):
                self.session = FakeSession(fail_at=step)
                parent = self.parent / f"interruption-{step}"
                parent.mkdir()
                with self.assertRaises(OSError): self.prepare(parent)
                for path, data in self.original.items(): self.assertEqual(self.session.files[path], data)
                self.assertFalse(any("--supervise-switch" in s or "/sbin/reboot" in s for s in self.session.scripts))

    def test_unknown_binary_is_rejected_without_device_contact(self):
        self.source.write_bytes(b"untrusted")
        with self.assertRaises(tools.jobs.AssistantError): self.prepare()
        self.assertFalse(self.session.scripts)


if __name__ == "__main__":
    unittest.main()
