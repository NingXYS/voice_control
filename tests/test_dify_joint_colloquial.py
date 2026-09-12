import json
import os
import unittest

import yaml


ROOT = os.path.dirname(os.path.dirname(__file__))
CLARIFICATION = {
    "reply": "请说明左臂还是右臂，以及具体动作、方向、距离或关节角度。",
}


class DifyJointColloquialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(
            os.path.join(ROOT, "scripts", "voice_ros2_dify_v06.yml"),
            encoding="utf-8",
        ) as stream:
            workflow = yaml.safe_load(stream)
        cls.nodes = {
            node["id"]: node
            for node in workflow["workflow"]["graph"]["nodes"]
        }

    def _exec_node(self, node_id):
        scope = {}
        exec(self.nodes[node_id]["data"]["code"], scope)
        return scope["main"]

    def test_spoken_joint_orders_route_to_deterministic_action(self):
        classify = self._exec_node("intent_classify")
        parse = self._exec_node("local_action_parse")
        cases = {
            "拿你的左臂第一关节旋转二十度": ("left", 1, 0.349),
            "旋转左臂第一关节三十度": ("left", 1, 0.524),
            "旋旋转左臂第一关节三十度": ("left", 1, 0.524),
            "左臂第一关节旋转三十度": ("left", 1, 0.524),
            "把你的右臂第二个关节转动二十度": ("right", 2, 0.349),
            "请转右臂第3号关节十五度": ("right", 3, 0.262),
            "左臂的第一个关节转三十度": ("left", 1, 0.524),
        }

        for user_text, (arm, joint, value) in cases.items():
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    classify(user_text),
                    {"intent": "local_action"},
                )
                self.assertEqual(
                    json.loads(parse(user_text)["result"]),
                    {
                        "action": "move_joint",
                        "arm": arm,
                        "joint": joint,
                        "value": value,
                        "type": "delta",
                    },
                )

    def test_incomplete_or_interrogative_joint_phrases_do_not_execute(self):
        classify = self._exec_node("intent_classify")
        parse = self._exec_node("local_action_parse")
        for user_text in (
            "左臂旋转三十度",
            "左臂第一关节旋转",
            "能不能旋转左臂第一关节三十度",
            "旋转左臂第一关节三十度改成第二关节二十度",
        ):
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    classify(user_text),
                    {"intent": "ambiguous_control"},
                )
                self.assertEqual(
                    json.loads(parse(user_text)["result"]),
                    CLARIFICATION,
                )


if __name__ == "__main__":
    unittest.main()
