import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import config

class PortabilityTests(unittest.TestCase):
    def test_relative_manifest_paths_resolve_inside_data_directory(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(config, 'P', Path(folder)):
            (Path(folder)/'manifest.json').write_text(json.dumps([{'file':'originals/test.wav','playback_file':'playback/test.m4a'}]))
            row = config.load_manifest()[0]
            self.assertEqual(row['file'], str(Path(folder)/'originals/test.wav'))
            self.assertEqual(row['playback_file'], str(Path(folder)/'playback/test.m4a'))

    def test_selection_works_from_another_working_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)/'data'
            env = dict(os.environ, RADIO_DATA_DIR=str(data))
            subprocess.run([sys.executable, str(config.PROJECT/'select_recordings.py')], cwd=folder, env=env, check=True, capture_output=True)
            rows = json.loads((data/'selected.json').read_text())
            self.assertEqual(len(rows), 15)
            self.assertEqual(sum(r['station']=='Namdu1Radio' for r in rows), 1)
            self.assertFalse((data/'originals').exists())

if __name__ == '__main__':
    unittest.main()
