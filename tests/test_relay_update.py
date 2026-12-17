"""Installed-service update using disposable files; no panel or GPIO access."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import tpp06_assistant_jobs as jobs
import tpp06_relay_update as update
import tpp06_relay_contract as contract
from test_relay_handoff import LocalSession
from test_tpp06_assistant_elf import synthetic


class Session(LocalSession):
    def __init__(self, root):
        super().__init__(root)
        self.active_digest = None
        self.ready = True

    def run_root(self, script, check=True):
        if "# TPP06_RELAY_UPDATE_RUNNING_V1" in script:
            self.scripts.append(script)
            expected = re.search(r'test "\$\{digest%% \*\}" = ([0-9a-f]{64})', script)[1]
            ok = expected == self.active_digest and self.ready
            return subprocess.CompletedProcess([], 0 if ok else 1, "V2 1 1 0 0 0 1 0 0 Ready\n", "")
        return super().run_root(script, check)


class RelayUpdateTests(unittest.TestCase):
    def setUp(self):
        for target in (update,):
            p = patch.object(target, "compatible_session", side_effect=lambda s: s)
            p.start(); self.addCleanup(p.stop)
        p = patch.object(jobs, "identity", side_effect=lambda s: s.state.copy())
        p.start(); self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent, self.session, self.candidate = self.fixture(Path(self.tmp.name))

    def fixture(self, root):
        parent, remote = root / "private", root / "panel"
        parent.mkdir(); remote.mkdir()
        session = Session(remote)
        for path in (update.GUARD, update.BASE + "/relay-service"):
            session.path(path).mkdir(mode=0o700)
        old = synthetic(contract=contract.SERVICE, contract_section=".tpp06.service", preflight=contract.PREFLIGHT)
        session.active_digest = hashlib.sha256(old).hexdigest()
        content = {
            "service": old,
            "program": synthetic(contract=contract.CLIENT_ACTIVE, preflight=contract.PREFLIGHT),
            "commissioned": ("TPP06_RELAY_SERVICE_V2\n" + session.active_digest + "\n").encode(),
            "commit": b"TPP06_RELAY_MIGRATION_V1\n" + b"1" * 24 + b"\nCOMMITTED\n",
        }
        for name, source in update.SCRIPTS.items():
            content[name] = (jobs.PROJECT_ROOT / source).read_bytes()
        for name, data in content.items():
            path = session.path(update.FIXED[name])
            path.write_bytes(data)
            path.chmod(update.MODIFIED.get(name, 0o755 if name == "launcher" else 0o700))
        candidate = parent / "candidate-service"
        candidate.write_bytes(synthetic(contract=contract.SERVICE, contract_section=".tpp06.service",
                                        preflight=contract.PREFLIGHT, key_map=b"TPP06_RELAY_KEY_MAP_V1:123\0"))
        return parent, session, candidate

    def install(self, session=None, parent=None, candidate=None, confirmed=True):
        return update.install(session or self.session, parent or self.parent, candidate or self.candidate,
                              confirmed_on_site=confirmed)

    def test_update_keeps_ui_scripts_preferences_and_running_daemon_until_reboot(self):
        before = {name: self.session.path(path).read_bytes() for name, path in update.FIXED.items()}
        prefs = self.session.path(update.BASE + "/esphome/prefs/panel.prefs").read_bytes()
        result = self.install()
        self.assertFalse(result["redemarrage_envoye"])
        self.assertEqual(result["etat"], "update-awaiting-reboot")
        journal = Path(result["journal_prive"])
        plan = json.loads(journal.read_text())["update"]
        for name, data in before.items():
            self.assertEqual((journal.parent / (name + ".before")).read_bytes(), data)
            if name not in update.MODIFIED:
                self.assertEqual(self.session.path(update.FIXED[name]).read_bytes(), data)
        self.assertEqual(self.session.path(update.RELAY).read_bytes(), self.candidate.read_bytes())
        self.assertEqual(self.session.path(update.BASE + "/esphome/prefs/panel.prefs").read_bytes(), prefs)
        self.assertEqual(len(self.session.probe_calls), 1)
        report = update.inspect(self.session, journal)
        self.assertTrue(report["fichiers_installes_conformes"])
        self.assertFalse(report["service_actif_verifie"])
        self.assertTrue(report["meme_demarrage"])
        self.assertEqual(self.session.reboots, 0)
        self.assertEqual(self.session.active_digest, plan["original"]["service"]["sha256"])
        moves = [line for line in self.session.trace.read_text().splitlines() if line.startswith("mv ")]
        self.assertTrue(moves[-1].endswith("/relay-migration/commit"))
        self.assertNotIn("/sbin/reboot", "\n".join(self.session.scripts))

    def test_reboot_separate_once_and_status_verifies_new_running_build(self):
        result = self.install()
        journal = Path(result["journal_prive"])
        with self.assertRaises(jobs.AssistantError):
            update.reboot(self.session, journal)
        self.assertTrue(update.reboot(self.session, journal, confirmed_on_site=True)["redemarrage_envoye"])
        self.assertEqual(self.session.reboots, 1)
        with self.assertRaises(jobs.AssistantError):
            update.reboot(self.session, journal, confirmed_on_site=True)
        self.session.state["BOOT"] = "22222222-2222-2222-2222-222222222222"
        self.session.active_digest = jobs.sha256_file(self.candidate)
        writes = self.session.writes
        report = update.inspect(self.session, journal)
        self.assertTrue(report["service_actif_verifie"])
        self.assertFalse(report["meme_demarrage"])
        self.assertEqual(self.session.writes, writes)

    def test_no_consent_no_network_or_write(self):
        for value in (False, None, 1, "yes"):
            with self.assertRaises(jobs.AssistantError):
                self.install(confirmed=value)
        self.assertFalse(self.session.scripts)
        self.assertEqual(self.session.writes, 0)

    def test_no_op_or_no_space_or_unknown_scripts_fail_before_writes(self):
        self.candidate.write_bytes(self.session.path(update.RELAY).read_bytes())
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.candidate.write_bytes(self.candidate.read_bytes() + b"new")
        self.session.free_kib = 100
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.session.free_kib = 25620
        self.session.path(jobs.LAUNCHER).write_text("unknown variant")
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.writes, 0)

    def test_invalid_candidate_or_runtime_check_never_replaces_active_files(self):
        before = {name: self.session.path(path).read_bytes() for name, path in update.FIXED.items()}
        candidate = self.candidate.read_bytes()
        self.candidate.write_bytes(synthetic(contract=contract.CLIENT_ACTIVE))
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.writes, 0)
        self.candidate.write_bytes(synthetic(contract=contract.SERVICE, contract_section=".tpp06.service"))
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.writes, 0)
        self.candidate.write_bytes(candidate)
        self.session.probe_rc = 1
        with self.assertRaises(OSError):
            self.install()
        for name, data in before.items():
            self.assertEqual(self.session.path(update.FIXED[name]).read_bytes(), data)
        self.assertTrue(self.session.path("/data/tpp06-assistant.lock").exists())

    def test_wrong_mapping_or_legacy_candidate_refused_before_network(self):
        for marker in (None, b"TPP06_RELAY_KEY_MAP_V1:321\0", b"TPP06_RELAY_KEY_MAP_V1:113\0"):
            self.candidate.write_bytes(synthetic(contract=contract.SERVICE, contract_section=".tpp06.service",
                                                preflight=contract.PREFLIGHT, key_map=marker))
            with self.assertRaises(jobs.AssistantError):
                self.install()
        self.assertFalse(self.session.scripts)
        self.assertEqual(self.session.writes, 0)

    def test_inverted_variant_requires_explicit_matching_choice(self):
        self.candidate.write_bytes(synthetic(contract=contract.SERVICE, contract_section=".tpp06.service",
                                            preflight=contract.PREFLIGHT, key_map=b"TPP06_RELAY_KEY_MAP_V1:321\0"))
        result = update.install(self.session, self.parent, self.candidate, confirmed_on_site=True, key_map="321")
        self.assertEqual(result["etat"], "update-awaiting-reboot")
        self.assertEqual(self.session.reboots, 0)

    def test_service_unavailable_and_pending_update_reject_new_install(self):
        self.session.ready = False
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.writes, 0)
        self.session.ready = True
        self.install()
        writes = self.session.writes
        self.candidate.write_bytes(self.candidate.read_bytes() + b"next")
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.writes, writes)

    def test_wrong_device_tampered_paths_and_symlink_records_cannot_send_commands(self):
        result = self.install()
        journal = Path(result["journal_prive"])
        data = json.loads(journal.read_text())
        self.session.state["MAC"] = "02:00:00:00:00:02"
        with self.assertRaises(jobs.AssistantError):
            update.inspect(self.session, journal)
        self.session.state["MAC"] = data["before"]["MAC"]
        data["update"]["original"]["injected;command"] = data["update"]["original"]["program"]
        journal.write_text(json.dumps(data))
        count = len(self.session.scripts)
        with self.assertRaises(jobs.AssistantError):
            update.inspect(self.session, journal)
        self.assertEqual(len(self.session.scripts), count)

    def test_incompatible_installed_client_and_concurrent_ui_change_preserve_service(self):
        original = self.session.path(update.RELAY).read_bytes()
        program = self.session.path(update.FIXED["program"])
        program.write_bytes(synthetic(contract=b"TPP06_RELAY_CLIENT_V2:direct:switch3:1\0"))
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.path(update.RELAY).read_bytes(), original)
        self.assertFalse(self.session.probe_calls)
        with tempfile.TemporaryDirectory() as folder:
            parent, session, candidate = self.fixture(Path(folder))
            def change_ui():
                if session.probe_calls:
                    session.path(update.FIXED["program"]).write_bytes(b"concurrent OTA")
            session.after_script = change_ui
            with self.assertRaises(jobs.AssistantError):
                self.install(session, parent, candidate)
            self.assertEqual(session.path(update.RELAY).read_bytes(), original)

    def test_damaged_backup_or_stale_reboot_journal_never_allows_reboot(self):
        result = self.install()
        journal = Path(result["journal_prive"])
        saved = journal.read_bytes()
        update.reboot(self.session, journal, confirmed_on_site=True)
        journal.write_bytes(saved)  # Simulate another PC holding an older copy.
        with self.assertRaises(jobs.AssistantError):
            update.reboot(self.session, journal, confirmed_on_site=True)
        self.assertEqual(self.session.reboots, 1)
        (journal.parent / "service.before").write_bytes(b"damaged")
        self.assertFalse(update.inspect(self.session, journal)["fichiers_installes_conformes"])

    def test_failure_at_every_write_boundary_never_commits_partial_replacement(self):
        self.install()
        count = self.session.writes
        for fail_before in (False, True):
            for boundary in range(1, count + 1):
                with self.subTest(before=fail_before, boundary=boundary), tempfile.TemporaryDirectory() as folder:
                    parent, session, candidate = self.fixture(Path(folder))
                    original = {name: session.path(update.FIXED[name]).read_bytes() for name in update.MODIFIED}
                    session.fail_before, session.fail_at = fail_before, boundary
                    with self.assertRaises((OSError, jobs.AssistantError)):
                        self.install(session, parent, candidate)
                    commit = session.path(update.COMMIT)
                    if commit.exists():
                        if commit.read_bytes() == original["commit"]:
                            for name in update.MODIFIED:
                                self.assertEqual(session.path(update.FIXED[name]).read_bytes(), original[name])
                        else:
                            self.assertEqual(session.path(update.RELAY).read_bytes(), candidate.read_bytes())
                            self.assertEqual(session.path(update.COMMISSION).read_bytes(),
                                             ("TPP06_RELAY_SERVICE_V2\n" + jobs.sha256_file(candidate) + "\n").encode())
                    else:
                        self.assertTrue(session.path(update.GUARD).is_dir())
                        self.assertTrue(any(parent.glob("tpp06-operation-*/commit.before")))
                    self.assertEqual(session.reboots, 0)

    def test_cli_status_read_only_and_install_requires_confirmation_before_password(self):
        with patch.object(update, "connect_adb") as connect, patch.object(update.getpass, "getpass") as password:
            with self.assertRaises(SystemExit):
                update.main(["install", "--host", "192.0.2.1", "--backup-dir", "private", "--service", "program"])
            connect.assert_not_called(); password.assert_not_called()


if __name__ == "__main__":
    unittest.main()
