#!/usr/bin/env python3
"""Offline OTA image/capacity plan. No connection, upload, deletion or reboot."""
import argparse
import importlib.util
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--available-bytes", required=True, type=int,
                        help="Fresh measurement on the PANEL staging filesystem, not PC free space")
    parser.add_argument("--previous-copy-bytes", type=int, default=0,
                        help="Extra space for a previous ESPHome COPY, if planned; no rollback is installed")
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / "esphome-components/host/binary_check.py"
    spec = importlib.util.spec_from_file_location("tpp06_binary_check", path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        report = module.plan_panel_ota(args.image, args.available_bytes, args.previous_copy_bytes)
    except ImportError:
        parser.error("Run in the ESPHome Python environment; no panel operation was performed")
    except Exception as error:
        # No paths, auth material or arbitrary exception text in the report.
        print(json.dumps({"preflight": "rejected", "error_type": type(error).__name__}))
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["space_sufficient"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
