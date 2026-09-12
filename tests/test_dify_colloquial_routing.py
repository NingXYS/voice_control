import json
import os
import unittest

import yaml


ROOT = os.path.dirname(os.path.dirname(__file__))
CLARIFICATION = {
    "reply": "请说明左臂还是右臂，以及具体动作、方向、距离或关节角度。",
}


class DifyColloquialRoutingTests(unittest.TestCase):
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

    def test_colloquial_single_actions_route_to_deterministic_parser(self):
        scope = {}
        exec(self.nodes["intent_classify"]["data"]["code"], scope)

        for user_text in (
            "右臂往后三十厘米",
            "哇你的右臂往后三十厘米",
            "右臂往后三十厘米啊",
            "麻烦把你的右臂往后挪三十厘米",
            "请帮我把左手朝前移动五公分吧",
            "劳驾将您右边的机械臂往后挪个三十公分",
            "把右胳膊向后退个十厘米呗",
            "你把右臂往后三十厘米",
            "把左臂向上十厘米",
            "把左臂抬高十厘米",
            "让右臂往下放二十厘米",
            "右臂右臂往后三十厘米",
            "哇你的右臂右臂往后三十厘米",
            "把把你的左臂向后三十厘",
            "右臂后退十厘米",
            "左臂往前伸五厘米",
            "麻烦把左臂一号关节转三十度",
            "让右臂回到初始位置",
            "帮我看看左臂现在的位置",
        ):
            with self.subTest(user_text=user_text):
                self.assertEqual(scope["main"](user_text), {"intent": "local_action"})

    def test_uncertain_or_contaminated_actions_never_route_to_execution(self):
        scope = {}
        exec(self.nodes["intent_classify"]["data"]["code"], scope)

        for user_text in (
            "臂往后三十厘米",
            "右臂往后三十",
            "右臂往后三十厘米可以吗",
            "右臂往后三十厘米好吗",
            "右臂往后三十厘米好不好",
            "右臂向后-10厘米",
            "右臂往后三十厘米不对左臂往后三十厘米",
            "右臂往后三十厘米还是往前二十厘米",
            "左臂向后二十厘米让你回家让你回来咱再调",
        ):
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    scope["main"](user_text),
                    {"intent": "ambiguous_control"},
                )

    def test_colloquial_fixed_replies_are_deterministic(self):
        intent_scope = {}
        fixed_scope = {}
        exec(self.nodes["intent_classify"]["data"]["code"], intent_scope)
        exec(self.nodes["fixed_reply_local"]["data"]["code"], fixed_scope)
        expected_replies = {
            "介绍一下好": "我是施耐力双臂六关节机械臂，拥有左右两条手臂，各六个关节。",
            "你是干嘛的": "我可以控制左右两条机械臂，支持关节旋转和空间移动。",
            "你都会些啥": "我可以控制左右两条机械臂，支持关节旋转和空间移动。",
            "谢啦": "不客气，很高兴能帮到你。",
            "早啊": "你好！我是机械臂控制助手，请问有什么可以帮您？",
        }

        for user_text, expected_reply in expected_replies.items():
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    intent_scope["main"](user_text),
                    {"intent": "fixed_reply"},
                )
                self.assertEqual(
                    json.loads(fixed_scope["main"](user_text)["result"]),
                    {"reply": expected_reply},
                )

    def test_colloquial_control_actions_are_canonicalized_before_parsing(self):
        scope = {}
        exec(self.nodes["local_action_parse"]["data"]["code"], scope)
        cases = {
            "右臂往后三十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.3,
                "z": 0.0,
                "relative": True,
            },
            "哇你的右臂往后三十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.3,
                "z": 0.0,
                "relative": True,
            },
            "哇你的右臂右臂往后三十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.3,
                "z": 0.0,
                "relative": True,
            },
            "把左臂向上十厘米": {
                "action": "move_cartesian",
                "arm": "left",
                "x": 0.0,
                "y": 0.0,
                "z": 0.1,
                "relative": True,
            },
            "麻烦把你的右臂往后挪三十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.3,
                "z": 0.0,
                "relative": True,
            },
            "请帮我把左手朝前移动五公分吧": {
                "action": "move_cartesian",
                "arm": "left",
                "x": 0.0,
                "y": 0.05,
                "z": 0.0,
                "relative": True,
            },
            "劳驾将您右边的机械臂往后挪个三十公分": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.3,
                "z": 0.0,
                "relative": True,
            },
            "把右胳膊向后退个十厘米呗": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.1,
                "z": 0.0,
                "relative": True,
            },
            "你把右臂往后三十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.3,
                "z": 0.0,
                "relative": True,
            },
            "把左臂抬高十厘米": {
                "action": "move_cartesian",
                "arm": "left",
                "x": 0.0,
                "y": 0.0,
                "z": 0.1,
                "relative": True,
            },
            "让右臂往下放二十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": 0.0,
                "z": -0.2,
                "relative": True,
            },
            "右臂后退十厘米": {
                "action": "move_cartesian",
                "arm": "right",
                "x": 0.0,
                "y": -0.1,
                "z": 0.0,
                "relative": True,
            },
            "左臂往前伸五厘米": {
                "action": "move_cartesian",
                "arm": "left",
                "x": 0.0,
                "y": 0.05,
                "z": 0.0,
                "relative": True,
            },
            "麻烦把左臂一号关节转三十度": {
                "action": "move_joint",
                "arm": "left",
                "joint": 1,
                "value": 0.524,
                "type": "delta",
            },
            "让右臂回到初始位置": {"action": "home", "arm": "right"},
            "帮我看看左臂现在的位置": {
                "action": "get_status",
                "arm": "left",
            },
        }

        for user_text, expected in cases.items():
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    json.loads(scope["main"](user_text)["result"]),
                    expected,
                )

    def test_local_action_parser_rejects_uncertain_colloquial_text(self):
        scope = {}
        exec(self.nodes["local_action_parse"]["data"]["code"], scope)

        for user_text in (
            "右臂往后三十厘米可以吗",
            "右臂往后三十厘米好吗",
            "右臂往后三十厘米好不好",
            "右臂向后-10厘米",
            "右臂往后三十厘米不对左臂往后三十厘米",
            "右臂往后三十厘米还是往前二十厘米",
            "左臂向后二十厘米让你回家让你回来咱再调",
        ):
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    json.loads(scope["main"](user_text)["result"]),
                    CLARIFICATION,
                )


if __name__ == "__main__":
    unittest.main()
