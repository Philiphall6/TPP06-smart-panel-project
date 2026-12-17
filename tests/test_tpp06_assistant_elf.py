"""Synthetic ELF metadata, not executable firmware and never run on hardware."""
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from tpp06_assistant_elf import inspect
from tpp06_assistant_core import AssistantError


def synthetic(arch=4, extra=b"", flags=0x05000200, segment_type=1, machine=40,
              contract=None, contract_section=".tpp06.relay", preflight=None, key_map=None):
    attributes = bytes((6, arch)) + extra
    group = b"\1" + struct.pack("<I", 5 + len(attributes)) + attributes
    subsection = b"aeabi\0" + group
    arm = b"A" + struct.pack("<I", 4 + len(subsection)) + subsection
    names = b"\0.shstrtab\0.ARM.attributes\0"
    contract_name_offset = len(names)
    if contract is not None:
        names += contract_section.encode("ascii") + b"\0"
    preflight_name_offset = len(names)
    if preflight is not None:
        names += b".tpp06.preflight\0"
    key_map_name_offset = len(names)
    if key_map is not None:
        names += b".tpp06.keymap\0"
    names_offset = 84
    arm_offset = names_offset + len(names)
    contract_offset = arm_offset + len(arm)
    preflight_offset = contract_offset + len(contract or b"")
    key_map_offset = preflight_offset + len(preflight or b"")
    sections_offset = (key_map_offset + len(key_map or b"") + 3) & ~3
    section_count = 3 + (contract is not None) + (preflight is not None) + (key_map is not None)
    output = bytearray(sections_offset + section_count * 40)
    output[:16] = b"\x7fELF\x01\x01\x01" + bytes(9)
    struct.pack_into("<HHIIIIIHHHHHH", output, 16, 2, machine, 1, 0x10034, 52, sections_offset,
                     flags, 52, 32, 1, 40, section_count, 1)
    struct.pack_into("<IIIIIIII", output, 52, segment_type, 0, 0x10000, 0x10000, 84, 84, 5, 0x1000)
    output[names_offset:names_offset + len(names)] = names
    output[arm_offset:arm_offset + len(arm)] = arm
    if contract is not None:
        output[contract_offset:contract_offset + len(contract)] = contract
        struct.pack_into("<IIIIIIIIII", output, sections_offset + 120, contract_name_offset, 1, 2, 0,
                         contract_offset, len(contract), 0, 0, 1, 0)
    if preflight is not None:
        output[preflight_offset:preflight_offset + len(preflight)] = preflight
        struct.pack_into("<IIIIIIIIII", output, sections_offset + 40 * (3 + (contract is not None)),
                         preflight_name_offset, 1, 2, 0, preflight_offset, len(preflight), 0, 0, 1, 0)
    if key_map is not None:
        output[key_map_offset:key_map_offset + len(key_map)] = key_map
        struct.pack_into("<IIIIIIIIII", output, sections_offset + 40 * (section_count - 1),
                         key_map_name_offset, 1, 2, 0, key_map_offset, len(key_map), 0, 0, 1, 0)
    struct.pack_into("<IIIIIIIIII", output, sections_offset + 40, 1, 3, 0, 0, names_offset, len(names), 0, 0, 1, 0)
    struct.pack_into("<IIIIIIIIII", output, sections_offset + 80, 11, 0x70000003, 0, 0, arm_offset, len(arm), 0, 0, 1, 0)
    return output


@unittest.skipUnless(importlib.util.find_spec("elftools"), "pyelftools dependency not installed")
class ElfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "synthetic"

    def test_portable_armv5te_and_armv5tej_checks(self):
        for arch in (4, 5):
            self.path.write_bytes(synthetic(arch=arch))
            result = inspect(self.path)
            self.assertEqual(result["bytes"], self.path.stat().st_size)
            self.assertEqual(len(result["sha256"]), 64)

    def test_rejects_other_cpu_float_and_dynamic_abi(self):
        for args in ({"arch": 10}, {"extra": b"\x0a\x01"}, {"extra": b"\x1c\x01"},
                     {"flags": 0x05000400}, {"flags": 0x04000200}, {"segment_type": 3}, {"machine": 3}):
            with self.subTest(args=args):
                self.path.write_bytes(synthetic(**args))
                with self.assertRaises(AssistantError):
                    inspect(self.path)

    def test_missing_executable_entry_is_rejected(self):
        data = synthetic()
        struct.pack_into("<I", data, 24, 0x80000000)
        self.path.write_bytes(data)
        with self.assertRaises(AssistantError):
            inspect(self.path)

    def test_assistant_reports_relay_backend_without_executing_or_connecting(self):
        from tpp06_assistant_core import inspect_firmware
        from unittest.mock import patch
        from tpp06_relay_contract import PREFLIGHT
        with patch('socket.create_connection', side_effect=AssertionError('No network')), \
                patch('subprocess.run', side_effect=AssertionError('No execution')):
            for backend in ('direct', 'linux_service'):
                for enabled in (0, 1):
                    self.path.write_bytes(synthetic(contract=f'TPP06_RELAY_CLIENT_V2:{backend}:switch3:{enabled}\0'.encode(),
                                                    preflight=PREFLIGHT))
                    report = inspect_firmware(str(self.path))
                    self.assertEqual(report['relais_backend'], backend)
                    self.assertEqual(report['relais_commande'], bool(enabled))
                    self.assertEqual(report['installation_service_linux_requise'], backend == 'linux_service')
                    self.assertTrue(report['diagnostic_linux_sans_gpio'])
                    self.assertNotIn(str(self.path), str(report))
            self.path.write_bytes(synthetic())
            self.assertFalse(inspect_firmware(str(self.path))['diagnostic_linux_sans_gpio'])
            for bad in (b'TPP06_RELAY_CLIENT_V99:direct:switch3:1\0', b'unknown'):
                self.path.write_bytes(synthetic(contract=bad))
                with self.assertRaises(AssistantError):
                    inspect_firmware(str(self.path))
            self.path.write_bytes(synthetic(preflight=b'unknown'))
            with self.assertRaises(AssistantError):
                inspect_firmware(str(self.path))
            self.path.write_bytes(synthetic(contract=b'TPP06_RELAY_SERVICE_V2:switch3\0',
                                            contract_section='.tpp06.service'))
            with self.assertRaisesRegex(AssistantError, 'service relais Linux'):
                inspect_firmware(str(self.path))

    def test_first_install_rejects_service_client_before_device_contact(self):
        import tpp06_assistant_jobs as jobs
        from unittest.mock import Mock, patch
        self.path.write_bytes(synthetic(contract=b'TPP06_RELAY_CLIENT_V2:linux_service:switch3:1\0'))
        session = Mock()
        with patch.object(jobs, 'identity') as identity, patch.object(jobs, 'Job') as job:
            with self.assertRaisesRegex(AssistantError, 'backend direct'):
                jobs.prepare_esphome(session, self.tmp.name, self.path)
            identity.assert_not_called()
            job.assert_not_called()
        self.assertEqual(session.mock_calls, [])


if __name__ == "__main__":
    unittest.main()
