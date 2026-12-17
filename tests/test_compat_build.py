"""The CI fixture validates without contacting or installing on a panel."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from check_esphome_build import prepare


@unittest.skipUnless(importlib.util.find_spec('esphome'), 'ESPHome environment required')
class CompatibilityFixtureTests(unittest.TestCase):
    def test_both_backends_with_all_optional_features(self):
        from esphome import yaml_util
        from esphome.config import validate_config
        from esphome.core import CORE
        self.addCleanup(CORE.reset)
        for backend in ('direct', 'linux_service'):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as directory:
                path = prepare(Path(directory), backend)
                CORE.config_path = path
                with patch('socket.create_connection', side_effect=AssertionError('No network')):
                    config = validate_config(yaml_util.load_yaml(path), {})
                self.assertFalse(config.errors, str(config.errors))
                self.assertEqual(config['tpp06_local_relays']['backend'], backend)
                self.assertFalse(config['tpp06_local_relays']['control_enabled'])
                self.assertIn('tpp06_top_button', config)
                self.assertIn('tpp06_vnc_view', [display['platform'] for display in config['display']])
                self.assertIn('local_relay_diagnostic', str(config['text_sensor']))
                self.assertEqual(config['esphome']['project']['version'], '0.2.0-test-only')
                CORE.reset()


if __name__ == '__main__':
    unittest.main()
