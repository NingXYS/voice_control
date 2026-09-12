import os
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import voice_text_pipeline


class DifyActionVisibilityTests(unittest.TestCase):
    def test_valid_dify_action_is_returned_when_robot_execution_is_disabled(self):
        command = {
            "action": "get_status",
            "arm": "right",
        }

        class Dialogue:
            def run(self, text):
                self.last_text = text
                return [command]

        dialogue = Dialogue()
        result = voice_text_pipeline.process_text(
            "查询右臂状态",
            executor=None,
            dialogue=dialogue,
        )

        self.assertEqual(result, [command])
        self.assertEqual(dialogue.last_text, "查询右臂状态")


if __name__ == "__main__":
    unittest.main()
