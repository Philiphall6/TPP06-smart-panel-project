"""Opt-in Tk smoke tests. Run on a desktop with TPP06_TEST_TK=1.

The root stays withdrawn and network calls are forbidden by a mock. Window
grabs are stubbed: X11 cannot reliably grab a transient of a withdrawn parent.
Widgets, consent callbacks and dialog result handling still use real Tk.
"""
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tpp06_assistant import Assistant


@unittest.skipUnless(os.environ.get("TPP06_TEST_TK") == "1", "Opt-in desktop test")
class GuiTests(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.network = patch("socket.create_connection", side_effect=AssertionError("No device connections in GUI tests"))
        self.network.start()
        self.addCleanup(self.network.stop)
        grab = patch("tkinter.Toplevel.grab_set")
        grab.start()
        self.addCleanup(grab.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = Assistant(self.root)
        self.addCleanup(self.dispose)
        self.root.update_idletasks()

    def dispose(self):
        for timer in self.root.tk.call("after", "info"):
            self.root.after_cancel(timer)
        self.root.destroy()

    def wait_job(self):
        deadline = time.monotonic() + 3
        while self.app.busy and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(self.app.busy)

    def test_password_never_logged_and_address_change_clears_it(self):
        self.app.host.set("192.0.2.1")
        self.app.start("Test", lambda: "synthetic-private-password", "password")
        self.wait_job()
        self.assertEqual(self.app.password.get(), "synthetic-private-password")
        self.assertNotIn("synthetic-private-password", self.app.log.get("1.0", "end"))
        self.assertNotEqual(self.app.password_entry.cget("show"), "")
        self.app.host.set("192.0.2.2")
        self.assertEqual(self.app.password.get(), "")

    def test_failed_worker_recovers_buttons_without_raw_exception(self):
        def fail():
            raise RuntimeError("synthetic-private-password")
        self.app.start("Test", fail)
        self.wait_job()
        self.assertNotIn("synthetic-private-password", self.app.log.get("1.0", "end"))
        for button, enabled in self.app.buttons:
            self.assertEqual(str(button.cget("state")), "normal" if enabled else "disabled")

    def test_busy_blocks_second_job_and_close(self):
        self.app.busy = True
        calls = []
        self.app.start("Must not run", lambda: calls.append(True))
        self.assertFalse(calls)
        with patch("tkinter.messagebox.showinfo") as warning:
            self.app.close()
        warning.assert_called_once()
        self.assertTrue(self.root.winfo_exists())

    def test_layout_does_not_request_a_tall_unscrollable_window(self):
        self.assertLessEqual(self.root.winfo_reqheight(), 800)

    def test_language_preserves_fields_password_mask_and_translates_dialogs(self):
        self.app.host.set("192.0.2.10")
        self.app.password.set("synthetic-private-password")
        self.app.set_language("en")
        self.assertEqual(self.app.host.get(), "192.0.2.10")
        self.assertEqual(self.app.password.get(), "synthetic-private-password")
        self.assertNotEqual(self.app.password_entry.cget("show"), "")
        self.assertIn("Setup", self.root.title())
        self.assertIn("Software", self.app.tabs.tab(0, "text"))
        with patch("tkinter.messagebox.showinfo") as info:
            self.app.folder_help()
            self.assertEqual(info.call_args.args[0], "Understanding the folders")
            self.assertIn("Both folders are on this computer", info.call_args.args[1])
        self.assertNotIn("synthetic-private-password", self.app.log.get("1.0", "end"))
        self.app.set_language("fr")
        self.assertIn("Logiciels", self.app.tabs.tab(0, "text"))

    def test_form_defaults_and_cancel_create_nothing(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory) / "backups"
            tools = Path(directory) / "tools"
            self.app.backup_parent, self.app.tools_dir = str(parent), str(tools)
            self.app.set_language("en")
            observed = []
            def cancel():
                window = next(child for child in self.root.winfo_children() if child.winfo_class() == "Toplevel")
                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)
                widgets = list(descendants(window))
                entries = [widget.get() for widget in widgets if widget.winfo_class() == "TEntry"]
                labels = [widget.cget("text") for widget in widgets if widget.winfo_class() == "TLabel"]
                observed.append((entries, labels, window.winfo_height()))
                window.destroy()
            self.root.after(100, cancel)
            self.app.operation("logo")
            entries, labels, height = observed[0]
            self.assertIn(str(parent), entries)
            self.assertIn(str(tools), entries)
            self.assertTrue(any(value.endswith("-rgb565.bin") for value in entries))
            self.assertIn("Backups on this computer", labels)
            self.assertLessEqual(height, 700)
            self.assertFalse(parent.exists())
            self.assertFalse(tools.exists())

    def test_adb_form_uses_explicit_post_adb_consent_without_dump(self):
        data = {"parent": "synthetic-private-folder", "artifacts": "synthetic-tools"}
        with patch.object(self.app, "operation_form", return_value=data) as form, \
             patch("tpp06_assistant_jobs.activate_adb", return_value={"etat": "simulation"}) as activate:
            self.app.operation("adb")
            self.wait_job()
            fields = form.call_args.args[1]
            self.assertNotIn("dump", [field[0] for field in fields])
            self.assertIn("APRÈS ADB", form.call_args.args[2])
            self.assertTrue(activate.call_args.kwargs["accept_post_adb_reference"])

    def test_nand_button_routes_to_capture_not_partial_backup(self):
        data = {"parent": "synthetic-private-folder", "artifacts": "synthetic-tools"}
        with patch.object(self.app, "operation_form", return_value=data), \
             patch("tpp06_assistant_core.connect_adb", return_value="fake-session"), \
             patch("tpp06_assistant_nand.capture_reference", return_value={"etat": "simulation"}) as capture, \
             patch("tpp06_assistant_core.backup_panel") as partial:
            self.app.operation("nand")
            self.wait_job()
            capture.assert_called_once()
            self.assertEqual(capture.call_args.args[:3], ("fake-session", data["parent"], data["artifacts"]))
            partial.assert_not_called()

    def test_relay_reboot_form_refuses_unchecked_and_declined_confirmation(self):
        observed = []
        def exercise():
            window = next(child for child in self.root.winfo_children() if child.winfo_class() == "Toplevel")
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            widgets = list(descendants(window))
            entry = next(w for w in widgets if w.winfo_class() == "TEntry")
            checkbox = next(w for w in widgets if w.winfo_class() == "TCheckbutton")
            proceed = next(w for w in widgets if w.winfo_class() == "TButton" and w.cget("text") == "Continuer")
            entry.insert(0, "synthetic-operation.json")
            self.assertFalse(bool(self.root.getvar(checkbox.cget("variable"))))
            with patch("tkinter.messagebox.showerror") as error:
                proceed.invoke()
                error.assert_called_once()
                self.assertTrue(window.winfo_exists())
            checkbox.invoke()
            with patch("tkinter.messagebox.askyesno", return_value=False) as confirm:
                proceed.invoke()
                confirm.assert_called_once()
                self.assertTrue(window.winfo_exists())
            observed.append(True)
            window.destroy()
        self.root.after(100, exercise)
        with patch.object(self.app, "start") as start:
            self.app.operation("relay-handoff-reboot")
            start.assert_not_called()
        self.assertEqual(observed, [True])

    def test_relay_consent_returned_only_after_acceptance_and_not_remembered(self):
        observed = []
        def fill(accept):
            window = next(child for child in self.root.winfo_children() if child.winfo_class() == "Toplevel")
            def descendants(widget):
                for child in widget.winfo_children():
                    yield child
                    yield from descendants(child)
            widgets = list(descendants(window))
            checkbox = next(w for w in widgets if w.winfo_class() == "TCheckbutton")
            observed.append(bool(self.root.getvar(checkbox.cget("variable"))))
            if not accept:
                window.destroy()
                return
            next(w for w in widgets if w.winfo_class() == "TEntry").insert(0, "synthetic-operation.json")
            checkbox.invoke()
            with patch("tkinter.messagebox.askyesno", return_value=True):
                next(w for w in widgets if w.winfo_class() == "TButton" and w.cget("text") == "Continuer").invoke()
        fields = [("journal", "Journal de bascule des relais", "file")]
        self.root.after(100, lambda: fill(True))
        data = self.app.operation_form("Test", fields, "Test", action="relay-handoff-reboot")
        self.assertIs(data["confirmed_on_site"], True)
        self.root.after(100, lambda: fill(False))
        self.assertIsNone(self.app.operation_form("Test", fields, "Test", action="relay-handoff-reboot"))
        self.assertEqual(observed, [False, False])


if __name__ == "__main__":
    unittest.main()
