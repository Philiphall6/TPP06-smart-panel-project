#!/usr/bin/env python3
"""Run NetSurf's RAM backend against a loopback-only capability fixture.

No HA credentials, panel connection, native framebuffer, or input device.
Missing browser APIs are reported rather than replaced with pretend stubs.
"""
import argparse
import http.server
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("resources", type=Path)
    parser.add_argument("--library-path", type=Path)
    args = parser.parse_args()
    payload = Path(__file__).with_name("capabilities.js").read_text()
    done = threading.Event()
    result = {}
    module_loaded = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            path = urlsplit(self.path)
            if path.path == "/report":
                try:
                    result.update(json.loads(parse_qs(path.query)["data"][0]))
                    done.set()
                except (ValueError, KeyError, IndexError):
                    self.send_error(400)
                    return
                content = b"<!doctype html><title>Probe complete</title>Probe complete"
            elif path.path == "/module.js":
                module_loaded.set()
                content = b"window.tpp06ModuleRan = true; export const probe = 42;"
            elif path.path == "/":
                content = ("<!doctype html><html><head><meta charset='utf-8'>"
                           "<title>TPP06 native HA capability probe</title></head><body>"
                           "<h1>TPP06 native HA</h1><p>Local capability test</p>"
                           "<script type='module' src='/module.js'></script><script>" + payload +
                           ";setTimeout(function(){ tpp06NativeProbe.results.push({"
                           "name:'es_modules_executed',group:'browser',ok:window.tpp06ModuleRan===true});"
                           "window.location.href='/report?data='+encodeURIComponent(JSON.stringify(tpp06NativeProbe));"
                           "},500);</script></body></html>").encode()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript" if path.path == "/module.js" else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    env = os.environ.copy()
    env["NETSURFRES"] = str(args.resources.resolve())
    if args.library_path:
        env["LD_LIBRARY_PATH"] = str(args.library_path.resolve())
    try:
        with tempfile.TemporaryDirectory(prefix="tpp06-netsurf-probe-") as work:
            # HOME is never changed. Cookie and URL storage are redirected to
            # this temporary directory, not the user's profile. NetSurf's core
            # options must precede the framebuffer frontend's short options.
            command = [str(args.binary.resolve()),
                       "--enable_javascript=1", "--fb_toolbar_layout=q",
                       "--cookie_file=" + work + "/cookies", "--cookie_jar=" + work + "/cookies",
                       "--url_file=" + work + "/urls", "--disc_cache_size=0",
                       "-f", "ram", "-w", "320", "-h", "424", "-b", "16",
                       "http://127.0.0.1:" + str(server.server_port) + "/"]
            with tempfile.TemporaryFile() as log:
                proc = subprocess.Popen(command, cwd=work, env=env, stdout=log, stderr=log)
                try:
                    if not done.wait(15):
                        log.seek(0)
                        raise RuntimeError("NetSurf returned no report: " + log.read().decode(errors="replace")[-4000:])
                    result["module_requested"] = module_loaded.is_set()
                    result["ha_dashboard_rendered"] = False
                    print(json.dumps(result, indent=2))
                finally:
                    if proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == "__main__":
    main()
