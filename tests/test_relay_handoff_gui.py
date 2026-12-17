"""Guided relay actions with mocked forms/transports; never contact a panel."""
import ast
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tpp06_assistant import Assistant
from tpp06_assistant_i18n import Language
import tpp06_assistant_core as core
import tpp06_assistant_resources as resources
import tpp06_relay_handoff as handoff
import tpp06_relay_update as update
import package_assistant
import package_project


class GuidedRelayTests(unittest.TestCase):
    def setUp(self):
        self.app = Assistant.__new__(Assistant)
        self.app.values = Mock(return_value=("192.0.2.1", "private-test", "adb"))
        self.app.start = Mock(side_effect=lambda title, run, kind: run())
        self.app.append = Mock()
        self.app.operation_form = Mock()
        self.connect = patch.object(core, "connect_adb", return_value="mocked-session")
        self.connected = self.connect.start()
        self.addCleanup(self.connect.stop)

    def test_cancel_each_new_action_never_connects_or_starts_work(self):
        self.app.operation_form.return_value = None
        for action in ("relay-handoff", "relay-handoff-status", "relay-handoff-reboot", "relay-update", "relay-update-status", "relay-update-reboot"):
            self.app.operation(action)
        self.connected.assert_not_called()
        self.app.values.assert_not_called()
        self.app.start.assert_not_called()

    def test_install_and_reboot_require_an_explicit_boolean_for_each_form(self):
        for value in (None, False, 1, "yes", "True"):
            for action in ("relay-handoff", "relay-handoff-reboot", "relay-update", "relay-update-reboot"):
                with self.subTest(value=value, action=action):
                    self.app.operation_form.return_value = {"journal": "record", "parent": "private", "confirmed_on_site": value}
                    self.app.operation(action)
        self.connected.assert_not_called()
        self.app.start.assert_not_called()

    def test_install_only_calls_transaction_and_never_chains_reboot(self):
        self.app.operation_form.return_value = {"journal": "stage-record", "parent": "private", "confirmed_on_site": True}
        with patch.object(handoff, "install", return_value={}) as install, \
             patch.object(handoff, "reboot") as reboot, patch.object(handoff, "inspect") as inspect:
            self.app.operation("relay-handoff")
        install.assert_called_once_with("mocked-session", "private", "stage-record", confirmed_on_site=True)
        reboot.assert_not_called()
        inspect.assert_not_called()
        form = self.app.operation_form.call_args
        self.assertTrue(form.kwargs["mutating"])
        self.assertEqual(form.kwargs["action"], "relay-handoff")
        self.assertIn("Journal de préparation", form.args[1][1][1])
        for warning in ("8 Mio", "UART", "aucune OTA", "NOUVEAU journal"):
            self.assertIn(warning, form.args[2])

    def test_check_only_inspects_without_presence_requirement(self):
        self.app.operation_form.return_value = {"journal": "handoff-record"}
        with patch.object(handoff, "install") as install, patch.object(handoff, "reboot") as reboot, \
             patch.object(handoff, "inspect", return_value={}) as inspect:
            self.app.operation("relay-handoff-status")
        inspect.assert_called_once_with("mocked-session", "handoff-record")
        install.assert_not_called()
        reboot.assert_not_called()
        self.assertFalse(self.app.operation_form.call_args.kwargs["mutating"])

    def test_reboot_is_separate_and_cannot_reuse_last_form_consent(self):
        self.app.operation_form.side_effect = [
            {"journal": "stage-record", "parent": "private", "confirmed_on_site": True},
            {"journal": "handoff-record"},
            {"journal": "handoff-record", "confirmed_on_site": True},
        ]
        with patch.object(handoff, "install", return_value={}) as install, \
             patch.object(handoff, "reboot", return_value={}) as reboot:
            self.app.operation("relay-handoff")
            self.app.operation("relay-handoff-reboot")
            reboot.assert_not_called()
            self.app.operation("relay-handoff-reboot")
        install.assert_called_once()
        reboot.assert_called_once_with("mocked-session", "handoff-record", confirmed_on_site=True)
        self.assertTrue(self.app.operation_form.call_args.kwargs["mutating"])

    def test_row_actions_are_ordered_in_the_separate_relay_tab(self):
        tree = ast.parse((core.PROJECT_ROOT / "tools/tpp06_assistant.py").read_text())
        rows = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute) and node.func.attr == "row"
                and isinstance(node.args[0], ast.Name) and node.args[0].id == "relays"]
        rows.sort(key=lambda node: node.lineno)
        self.assertEqual([ast.literal_eval(row.args[3].body.args[0]) for row in rows], [
            "relay-tools", "relay-stage", "relay-status", "relay-handoff", "relay-handoff-status", "relay-handoff-reboot",
            "relay-update", "relay-update-status", "relay-update-reboot"])
        language = Language()
        language.code = "en"
        for row in rows:
            for index in (1, 2):
                source = ast.literal_eval(row.args[index])
                self.assertNotEqual(language.text(source), source)
        self.assertEqual(language.text("5. Relais locaux"), "5. Local relays")

    def test_pinned_tools_requirement_is_connected_to_the_form(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(resources.tool_status(folder, "relay-tools"), {"nandtool": "missing"})
        self.assertEqual(resources.REQUIRED["relay-tools"], resources.REQUIRED["nand"])

    def test_update_uses_shared_cli_backend_and_never_chains_reboot(self):
        self.app.operation_form.return_value = {"parent": "private", "service": "daemon", "confirmed_on_site": True}
        with patch.object(update, "install", return_value={}) as install, patch.object(update, "reboot") as reboot:
            self.app.operation("relay-update")
        install.assert_called_once_with("mocked-session", "private", "daemon", confirmed_on_site=True, key_map="123")
        reboot.assert_not_called()
        self.app.operation_form.return_value = {"journal": "record"}
        with patch.object(update, "inspect", return_value={}) as inspect:
            self.app.operation("relay-update-status")
        inspect.assert_called_once_with("mocked-session", "record")
        self.assertFalse(self.app.operation_form.call_args.kwargs["mutating"])

    def test_source_archive_and_lean_runtime_include_all_handoff_dependencies(self):
        with tempfile.TemporaryDirectory() as folder:
            archive = package_assistant.build(folder)
            with zipfile.ZipFile(archive) as z:
                names = set(z.namelist())
                for name in ("tools/tpp06_relay_handoff.py", "tools/tpp06_assistant_relays.py",
                             "tools/tpp06_relay_contract.py", "tools/tpp06_relay_tools.py", "tools/tpp06_relay_update.py",
                             "device/relay-service/file_checks.sh", "device/tpp06-relay-start.sh"):
                    self.assertIn("TPP06-Assistant/" + name, names)
                    self.assertTrue(package_project.include(name))
                # Source-package tests import this builder; it must remain
                # available there but excluded from the lean user release.
                self.assertIn("TPP06-Assistant/tools/package_project.py", names)
                self.assertFalse(package_project.include("tools/package_project.py"))
                for name in names:
                    self.assertNotIn("secrets.yaml", name)
                    self.assertNotIn("operation.json", name)
                    self.assertNotIn("candidate-esphome", name)


if __name__ == "__main__":
    unittest.main()
