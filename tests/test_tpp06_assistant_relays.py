"""Offline staging/reconciliation tests. No panel or executable is contacted."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import tpp06_assistant_jobs as jobs
import tpp06_assistant_relays as relay
import tpp06_relay_contract as contract
from test_tpp06_assistant_elf import synthetic

MAC = "02:00:00:00:00:01"
BOOT = "11111111-1111-1111-1111-111111111111"


class FakeSession:
    host = "192.0.2.1"
    password = "private-test-password"

    def __init__(self, fail_at=None):
        self.files = {path: (name + " synthetic original\n").encode() for name, path in relay.FIXED.items()}
        self.files[relay.BASE + "/esphome/prefs/panel.prefs"] = b"private-preferences"
        self.files[relay.BASE + "/esphome/prefs/panel.prefs.bak"] = b"private-previous-preferences"
        self.modes = {name: 0o700 for name in self.files}
        self.lock = False
        self.writes, self.fail_at = 0, fail_at
        self.scripts, self.uploads = [], []
        self.free = 512 * 1024 * 1024
        self.inventory_hook = lambda output: output
        self.after_upload = lambda: None

    def written(self):
        self.writes += 1
        if self.writes == self.fail_at:
            raise OSError("Simulated lost reply after write")

    def inventory(self):
        lines = ["ASSIST_RELAY_FREE " + str(self.free // 1024), "ASSIST_RELAY_PREFS present"]
        for name, path in relay.FIXED.items():
            data = self.files[path]
            lines.append(f"ASSIST_RELAY_FILE {name} 0:700:1:{len(data)} {hashlib.sha256(data).hexdigest()}")
        for path in sorted(self.files):
            if path.startswith(relay.BASE + "/esphome/prefs/"):
                data = self.files[path]
                lines.append(f"ASSIST_RELAY_FILE pref:{path.rsplit('/', 1)[1]} 0:700:1:{len(data)} {hashlib.sha256(data).hexdigest()}")
        return self.inventory_hook("\n".join(lines) + "\n")

    def run_root(self, script, **kwargs):
        self.scripts.append(script)
        if "# END TPP06_RELAY_FILE_CHECKS_V1" in script:
            script = script.split('# END TPP06_RELAY_FILE_CHECKS_V1', 1)[1]
            if 'sha256sum() { relay_sha256sum "$@"; }\n' in script:
                script = script.split('sha256sum() { relay_sha256sum "$@"; }\n', 1)[1]
        if script.startswith("relay_sha256sum "):
            path = shlex.split(script)[1]
            digest = self.remote_checksum(path)
            return SimpleNamespace(stdout=(digest[1] + "  " + path + "\n") if digest else "", returncode=0 if digest else 1)
        if "# TPP06_RELAY_STAGE_INVENTORY_V1" in script:
            return SimpleNamespace(stdout=self.inventory(), returncode=0)
        if script.startswith("test -f "):
            path = shlex.split(script)[2]
            match = re.search(r" = 0:600:1:(\d+)$", script)
            ok = path in self.files and self.modes.get(path) == 0o600 and match and len(self.files[path]) == int(match[1])
            return SimpleNamespace(stdout="", returncode=0 if ok else 1)
        if "mkdir /data/tpp06-assistant.lock" in script:
            if self.lock:
                raise OSError("Existing lock")
            self.lock = True
            self.written()
        elif script == "rmdir /data/tpp06-assistant.lock":
            self.lock = False
            self.written()
        elif script == "sync":
            self.written()
        else:
            # Only copy INTO staging and set file permissions are supported.
            for line in script.splitlines():
                parts = shlex.split(line)
                if parts and parts[0] == "cp":
                    self.files[parts[2]] = self.files[parts[1]]
                    self.modes[parts[2]] = 0o600
                    self.written()
                elif parts and parts[0] == "chmod":
                    self.modes[parts[2]] = int(parts[1], 8)
                    self.written()
        return SimpleNamespace(stdout="", returncode=0)

    def download(self, remote, local):
        Path(local).write_bytes(self.files[remote])
        Path(local).chmod(0o600)
        self.written()

    def upload(self, local, remote):
        self.files[remote] = Path(local).read_bytes()
        self.modes[remote] = 0o600
        self.uploads.append(remote)
        self.written()
        self.after_upload()

    def remote_checksum(self, path):
        return ("sha256", hashlib.sha256(self.files[path]).hexdigest()) if path in self.files else None


@unittest.skipUnless(importlib.util.find_spec("elftools"), "pyelftools dependency not installed")
class StagingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name)
        self.firmware, self.service, self.yaml = [self.parent / name for name in ("firmware", "service", "personal.yaml")]
        self.firmware.write_bytes(synthetic(contract=contract.CLIENT_ACTIVE))
        self.service.write_bytes(synthetic(arch=5, contract=contract.SERVICE, contract_section=".tpp06.service"))
        self.yaml.write_text("# local synthetic YAML with private-placeholder\n")
        self.state = {"MAC": MAC, "BOOT": BOOT, "esphome_actif": True, "application_tuya_active": False}
        identity = patch.object(jobs, "identity", side_effect=lambda session: self.state.copy())
        identity.start()
        self.addCleanup(identity.stop)
        self.session = FakeSession()
        self.original = copy.deepcopy(self.session.files)

    def prepare(self, parent=None):
        return relay.prepare(self.session, parent or self.parent, self.firmware, self.service, self.yaml)

    def journal(self, parent=None):
        return next((parent or self.parent).glob("tpp06-operation-*/operation.json"))

    def assert_inactive(self):
        for path, data in self.original.items():
            self.assertEqual(self.session.files[path], data)
        self.assertFalse(any("commissioned" in path for path in self.session.files))
        scripts = "\n".join(self.session.scripts)
        for command in ("--serve-switch", "--supervise-switch", "reboot", "kill ", "rm ", "/sys/class/gpio", "/dev/input", "mv "):
            self.assertNotIn(command, scripts)
        for path in self.session.files.keys() - self.original.keys():
            self.assertRegex(path, r"^/data/tpp06-assistant/[0-9a-f]{24}/[a-z0-9_.-]+$")

    def test_complete_stage_has_private_verified_backups_and_no_activation(self):
        result = self.prepare()
        self.assertEqual(result["etat"], "relay-staged-inactive")
        self.assertFalse(result["activation_disponible"])
        self.assertFalse(result["redemarrage_envoye"])
        self.assertFalse(self.session.lock)
        path = self.journal()
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(self.session.uploads), 4)
        self.assertNotIn("private-placeholder", path.read_text())
        self.assertNotIn(self.session.password, path.read_text())
        self.assertFalse(any(b"private-placeholder" in self.session.files[name] for name in self.session.uploads))
        record = json.loads(path.read_text())
        self.assertEqual(len(record["backups"]), 10)
        for item in record["relay_stage"]["original"]["files"].values():
            self.assertIn(item["target"], self.original)
        for name in relay.PAYLOADS:
            self.assertEqual((path.parent / ("payload-" + name)).stat().st_mode & 0o777, 0o600)
        self.assert_inactive()
        for script in self.session.scripts:
            subprocess.run(["sh", "-n"], input=script, text=True, check=True, capture_output=True)

    def test_reconciliation_only_reads_even_when_record_is_complete(self):
        self.prepare()
        path = self.journal()
        saved = path.read_bytes()
        writes = self.session.writes
        files = copy.deepcopy(self.session.files)
        report = relay.reconcile(self.session, path)
        self.assertTrue(all(report["controles"].values()))
        self.assertTrue(report["meme_demarrage"])
        self.assertFalse(report["activation_disponible"])
        self.assertEqual(self.session.writes, writes)
        self.assertEqual(self.session.files, files)
        self.assertEqual(path.read_bytes(), saved)

    def test_lost_reply_at_every_write_leaves_active_files_unchanged_and_never_replays(self):
        self.prepare()
        writes = self.session.writes
        for fail_at in range(1, writes + 1):
            with self.subTest(write=fail_at):
                parent = self.parent / f"interrupted-{fail_at}"
                parent.mkdir()
                self.session = FakeSession(fail_at)
                with self.assertRaises(OSError):
                    self.prepare(parent)
                self.assert_inactive()
                path = self.journal(parent)
                saved, files, count, lock = path.read_bytes(), copy.deepcopy(self.session.files), self.session.writes, self.session.lock
                report = relay.reconcile(self.session, path)
                self.assertFalse(report["activation_disponible"])
                self.assertEqual(self.session.writes, count)
                self.assertEqual(self.session.lock, lock)
                self.assertEqual(self.session.files, files)
                self.assertEqual(path.read_bytes(), saved)

    def test_bad_elf_is_rejected_before_contact_or_job(self):
        for data in (b"not a program", synthetic(arch=10), synthetic(segment_type=3)):
            self.service.write_bytes(data)
            with self.assertRaises(relay.AssistantError):
                self.prepare()
            self.assertFalse(self.session.scripts)
            self.assertFalse(list(self.parent.glob("tpp06-operation-*")))

    def test_space_and_existing_lock_do_not_start_transfers(self):
        self.session.free = 1
        with self.assertRaises(relay.AssistantError):
            self.prepare()
        self.assertFalse(self.session.lock)
        self.assertFalse(self.session.uploads)
        self.session.free = 512 * 1024 * 1024
        self.session.lock = True
        with self.assertRaises(OSError):
            self.prepare()
        self.assertFalse(self.session.uploads)
        self.assertTrue(self.session.lock)

    def test_changed_source_after_copy_does_not_become_verified(self):
        self.session.after_upload = lambda: self.session.files.__setitem__(relay.FIXED["program"], b"new OTA during copy")
        with self.assertRaises(relay.AssistantError):
            self.prepare()
        self.assertTrue(self.session.lock)
        report = relay.reconcile(self.session, self.journal())
        self.assertFalse(report["controles"]["fichiers_actifs_inchanges"])

    def test_corrupted_download_stops_before_upload(self):
        download = self.session.download
        def corrupt(remote, local):
            download(remote, local)
            Path(local).write_bytes(b"corrupt")
        self.session.download = corrupt
        with self.assertRaises(relay.AssistantError):
            self.prepare()
        self.assertFalse(self.session.uploads)
        self.assertTrue(self.session.lock)
        self.assert_inactive()

    def test_missing_and_corrupt_staged_copies_are_reported_not_replaced(self):
        self.prepare()
        path = self.journal()
        record = json.loads(path.read_text())
        remote = "/data/tpp06-assistant/" + record["job"]
        del self.session.files[remote + "/candidate-relay-service"]
        self.session.files[remote + "/launcher.before"] = b"corrupt"
        (path.parent / "payload-candidate-esphome").write_bytes(b"corrupt")
        (path.parent / "personal.yaml.before").unlink()
        count = self.session.writes
        report = relay.reconcile(self.session, path)
        for key in ("candidate-relay-service_panneau", "launcher_panneau", "candidate-esphome_pc", "yaml_pc"):
            self.assertFalse(report["controles"][key])
        self.assertEqual(self.session.writes, count)

    def test_changed_panel_rejected_and_reboot_requires_revalidation(self):
        self.prepare()
        path = self.journal()
        self.state["MAC"] = "02:00:00:00:00:02"
        count = len(self.session.scripts)
        with self.assertRaises(relay.AssistantError):
            relay.reconcile(self.session, path)
        self.assertEqual(len(self.session.scripts), count)
        self.state["MAC"] = MAC
        self.state["BOOT"] = "22222222-2222-2222-2222-222222222222"
        report = relay.reconcile(self.session, path)
        self.assertFalse(report["meme_demarrage"])
        self.assertIn("contrôle manuel", report["etat"])

    def test_journal_paths_cannot_be_redirected_to_arbitrary_files(self):
        self.prepare()
        path = self.journal()
        original = json.loads(path.read_text())
        variants = []
        for target in ("/etc/shadow", relay.BASE + "/esphome/prefs/../esphome", "/tmp/x;reboot"):
            record = copy.deepcopy(original)
            record["relay_stage"]["original"]["files"]["pref_0"]["target"] = target
            variants.append(record)
        record = copy.deepcopy(original)
        record["relay_stage"]["payloads"]["../../etc/shadow"] = record["relay_stage"]["payloads"].pop("candidate-esphome")
        variants.append(record)
        record = copy.deepcopy(original)
        record["job"] = "../unsafe"
        variants.append(record)
        for record in variants:
            path.write_text(json.dumps(record))
            count = len(self.session.scripts)
            with self.assertRaises(relay.AssistantError):
                relay.reconcile(self.session, path)
            self.assertEqual(len(self.session.scripts), count)

    def test_local_symlink_is_not_accepted_as_a_backup(self):
        self.prepare()
        path = self.journal()
        backup = path.parent / "program.before"
        backup.unlink()
        target = self.parent / "same-content"
        target.write_bytes(self.original[relay.FIXED["program"]])
        backup.symlink_to(target)
        report = relay.reconcile(self.session, path)
        self.assertFalse(report["controles"]["program_pc"])

    def test_inventory_rejects_duplicate_unsafe_or_unknown_entries(self):
        original = self.session.inventory()
        for output in (original + original.splitlines()[2] + "\n", original.replace("pref:panel.prefs ", "pref:../secret "),
                       original.replace("0:700:1:", "0:700:2:"), original + "ASSIST_RELAY_unexpected\n",
                       original.replace("PREFS present", "PREFS absent")):
            self.session.inventory_hook = lambda _, output=output: output
            with self.assertRaises(relay.AssistantError):
                self.prepare()
            self.assertFalse(self.session.lock)
            self.assertFalse(self.session.uploads)

    def test_console_echoes_prompts_and_blank_lines_are_not_inventory_data(self):
        self.session.inventory_hook = lambda output: "root# sh <<'SCRIPT'\r\n" + relay._snapshot_script() + "\r\n" + output + "\r\n"
        self.prepare()
        self.assert_inactive()


class ShellInventoryTests(unittest.TestCase):
    def test_real_shell_inventory_and_preference_symlink_refusal_in_temporary_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / "data/tpp06-cutter"
            (base / "esphome/prefs").mkdir(parents=True)
            fixed = {name: root / target.lstrip("/") for name, target in relay.FIXED.items()}
            for name, path in fixed.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                value = {"mode": "esphome", "boot_policy": "persistent", "network_mode": "isolated",
                         "local_control_confirmed": "yes", "persistent_confirmed": "yes"}.get(name, "synthetic")
                path.write_text(value + "\n")
                path.chmod(0o700)
            pref = base / "esphome/prefs/panel.prefs"
            pref.write_text("private preference\n")
            pref.chmod(0o600)
            script = relay._snapshot_script().replace(relay.BASE, str(base)).replace(
                jobs.LAUNCHER, str(fixed["launcher"])).replace("/var/run/tpp06-relays", str(root / "run/relays")).replace(
                "df -Pk /data ", f"df -Pk {root / 'data'} ")
            # Test files belong to the test runner; emulate panel UID 0 only.
            script = "stat() { command stat \"$@\" | sed 's/^[0-9]*:/0:/'; }\n" + script
            def execute():
                return subprocess.run(["sh"], input=script, text=True, capture_output=True, check=True)
            result = execute()
            self.assertIn("ASSIST_RELAY_FILE pref:panel.prefs 0:600:1:", result.stdout)
            self.assertNotIn("private preference", result.stdout)
            fake = SimpleNamespace(run_root=lambda _: result)
            self.assertEqual(len(relay.snapshot(fake)["files"]), len(relay.FIXED) + 1)
            pref.unlink()
            pref.symlink_to(fixed["program"])
            with self.assertRaises(subprocess.CalledProcessError):
                execute()
            pref.unlink()
            import os
            os.mkfifo(pref)
            # A FIFO must fail before hashing; otherwise a missing writer hangs
            # the maintenance console indefinitely.
            result = subprocess.run(["sh"], input=script, text=True, capture_output=True, timeout=3)
            self.assertNotEqual(result.returncode, 0)


class RoutingTests(unittest.TestCase):
    def test_gui_routes_preparation_and_read_only_check_without_reboot(self):
        from tpp06_assistant import Assistant
        from unittest.mock import Mock
        app = Assistant.__new__(Assistant)
        app.values = lambda: ("192.0.2.1", "synthetic", "adb")
        app.start = lambda title, run, kind: run()
        data = {"parent": "private-folder", "firmware": "candidate", "service": "service",
                "personal_yaml": "private-yaml", "journal": "private-journal"}
        app.operation_form = Mock(return_value=data)
        with patch("tpp06_assistant_core.connect_adb", return_value="fake-session"), \
             patch.object(relay, "prepare", return_value={}) as prepare, \
             patch.object(relay, "reconcile", return_value={}) as reconcile, \
             patch.object(jobs, "reboot_prepared") as reboot:
            app.operation("relay-stage")
            prepare.assert_called_once_with("fake-session", "private-folder", "candidate", "service", "private-yaml")
            self.assertTrue(app.operation_form.call_args.kwargs["mutating"])
            app.operation("relay-status")
            reconcile.assert_called_once_with("fake-session", "private-journal")
            self.assertFalse(app.operation_form.call_args.kwargs["mutating"])
            reboot.assert_not_called()

    def test_gui_tools_is_explicit_and_never_calls_relay_activation(self):
        from tpp06_assistant import Assistant
        from unittest.mock import Mock
        app = Assistant.__new__(Assistant)
        app.values = lambda: ("192.0.2.1", "synthetic", "adb")
        app.start = lambda title, run, kind: run()
        app.operation_form = Mock(return_value={"parent": "private-folder", "artifacts": "tools-folder"})
        with patch("tpp06_assistant_core.connect_adb", return_value="fake-session"), \
             patch("tpp06_relay_tools.prepare", return_value={}) as prepare, \
             patch.object(relay, "prepare") as stage, patch.object(jobs, "reboot_prepared") as reboot:
            app.operation("relay-tools")
            prepare.assert_called_once_with("fake-session", "private-folder", "tools-folder")
            self.assertTrue(app.operation_form.call_args.kwargs["mutating"])
            stage.assert_not_called()
            reboot.assert_not_called()

if __name__ == "__main__":
    unittest.main()
