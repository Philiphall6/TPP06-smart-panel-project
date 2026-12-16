"""Build/run a real-LVGL A/B render benchmark using a preserved old surface.h.

Arguments: old surface.h, LVGL directory, lv_conf.h, matching static LVGL library.
All inputs must be trusted local build artifacts; nothing is installed or uploaded.
"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "lvgl", "config", "library"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="tpp06-render-bench-") as work:
        binary = Path(work) / "render-benchmark"
        subprocess.run([
            "g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
            "-DLV_CONF_H=1", '-DLV_CONF_PATH="' + str(args.config.resolve()) + '"',
            "-DLV_KCONFIG_IGNORE", '-DBASELINE_SURFACE_HEADER="' + str(args.baseline.resolve()) + '"',
            "-I" + str(args.lvgl.resolve()), "-I" + str(root / "esphome-components/tpp06_vnc_view"),
            str(root / "tests/web_view_render_benchmark.cpp"), str(args.library.resolve()),
            "-lpthread", "-lm", "-o", str(binary)
        ], check=True)
        result = subprocess.run([str(binary)], text=True, capture_output=True, timeout=30, check=True)
        reports = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
        assert len(reports) == 8, result.stdout
        for before, after in zip(reports[::2], reports[1::2]):
            assert before["scenario"] == after["scenario"]
            if before["scenario"] == "full_change":
                assert before["flushed_pixels"] == after["flushed_pixels"]
            else:
                assert after["flushed_pixels"] < before["flushed_pixels"] / 100
        print(json.dumps({"scope": "PC LVGL software rendering, not end-to-end panel latency", "results": reports}, indent=2))


if __name__ == "__main__":
    main()
