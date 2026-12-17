"""Cross-build the isolated LVGL benchmark, never install or contact the panel.

Requires trusted local ESPHome compile_commands.json and matching lv_conf.h.
Uses only its LVGL C source list, not commands from the compilation database.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("commands", "lvgl", "config", "baseline", "toolchain", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    lvgl = args.lvgl.resolve()
    cc = args.toolchain / "bin/arm-linux-gcc"
    cxx = args.toolchain / "bin/arm-linux-g++"
    ar = args.toolchain / "bin/arm-linux-ar"
    sources = []
    for command in json.loads(args.commands.read_text()):
        source = Path(command["file"]).resolve()
        if source.is_relative_to(lvgl) and source.suffix == ".c":
            sources.append(source)
    if not sources:
        raise RuntimeError("No LVGL C sources in build database")
    flags = ["-Os", "-ffunction-sections", "-fdata-sections", "-I"+str(lvgl),
             "-DLV_CONF_H=1", '-DLV_CONF_PATH="'+str(args.config.resolve())+'"', "-DLV_KCONFIG_IGNORE"]

    def compile_source(source):
        obj = output / "obj" / source.relative_to(lvgl).with_suffix(".o")
        obj.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(cc), "-std=gnu11", *flags, "-c", str(source), "-o", str(obj)], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return obj

    with ThreadPoolExecutor(max_workers=4) as pool:
        objects = list(pool.map(compile_source, sources))
    library = output / "lvgl.a"
    subprocess.run([str(ar), "rcs", str(library), *map(str, objects)], check=True)
    root = Path(__file__).resolve().parents[1]
    binary = output / "render-benchmark-armv5"
    subprocess.run([str(cxx), "-std=c++11", *flags, "-static", "-s", "-Wl,--gc-sections",
                    '-DBASELINE_SURFACE_HEADER="'+str(args.baseline.resolve())+'"',
                    "-I"+str(root/"esphome-components/tpp06_vnc_view"),
                    str(root/"tests/web_view_render_benchmark.cpp"), str(library),
                    "-lm", "-lpthread", "-latomic", "-o", str(binary)], check=True)
    print(json.dumps({"binary":str(binary), "lvgl_sources":len(sources)}))


if __name__ == "__main__":
    main()
