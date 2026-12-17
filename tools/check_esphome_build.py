#!/usr/bin/env python3
"""Compile an all-features synthetic fixture. NEVER upload or run the result.

Run inside the ESPHome version being qualified. Uses the repository's local
drivers/pages, a public test key and a documentation-only VNC address. The
result is for compatibility checks, not for installation on any real panel.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile


def prepare(folder, backend):
    from esphome import yaml_util
    from esphome.core import CORE
    repo = Path(__file__).resolve().parents[1]
    path = folder / 'compat.yaml'
    CORE.reset()
    CORE.config_path = path
    text = (repo / 'esphome/tpp06-lvgl-modern.yaml').read_text()
    text = text.replace('!secret tpp06_api_encryption_key',
                        'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=')
    path.write_text(text)
    config = yaml_util.load_yaml(path)
    source = config['external_components'][0]
    source['source'] = {'type': 'local', 'path': str(repo / 'esphome-components')}
    source['components'].extend(['tpp06_health', 'tpp06_local_relays', 'bluetooth_proxy',
                                 'tpp06_top_button', 'tpp06_vnc_view'])
    config['esphome']['build_path'] = str(folder / 'build')
    config['esphome']['project']['version'] = '0.2.0-test-only'
    config['esphome']['compile_process_limit'] = 4
    config['esphome']['build_flags'] += ['-Os', '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections']
    names = ['local-relays-experimental', 'runtime-health', 'mute-input-observation',
             'local-controls-ui', 'driver-diagnostics', 'relay-diagnostics', 'screen-controls', 'linux-ble',
             'top-button-settings', 'web-browser']
    (folder / 'secrets.yaml').write_text('tpp06_vnc_password: testonly\n')
    config['packages'] = {name: yaml_util.load_yaml(repo / f'esphome/packages/{name}.yaml') for name in names}
    config['tpp06_local_relays'] = {'backend': backend, 'control_enabled': False}
    config['substitutions'].update({'top_button_vnc_active': 'id(tpp06_web_view).is_open()',
                                   'top_button_close_overlay': 'id(tpp06_web_view).close();'})
    path.write_text(yaml_util.dump(config))
    CORE.reset()
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend', choices=('direct', 'linux_service'), default='linux_service')
    parser.add_argument('--parent', type=Path, help='Existing directory for the new temporary build folder')
    parser.add_argument('--relay-output-dir', type=Path, help='Also build the separate daemon into an existing empty directory')
    args = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix='tpp06-compat-', dir=args.parent))
    path = prepare(folder, args.backend)
    print('Synthetic test build only, NEVER install:', path, flush=True)
    result = subprocess.run([sys.executable, '-m', 'esphome', 'compile', str(path)], check=False).returncode
    if result == 0 and args.relay_output_dir is not None:
        from build_relay_service import build
        build(folder / '.esphome/tpp06-armv5-zig/zig-cxx', args.relay_output_dir)
    return result


if __name__ == '__main__':
    raise SystemExit(main())
