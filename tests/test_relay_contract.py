"""ELF inspection only, with synthetic files. No ARM binary is executed."""
import importlib.util
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import tpp06_relay_contract as contract
from tpp06_assistant_core import AssistantError
from test_tpp06_assistant_elf import synthetic

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec("elftools"), "pyelftools required")
class ContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "candidate"

    def test_service_and_active_client_are_distinct(self):
        self.path.write_bytes(synthetic(contract=contract.CLIENT_ACTIVE))
        self.assertTrue(contract.check(self.path)["relais_commande"])
        with self.assertRaises(AssistantError):
            contract.check(self.path, "service")
        self.path.write_bytes(synthetic(contract=contract.SERVICE, contract_section=".tpp06.service"))
        self.assertEqual(contract.check(self.path, "service")["relais_protocole"], 2)
        with self.assertRaises(AssistantError):
            contract.check(self.path)

    def test_no_version_pin_but_real_backend_and_control_required(self):
        for value in (None, b"TPP06_RELAY_CLIENT_V2:direct:switch3:1\0", b"TPP06_RELAY_CLIENT_V1:linux_service:switch3:1\0",
                      contract.CLIENT_ACTIVE + b"x", contract.CLIENT_ACTIVE[:-1], contract.CLIENT_OBSERVER):
            self.path.write_bytes(synthetic(contract=value))
            with self.assertRaises(AssistantError):
                contract.check(self.path)
        self.path.write_bytes(synthetic(contract=contract.CLIENT_OBSERVER))
        self.assertFalse(contract.check(self.path, require_control=False)["relais_commande"])

    def test_marker_in_random_bytes_or_wrong_section_is_not_a_contract(self):
        for data in (synthetic() + contract.CLIENT_ACTIVE,
                     synthetic(contract=contract.CLIENT_ACTIVE, contract_section=".rodata")):
            self.path.write_bytes(data)
            with self.assertRaises(AssistantError):
                contract.check(self.path)

    def test_preflight_capability_required_before_candidate_execution(self):
        for value in (None, contract.PREFLIGHT[:-1], contract.PREFLIGHT + b"x", b"unknown\0"):
            self.path.write_bytes(synthetic(preflight=value))
            with self.assertRaises(AssistantError):
                contract.check_preflight(self.path)
        self.path.write_bytes(synthetic() + contract.PREFLIGHT)
        with self.assertRaises(AssistantError):
            contract.check_preflight(self.path)
        self.path.write_bytes(synthetic(preflight=contract.PREFLIGHT))
        self.assertEqual(len(contract.check_preflight(self.path)["sha256"]), 64)
        data = synthetic(preflight=contract.PREFLIGHT)
        section = struct.unpack_from("<I", data, 32)[0] + 120
        for field, value in ((4, 8), (8, 3), (8, 0x802), (16, len(data)), (20, 1024)):
            broken = bytearray(data)
            struct.pack_into("<I", broken, section + field, value)
            self.path.write_bytes(broken)
            with self.assertRaises(AssistantError):
                contract.check_preflight(self.path)

    def test_mutable_compressed_truncated_or_duplicate_section_refused(self):
        data = synthetic(contract=contract.CLIENT_ACTIVE)
        offset = struct.unpack_from("<I", data, 32)[0] + 120
        cases = []
        for field, value in ((4, 8), (8, 3), (8, 0x802), (16, len(data)), (20, 129)):
            broken = bytearray(data)
            struct.pack_into("<I", broken, offset + field, value)
            cases.append(broken)
        duplicate = data + data[offset:offset + 40]
        struct.pack_into("<H", duplicate, 48, 5)
        cases.append(duplicate)
        for broken in cases:
            self.path.write_bytes(broken)
            with self.assertRaises(AssistantError):
                contract.check(self.path)


@unittest.skipUnless(shutil.which("g++"), "native compiler required")
class NativeContractTests(unittest.TestCase):
    def test_target_reader_refuses_partial_direct_and_malformed_clients_without_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "check.cpp"
            binary = root / "check"
            source.write_text('#include "client_contract.h"\nint main(int n,char **v){return n==2 && '
                              'tpp06_service::check_client_contract(v[1]) ? 0 : 1;}\n')
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined",
                            "-I" + str(ROOT / "device/relay-service"), str(source), "-o", str(binary)], check=True, capture_output=True)
            path = root / "synthetic-arm"
            for value in (contract.CLIENT_ACTIVE, contract.CLIENT_OBSERVER, None, b"direct\0", contract.CLIENT_ACTIVE[:-1]):
                path.write_bytes(synthetic(contract=value))
                result = subprocess.run([str(binary), str(path)], capture_output=True)
                self.assertEqual(result.returncode, 0 if value in (contract.CLIENT_ACTIVE, contract.CLIENT_OBSERVER) else 1, result.stderr)
            data = synthetic(contract=contract.CLIENT_ACTIVE)
            for offset, fmt, value in ((4, "B", 2), (5, "B", 2), (18, "H", 3), (32, "I", 0xffffffff),
                                       (44, "H", 129), (48, "H", 513), (50, "H", 5), (36, "I", 0x05000400)):
                bad = bytearray(data)
                struct.pack_into("<" + fmt, bad, offset, value)
                path.write_bytes(bad)
                result = subprocess.run([str(binary), str(path)], capture_output=True)
                self.assertEqual(result.returncode, 1, result.stderr)
            for length in (0, 51, len(data) - 1):
                path.write_bytes(data[:length])
                self.assertEqual(subprocess.run([str(binary), str(path)], capture_output=True).returncode, 1)
            path.write_bytes(data)
            link = root / "link"
            link.symlink_to(path)
            self.assertEqual(subprocess.run([str(binary), str(link)], capture_output=True).returncode, 1)


if __name__ == "__main__":
    unittest.main()
