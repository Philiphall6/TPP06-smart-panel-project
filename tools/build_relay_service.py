#!/usr/bin/env python3
"""Build the standalone ARMv5 daemon, never the personal UI; no device access.

Use the zig-cxx wrapper prepared by this repository's ESPHome host component.
The output directory must exist and all output files must be absent.
"""
import argparse
import json
from pathlib import Path
import subprocess

from tpp06_relay_contract import check, check_preflight

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ["device/relay-service/main.cpp", "esphome-components/tpp06_local_relays/relay_engine.cpp",
           "esphome-components/tpp06_local_relays/service_client.cpp", "esphome-components/tpp06_compat/armv5_atomics.cpp"]


def build(cxx, directory):
    cxx, directory = Path(cxx).resolve(strict=True), Path(directory).resolve(strict=True)
    if not cxx.is_file() or not directory.is_dir():
        raise ValueError("Compiler file and existing output directory required")
    binary = directory / "tpp06-relay-service"
    checksum, metadata = directory / "SHA256SUMS.txt", directory / "build.json"
    if any(p.exists() or p.is_symlink() for p in (binary, checksum, metadata)):
        raise ValueError("Output exists; choose an empty directory")
    # Record source state BEFORE producing untracked build artifacts.
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, check=True).stdout)
    subprocess.run([str(cxx), "-std=c++17", "-DUSE_HOST", "-DTPP06_ZIG_TOOLCHAIN", "-Os",
                    "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections", "-Wl,--strip-all",
                    "-static", "-pthread", "-I" + str(ROOT / "esphome-components/tpp06_local_relays"),
                    *[str(ROOT / source) for source in SOURCES], "-o", str(binary)], check=True)
    report = check(binary, "service")
    if check_preflight(binary)["sha256"] != report["sha256"]:
        raise ValueError("Runtime preflight contract mismatch")
    with checksum.open("x", encoding="ascii") as stream:
        stream.write(report["sha256"] + "  " + binary.name + "\n")
    with metadata.open("x", encoding="utf-8") as stream:
        json.dump({"source_commit": commit, "worktree_modified": dirty, "artifact": binary.name,
                   "contract": report, "hardware_qualified": False,
                   "notice": "Standalone relay service only. NOT an ESPHome OTA image. No device operation performed."}, stream, indent=2)
        stream.write("\n")
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cxx", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(build(args.cxx, args.output_dir))


if __name__ == "__main__":
    main()
