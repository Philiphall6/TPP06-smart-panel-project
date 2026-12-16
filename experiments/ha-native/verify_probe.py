#!/usr/bin/env python3
"""Bounded PC tests for the probe; never connects to the panel or HA."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    binary = args.binary.resolve()

    def run(script):
        return subprocess.run([str(binary), str(script)], capture_output=True,
                              text=True, timeout=10, check=False)

    passed = []
    result = run(Path(__file__).with_name("capabilities.js"))
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    capabilities, metrics = map(json.loads, result.stdout.splitlines())
    js_results = [r for r in capabilities["results"] if r["group"] == "javascript"]
    assert len(js_results) == 11 and all(r["ok"] for r in js_results), capabilities
    assert metrics["module_with_top_level_await"] is True, metrics
    assert metrics["ha_dashboard_rendered"] is False, metrics
    assert 0 < metrics["engine_allocated_bytes"] <= 12 * 1024 * 1024, metrics
    assert not any(r["ok"] for r in capabilities["results"] if r["group"].startswith("browser"))
    passed.append("modern_javascript_without_browser_bindings")

    with tempfile.TemporaryDirectory(prefix="tpp06-js-check-") as work:
        for name, source, expected in [
            ("syntax_error", "var = ;", "SyntaxError"),
            ("cpu_limit", "while (true) {}", "interrupted"),
            ("heap_limit", "var a = []; while (true) a.push(new ArrayBuffer(1024*1024));", "out of memory"),
        ]:
            fixture = Path(work) / (name + ".js")
            fixture.write_text(source)
            result = run(fixture)
            # A caught engine error, not a crash or the OS hard CPU limit.
            assert result.returncode == 1, (name, result.returncode, result.stderr)
            assert expected.lower() in result.stderr.lower(), (name, result.stderr)
            passed.append(name)
        oversized = Path(work) / "oversized.js"
        oversized.write_bytes(b" " * (1024 * 1024 + 1))
        assert run(oversized).returncode == 2
        passed.append("input_size_limit")
    print(json.dumps({"passed": passed, "metrics": metrics}, indent=2))


if __name__ == "__main__":
    main()
