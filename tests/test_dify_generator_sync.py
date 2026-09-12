import copy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml


ROOT = os.path.dirname(os.path.dirname(__file__))
GENERATOR = os.path.join(ROOT, "scripts", "generate_dify_dsl_v06.py")
WORKFLOW = os.path.join(ROOT, "scripts", "voice_ros2_dify_v06.yml")


class DifyGeneratorSyncTests(unittest.TestCase):
    def test_checked_in_workflow_matches_generator_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            generator = os.path.join(temp_dir, "generate_dify_dsl_v06.py")
            shutil.copy2(GENERATOR, generator)
            subprocess.run(
                [sys.executable, generator],
                check=True,
                cwd=temp_dir,
                capture_output=True,
                text=True,
            )
            generated_path = os.path.join(
                temp_dir,
                "voice_ros2_dify_v06.yml",
            )
            with open(generated_path, encoding="utf-8") as stream:
                generated = yaml.safe_load(stream)

        with open(WORKFLOW, encoding="utf-8") as stream:
            checked_in = yaml.safe_load(stream)

        generated = copy.deepcopy(generated)
        checked_in = copy.deepcopy(checked_in)
        generated["workflow"]["id"] = "<generated>"
        checked_in["workflow"]["id"] = "<generated>"
        self.assertEqual(checked_in, generated)


if __name__ == "__main__":
    unittest.main()
