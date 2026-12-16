"""Real temporary-file transactions; no panel, service, reboot or GPIO access."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import tpp06_assistant_jobs as jobs
import tpp06_assistant_relays as stage
import tpp06_relay_handoff as handoff
import tpp06_relay_contract as contract
from test_tpp06_assistant_elf import synthetic

BOOT = "11111111-1111-1111-1111-111111111111"
STATE = {"MAC": "02:00:00:00:00:01", "BOOT": BOOT,
         "esphome_actif": True, "application_tuya_active": False}


class LocalSession:
    """Run shell operations in a disposable mapped tree, with write failpoints.

    Only UID, available space, sync and reboot are simulated. File types, mode,
    hashes, hard links, cp/mv and POSIX test guards use the real local filesystem.
    The relay binaries are synthetic ELF data and are NEVER executed.
    """
    host = "192.0.2.1"

    def __init__(self, root):
        self.root = root
        self.state = STATE.copy()
        self.scripts = []
        self.uploads = []
        self.free_kib = 25620
        self.fail_at = 0
        self.fail_before = False
        self.other_device = False
        self.reboots = 0
        self.probe_rc = 0
        self.probe_output = "TPP06_RUNTIME_PREFLIGHT_V1 OK"
        self.probe_calls = []
        self.after_script = lambda: None
        self.count = root / "write-count"
        self.count.write_text("0")
        self.trace = root / "write-trace"
        self.trace.touch()
        for name in ("data", "etc/init.d", "var/run", "tmp", "proc/sys/kernel/random"):
            (root / name).mkdir(parents=True, exist_ok=True)
        for name, target in stage.FIXED.items():
            value = {"mode": "esphome", "boot_policy": "persistent", "network_mode": "isolated",
                     "local_control_confirmed": "yes", "persistent_confirmed": "yes"}.get(name, "original")
            path = self.path(target)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(value + "\n")
            path.chmod(0o755 if name == "launcher" else 0o700)
        prefs = self.path(stage.BASE + "/esphome/prefs")
        prefs.mkdir()
        (prefs / "panel.prefs").write_text("private-original-preferences")
        (prefs / "panel.prefs").chmod(0o600)

    def path(self, remote):
        return self.root / remote.lstrip("/")

    @property
    def writes(self):
        return int(self.count.read_text())

    def run_root(self, script, check=True):
        self.scripts.append(script)
        self.path("/proc/sys/kernel/random/boot_id").write_text(self.state["BOOT"] + "\n")
        # Reject any accidental live-control command before launching a shell.
        for forbidden in ("/sys/class/gpio", "/dev/input", "--serve-switch", "--supervise-switch", "kill ", "rm "):
            if forbidden in script:
                raise AssertionError("Forbidden live command in offline test: " + forbidden)
        # Synthetic ARM bytes are NEVER executed. Only this exact read-only
        # dispatch is replaced; real chmod, boot guards and failure handling run.
        probe = re.search(r"^(/data/[^\n ]+) --tpp06-runtime-preflight ([^\n]+) \|\| probe_rc=\$\?$", script, re.M)
        if probe:
            self.probe_calls.append(probe[1])
            script = script[:probe.start()] + "tpp_probe || probe_rc=$?" + script[probe.end():]
        if "/sbin/reboot" in script:
            script = re.sub(r"nohup sh -c .*", "tpp_change reboot", script)
        for prefix in ("/data", "/etc", "/var", "/tmp", "/proc"):
            script = script.replace(prefix + "/", str(self.root) + prefix + "/") if prefix != "/tmp" else script
        # /data appears without slash in df. /tmp is limited to known locks;
        # do not rewrite the temporary root already inserted by the mapping.
        script = script.replace("df -Pk /data ", f"df -Pk {self.root}/data ")
        script = script.replace("/tmp/tpp06-nand.lock", str(self.root) + "/tmp/tpp06-nand.lock")
        qroot = shlex.quote(str(self.root))
        wrapper = f"""
TPP_TEST_ROOT={qroot}
tpp_begin() {{
  n=$(cat "$TPP_TEST_ROOT/write-count")
  if [ {int(self.fail_before)} = 1 ] && [ "$((n + 1))" = {self.fail_at} ]; then exit 73; fi
}}
tpp_done() {{
  n=$(cat "$TPP_TEST_ROOT/write-count"); n=$((n + 1))
  printf '%s' "$n" > "$TPP_TEST_ROOT/write-count"
  printf '%s\\n' "$*" >> "$TPP_TEST_ROOT/write-trace"
  if [ {int(self.fail_before)} = 0 ] && [ "$n" = {self.fail_at} ]; then exit 73; fi
}}
tpp_change() {{ tpp_begin; tpp_done "$@"; }}
stat() {{
  if [ {int(self.other_device)} = 1 ] && [ "$2" = %d ] && [ -d "$3" ]; then echo 123456; return; fi
  command stat "$@" | sed 's/^[0-9]*:/0:/'
}}
df() {{ printf 'Filesystem 1024-blocks Used Available Capacity Mounted\\nmock 39424 0 {self.free_kib} 0%% /data\\n'; }}
sync() {{ tpp_change sync; }}
tpp_probe() {{ printf '%s\\n' {shlex.quote(self.probe_output)}; return {self.probe_rc}; }}
"""
        for command in ("mkdir", "rmdir", "cp", "mv", "chmod"):
            wrapper += f'{command}() {{ tpp_begin; command {command} "$@" || return $?; tpp_done {command} "$@"; }}\n'
        result = subprocess.run(["sh"], input=wrapper + script, text=True, capture_output=True, timeout=4)
        self.reboots = self.trace.read_text().splitlines().count("reboot")
        self.after_script()
        if check and result.returncode:
            raise OSError("Simulated remote failure: " + result.stderr)
        return result

    def upload(self, local, remote):
        if self.fail_before and self.writes + 1 == self.fail_at:
            raise OSError("Interrupted upload before write")
        shutil.copyfile(local, self.path(remote))
        self.path(remote).chmod(0o600)
        self.uploads.append(remote)
        self.run_root("tpp_done upload")

    def download(self, remote, local):
        shutil.copyfile(self.path(remote), local)
        Path(local).chmod(0o600)

    def remote_checksum(self, remote):
        path = self.path(remote)
        return ("sha256", jobs.sha256_file(path)) if path.is_file() else None


@unittest.skipUnless(importlib.util.find_spec("elftools"), "pyelftools required")
class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="relay-handoff-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.parent = self.root / "private"
        self.parent.mkdir()
        self.remote = self.root / "panel"
        self.remote.mkdir()
        self.session = LocalSession(self.remote)
        self.firmware, self.service, self.yaml = [self.parent / name for name in ("firmware", "service", "personal.yaml")]
        self.firmware.write_bytes(synthetic(contract=contract.CLIENT_ACTIVE, preflight=contract.PREFLIGHT))
        self.service.write_bytes(synthetic(arch=5, contract=contract.SERVICE,
                                           contract_section=".tpp06.service", preflight=contract.PREFLIGHT))
        self.yaml.write_text("# private synthetic config\n")
        for target in (stage, handoff):
            patcher = patch.object(target, "compatible_session", side_effect=lambda s: s)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(jobs, "identity", side_effect=lambda s: s.state.copy())
        patcher.start()
        self.addCleanup(patcher.stop)
        result = stage.prepare(self.session, self.parent, self.firmware, self.service, self.yaml)
        self.journal = Path(result["journal_prive"])
        self.staged = json.loads(self.journal.read_text())
        self.original = copy.deepcopy(self.staged["relay_stage"]["original"])
        self.stage_writes = self.session.writes
        self.stage_uploads = list(self.session.uploads)

    def install(self, confirmed=True):
        return handoff.install(self.session, self.parent, self.journal, confirmed_on_site=confirmed)

    def handoff_journal(self):
        return next(p for p in self.parent.glob("tpp06-operation-*/operation.json") if p != self.journal)

    def assert_backups(self):
        remote = "/data/tpp06-assistant/" + self.staged["job"]
        for name, item in self.original["files"].items():
            self.assertTrue(stage._local_matches(self.journal.parent / (name + ".before"), item))
            self.assertTrue(stage._remote_matches(self.session, remote + "/" + name + ".before", item))

    def assert_boot_safe(self):
        guard = self.session.path(handoff.GUARD)
        commit = self.session.path(handoff.TARGETS["commit"][0])
        if commit.exists():
            self.assertTrue(handoff.inspect(self.session, self.handoff_journal())["fichiers_installes_conformes"])
        elif guard.exists():
            # The actual boot predicate must fail closed while migration is held.
            source = (jobs.PROJECT_ROOT / "device/tpp06-multiboot.sh").read_text()
            predicate = source[source.index("relay_migration_selected() {"):source.index("start_independent_relays() {")]
            script = "BASE=" + str(self.session.path(stage.BASE)) + "\n" + predicate + "\nrelay_file_checks_init() { return 0; }\nrelay_migration_committed"
            # Already mapped BASE, run locally (no functions with hardware access).
            result = subprocess.run(["sh"], input=script, capture_output=True, text=True, timeout=3)
            self.assertNotEqual(result.returncode, 0)
        else:
            item = self.original["files"]["program"]
            self.assertEqual(self.session.remote_checksum(item["target"]), ("sha256", item["sha256"]))
            self.assertFalse(self.session.path(handoff.RELAY).exists())
        self.assertEqual(self.session.reboots, 0)

    def test_reuses_stage_preserves_backups_and_commits_last_without_reboot(self):
        result = self.install()
        journal = Path(result["journal_prive"])
        self.assertEqual(result["etat"], "handoff-awaiting-reboot")
        self.assertFalse(result["redemarrage_envoye"])
        self.assertEqual([p.rsplit("/", 1)[1] for p in self.session.uploads[len(self.stage_uploads):]], ["commissioned", "commit"])
        record = json.loads(journal.read_text())
        self.assertEqual(record["backups"], {})  # original verified backup is reused
        trace = self.session.trace.read_text().splitlines()
        later = trace[self.stage_writes:]
        copies = [line for line in later if line.startswith("cp ")]
        self.assertEqual(len(copies), 1)
        self.assertIn("candidate-supervisor.sh", copies[0])
        moves = [line for line in later if line.startswith("mv ")]
        self.assertTrue(moves[-1].endswith("/relay-migration/commit"))
        self.assert_backups()
        self.assert_boot_safe()
        self.assertTrue(handoff.inspect(self.session, journal)["fichiers_installes_conformes"])
        self.assertFalse(self.session.path("/data/tpp06-assistant.lock").exists())
        writes = self.session.writes
        with self.assertRaises((jobs.AssistantError, OSError)):
            self.install()
        self.assertEqual(self.session.writes, writes)

    def test_runtime_failure_stops_before_any_active_change(self):
        for rc, output in ((1, "TPP06_RUNTIME_PREFLIGHT_V1 FAIL lstat-directory errno=38"),
                           (0, "legacy binary help"), (0, "TPP06_RUNTIME_PREFLIGHT_V1 OK\nTPP06_RUNTIME_PREFLIGHT_V1 OK")):
            with self.subTest(rc=rc, output=output):
                # Each scenario uses a fresh disposable test transaction.
                with tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    remote, parent = root / "panel", root / "private"
                    remote.mkdir(); parent.mkdir()
                    session = LocalSession(remote)
                    staged = stage.prepare(session, parent, self.firmware, self.service, self.yaml)
                    session.probe_rc, session.probe_output = rc, output
                    with self.assertRaises((jobs.AssistantError, OSError)):
                        handoff.install(session, parent, staged["journal_prive"], confirmed_on_site=True)
                    self.assertEqual(len(session.probe_calls), 1)
                    record = json.loads(Path(staged["journal_prive"]).read_text())
                    for item in record["relay_stage"]["original"]["files"].values():
                        self.assertEqual(session.remote_checksum(item["target"]), ("sha256", item["sha256"]))
                    self.assertFalse(session.path(handoff.GUARD).exists())
                    self.assertFalse(session.path(handoff.RELAY).exists())
                    self.assertEqual(session.reboots, 0)
                    self.assertEqual(session.path(session.probe_calls[0]).stat().st_mode & 0o777, 0o600)

    def test_both_candidates_are_probed_before_launcher_replacement(self):
        self.install()
        self.assertEqual([path.rsplit("/", 1)[-1] for path in self.session.probe_calls],
                         ["candidate-relay-service", "candidate-esphome"])
        probes = [i for i, script in enumerate(self.session.scripts) if "--tpp06-runtime-preflight" in script]
        launcher_write = next(i for i, script in enumerate(self.session.scripts)
                              if "cp " in script and "candidate-supervisor.sh" in script)
        self.assertLess(max(probes), launcher_write)

    def test_legacy_preflight_missing_rejected_without_executing_candidate(self):
        with patch.object(handoff, "check_preflight", side_effect=jobs.AssistantError("legacy preflight absent")):
            with self.assertRaisesRegex(jobs.AssistantError, "legacy"):
                self.install()
        self.assertEqual(self.session.probe_calls, [])
        self.assertEqual(self.session.writes, self.stage_writes)

    def test_loss_before_and_after_every_remote_write_is_read_only_on_inspection(self):
        saved_remote, saved_private = self.root / "saved-panel", self.root / "saved-private"
        shutil.copytree(self.remote, saved_remote)
        shutil.copytree(self.parent, saved_private)
        self.install()
        total = self.session.writes
        for before in (False, True):
            for fail_at in range(self.stage_writes + 1, total + 1):
                with self.subTest(before=before, write=fail_at - self.stage_writes):
                    # Test-only reset of validated disposable trees, never a device.
                    shutil.rmtree(self.remote)
                    shutil.rmtree(self.parent)
                    shutil.copytree(saved_remote, self.remote)
                    shutil.copytree(saved_private, self.parent)
                    self.session.fail_at, self.session.fail_before = fail_at, before
                    with self.assertRaises(OSError):
                        self.install()
                    path = self.handoff_journal()
                    data, writes = path.read_bytes(), self.session.writes
                    lock = self.session.path("/data/tpp06-assistant.lock").exists()
                    handoff.inspect(self.session, path)
                    self.assertEqual(path.read_bytes(), data)
                    self.assertEqual(self.session.writes, writes)
                    self.assertEqual(self.session.path("/data/tpp06-assistant.lock").exists(), lock)
                    self.assert_backups()
                    self.assert_boot_safe()

    def test_no_confirmation_no_writes(self):
        writes = self.session.writes
        with self.assertRaises(jobs.AssistantError):
            self.install(False)
        self.assertEqual(self.session.writes, writes)

    def test_space_plan_counts_only_one_backup_and_data_payload(self):
        original = copy.deepcopy(self.original)
        original["files"]["program"]["bytes"] = 10630940
        payloads = copy.deepcopy(self.staged["relay_stage"]["payloads"])
        payloads["candidate-esphome"]["bytes"] = 3295248
        payloads["candidate-relay-service"]["bytes"] = 446848
        plan = stage.space_plan(original, payloads)
        self.assertEqual(plan["reserve"], 8 * 1024 * 1024)
        # Actual last free-space reading, less BOTH retained BusyBox copies.
        self.assertLess(plan["before_stage"] + 2 * 1110016, 25620 * 1024)
        self.assertLess(plan["after_stage"], 9 * 1024 * 1024)
        self.session.free_kib = (plan["after_stage"] - 1) // 1024
        writes = self.session.writes
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(self.session.writes, writes)

    def test_changed_device_boot_or_active_file_refuses_install_before_writes(self):
        for name in ("MAC", "BOOT", "program"):
            with self.subTest(name=name):
                saved = self.session.path(stage.FIXED["program"]).read_bytes()
                if name == "program":
                    self.session.path(stage.FIXED[name]).write_text("different OTA")
                else:
                    self.session.state[name] = "02:00:00:00:00:02" if name == "MAC" else "22222222-2222-2222-2222-222222222222"
                writes = self.session.writes
                with self.assertRaises(jobs.AssistantError):
                    self.install()
                self.assertEqual(self.session.writes, writes)
                self.session.state = STATE.copy()
                self.session.path(stage.FIXED["program"]).write_bytes(saved)

    def test_different_filesystem_refused_without_copy_fallback(self):
        self.session.other_device = True
        with self.assertRaises(OSError):
            self.install()
        self.assert_boot_safe()
        self.assertFalse(self.session.path(handoff.TARGETS["commit"][0]).exists())
        copies = [line for line in self.session.trace.read_text().splitlines()[self.stage_writes:] if line.startswith("cp ")]
        self.assertEqual(len(copies), 1)

    def test_corruption_before_commit_blocks_reboot_and_does_not_repair(self):
        self.install()
        path = self.handoff_journal()
        for target in (handoff.TARGETS["candidate-esphome"][0], handoff.TARGETS["commissioned"][0],
                       self.original["files"]["mode"]["target"]):
            local = self.session.path(target)
            saved = local.read_bytes()
            local.write_bytes(b"corrupt")
            writes = self.session.writes
            self.assertFalse(handoff.inspect(self.session, path)["fichiers_installes_conformes"])
            with self.assertRaises(jobs.AssistantError):
                handoff.reboot(self.session, path, confirmed_on_site=True)
            self.assertEqual(self.session.writes, writes)
            local.write_bytes(saved)

    def test_corrupt_temporary_copy_or_backup_stops_before_commit(self):
        hit = []
        def corrupt():
            candidates = list(self.session.path(stage.BASE).glob("tpp06-relay-start.sh.relay-*"))
            if candidates and not hit:
                hit.append(True)
                candidates[0].write_bytes(b"bad copy")
        self.session.after_script = corrupt
        with self.assertRaises(jobs.AssistantError):
            self.install()
        self.assertEqual(hit, [True])
        self.assertFalse(self.session.path(handoff.TARGETS["commit"][0]).exists())
        self.assert_boot_safe()

    def test_depleted_space_after_hold_leaves_interlock_and_original_program(self):
        def consume_space():
            if self.session.path(handoff.GUARD).exists():
                self.session.free_kib = 8191
        self.session.after_script = consume_space
        with self.assertRaises(OSError):
            self.install()
        self.assert_boot_safe()
        item = self.original["files"]["program"]
        self.assertEqual(self.session.remote_checksum(item["target"]), ("sha256", item["sha256"]))

    def test_boot_changed_during_handoff_prevents_next_write(self):
        def change_boot():
            if self.session.path(handoff.GUARD).exists():
                self.session.state["BOOT"] = "22222222-2222-2222-2222-222222222222"
        self.session.after_script = change_boot
        with self.assertRaises(OSError):
            self.install()
        self.assert_boot_safe()
        self.assertFalse(handoff.inspect(self.session, self.handoff_journal())["meme_demarrage"])

    def test_existing_maintenance_lock_prevents_second_operation(self):
        self.session.path("/data/tpp06-assistant.lock").mkdir()
        writes = self.session.writes
        with self.assertRaises(OSError):
            self.install()
        self.assertEqual(self.session.writes, writes)
        self.assertTrue(self.session.path("/data/tpp06-assistant.lock").is_dir())

    def test_existing_temporary_file_is_never_overwritten(self):
        install_file = handoff._install
        collisions = []
        def collide(job, name, **kwargs):
            temporary = self.session.path(handoff.TARGETS[name][0] + ".relay-" + job.record["job"])
            temporary.write_bytes(b"preserve-existing-file")
            collisions.append(temporary)
            return install_file(job, name, **kwargs)
        with patch.object(handoff, "_install", side_effect=collide):
            with self.assertRaises(OSError):
                self.install()
        self.assertEqual(len(collisions), 1)
        self.assertEqual(collisions[0].read_bytes(), b"preserve-existing-file")
        item = self.original["files"]["launcher"]
        self.assertEqual(self.session.remote_checksum(item["target"]), ("sha256", item["sha256"]))
        self.assert_boot_safe()

    def test_inventory_refuses_existing_service_migration_or_socket_before_reading_files(self):
        for path in (handoff.RELAY, handoff.GUARD, "/var/run/tpp06-relays/control.sock"):
            with self.subTest(path=path):
                target = self.session.path(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"present")
                with self.assertRaises(OSError):
                    stage.snapshot(self.session)
                target.unlink()

    def test_inventory_refuses_a_symlinked_program_directory(self):
        program_dir = self.session.path(stage.BASE + "/esphome")
        saved = program_dir.with_name("preserved-esphome")
        program_dir.rename(saved)
        program_dir.symlink_to(saved, target_is_directory=True)
        with self.assertRaises(OSError):
            stage.snapshot(self.session)

    def test_altered_markers_cannot_be_legitimized_by_changing_journal_hash(self):
        self.install()
        path = self.handoff_journal()
        for name in ("commit", "commissioned"):
            local = self.session.path(handoff.TARGETS[name][0])
            data = local.read_bytes()
            journal = path.read_bytes()
            corrupted = data.replace(b"1", b"2") if b"1" in data else data + b"x"
            local.write_bytes(corrupted)
            record = json.loads(journal)
            record["handoff"]["files"][name] = {"bytes": len(corrupted), "sha256": hashlib.sha256(corrupted).hexdigest()}
            path.write_text(json.dumps(record))
            self.assertFalse(handoff.inspect(self.session, path)["fichiers_installes_conformes"])
            with self.assertRaises(jobs.AssistantError):
                handoff.reboot(self.session, path, confirmed_on_site=True)
            local.write_bytes(data)
            path.write_bytes(journal)

    def test_local_journal_failure_never_runs_the_next_remote_phase(self):
        original_phase = jobs.Job.phase
        def fail_phase(job, value):
            original_phase(job, value)
            if value == "handoff-commit-intent":
                raise OSError("PC disconnected after durable local intent")
        with patch.object(jobs.Job, "phase", fail_phase):
            with self.assertRaises(OSError):
                self.install()
        self.assertFalse(self.session.path(handoff.TARGETS["commit"][0]).exists())
        self.assertTrue(self.session.path("/data/tpp06-assistant.lock").exists())
        self.assert_boot_safe()

    def test_read_only_inspector_refuses_links_and_fifo_without_hashing_them(self):
        self.install()
        path = self.handoff_journal()
        binary = self.session.path(handoff.TARGETS["candidate-esphome"][0])
        saved = binary.read_bytes()
        other = self.parent / "other-binary"
        other.write_bytes(saved)
        for kind in ("symlink", "hardlink", "fifo"):
            binary.unlink()
            if kind == "symlink":
                binary.symlink_to(other)
            elif kind == "hardlink":
                binary.hardlink_to(other)
                binary.chmod(0o700)
            else:
                import os
                os.mkfifo(binary)
            writes = self.session.writes
            self.assertFalse(handoff.inspect(self.session, path)["fichiers_installes_conformes"])
            self.assertEqual(self.session.writes, writes)

    def test_reboot_intent_is_durable_and_never_replayed_even_on_lost_reply(self):
        self.install()
        path = self.handoff_journal()
        # Exclusive claim + sync precede the actual reboot request.
        self.session.fail_at = self.session.writes + 3
        with self.assertRaises(OSError):
            handoff.reboot(self.session, path, confirmed_on_site=True)
        self.assertEqual(json.loads(path.read_text())["phase"], "handoff-reboot-intent")
        self.assertEqual(self.session.reboots, 1)
        with self.assertRaises(jobs.AssistantError):
            handoff.reboot(self.session, path, confirmed_on_site=True)
        self.assertEqual(self.session.reboots, 1)

    def test_lost_reply_to_device_claim_prevents_reboot_from_stale_journal(self):
        self.install()
        path = self.handoff_journal()
        stale = path.read_bytes()
        self.session.fail_at = self.session.writes + 1
        with self.assertRaises(OSError):
            handoff.reboot(self.session, path, confirmed_on_site=True)
        self.assertTrue(self.session.path(handoff.REBOOT_CLAIM).is_dir())
        self.assertEqual(self.session.reboots, 0)
        path.write_bytes(stale)  # another PC's old copy cannot replay the request
        writes = self.session.writes
        report = handoff.inspect(self.session, path)
        self.assertTrue(report["demande_reboot_presente_sur_panneau"])
        with self.assertRaises(jobs.AssistantError):
            handoff.reboot(self.session, path, confirmed_on_site=True)
        self.assertEqual(self.session.writes, writes)
        self.assertEqual(self.session.reboots, 0)

    def test_reboot_refuses_an_outstanding_maintenance_lock(self):
        self.install()
        self.session.path("/data/tpp06-assistant.lock").mkdir()
        with self.assertRaises(OSError):
            handoff.reboot(self.session, self.handoff_journal(), confirmed_on_site=True)
        self.assertFalse(self.session.path(handoff.REBOOT_CLAIM).exists())
        self.assertEqual(self.session.reboots, 0)

    def test_reboot_needs_fresh_confirmation_and_inspection_never_creates_claim(self):
        self.install()
        path = self.handoff_journal()
        writes = self.session.writes
        with self.assertRaises(jobs.AssistantError):
            handoff.reboot(self.session, path)
        report = handoff.inspect(self.session, path)
        self.assertFalse(report["demande_reboot_presente_sur_panneau"])
        self.assertEqual(self.session.writes, writes)

    def test_malformed_journal_refused_before_contact(self):
        self.install()
        path = self.handoff_journal()
        original = json.loads(path.read_text())
        variants = []
        for source_job in ("../x", "x;reboot", original["job"]):
            record = copy.deepcopy(original)
            record["handoff"]["source_job"] = source_job
            variants.append(record)
        record = copy.deepcopy(original)
        record["handoff"]["stage"]["original"]["files"]["program"]["target"] = "/etc/shadow"
        variants.append(record)
        record = copy.deepcopy(original)
        record["handoff"]["files"]["commissioned"]["sha256"] = "x;reboot"
        variants.append(record)
        for record in variants:
            path.write_text(json.dumps(record))
            scripts = len(self.session.scripts)
            with self.assertRaises(jobs.AssistantError):
                handoff.inspect(self.session, path)
            self.assertEqual(len(self.session.scripts), scripts)


if __name__ == "__main__":
    unittest.main()
