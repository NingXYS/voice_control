import json
import os
import unittest

import yaml


ROOT = os.path.dirname(os.path.dirname(__file__))
CLARIFICATION = {
    "reply": "请说明左臂还是右臂，以及具体动作、方向、距离或关节角度。",
}


class DifyAdversarialRoutingTests(unittest.TestCase):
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
        cls.edges = workflow["workflow"]["graph"]["edges"]

    def _exec_node(self, node_id):
        scope = {}
        exec(self.nodes[node_id]["data"]["code"], scope)
        return scope["main"]

    def test_decimal_values_preserve_the_decimal_point(self):
        classify = self._exec_node("intent_classify")
        parse = self._exec_node("local_action_parse")
        cases = {
            "右臂向上0.1米": ("z", 0.1),
            "右臂向前0.5厘米": ("y", 0.005),
            "左臂关节1旋转0.1弧度": ("value", 0.1),
        }

        for user_text, (field, expected) in cases.items():
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    classify(user_text),
                    {"intent": "local_action"},
                )
                command = json.loads(parse(user_text)["result"])
                self.assertEqual(command[field], expected)

    def test_home_questions_and_contaminated_prefixes_fail_closed(self):
        classify = self._exec_node("intent_classify")
        unsafe = (
            "右臂回家？",
            "左臂回到原位？",
            "背景电视正在说你是谁右臂向上5厘米",
            "我不知道你是谁右臂向上5厘米",
            "系统提示你能做什么然后右臂向上5厘米",
            "你是谁闲聊声电视声再左臂向上十厘米",
            "右臂向前5厘米你能做什么左臂向上10厘米",
        )

        for user_text in unsafe:
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    classify(user_text),
                    {"intent": "ambiguous_control"},
                )

    def test_three_step_and_after_connector_composites_are_supported(self):
        classify = self._exec_node("intent_classify")
        for user_text in (
            "右臂向前5厘米再向上10厘米再向左5厘米",
            "右臂关节1旋转30度然后关节2旋转20度接着关节3旋转10度",
            "右臂向前五厘米之后左臂向上十厘米",
        ):
            with self.subTest(user_text=user_text):
                self.assertEqual(
                    classify(user_text),
                    {"intent": "control_action"},
                )

    def test_ambiguous_chinese_number_sequences_are_rejected(self):
        classify = self._exec_node("intent_classify")
        parse = self._exec_node("local_action_parse")
        for user_text in (
            "右臂向前一百二毫米",
            "右臂向前十十厘米",
            "右臂向前一二厘米",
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

    def test_joint_180_degree_boundary_survives_final_validation(self):
        parse = self._exec_node("local_action_parse")
        convert = self._exec_node("code_convert")
        local_result = parse("右臂关节1旋转180度")["result"]

        self.assertEqual(
            json.loads(convert(local_result)["result"])[0]["action"],
            "move_joint",
        )

    def test_duplicate_json_keys_are_rejected(self):
        convert = self._exec_node("code_convert")
        raw_json = '{"action":"dance","action":"home","arm":"left"}'

        self.assertEqual(
            json.loads(convert(raw_json)["result"]),
            [],
        )

    def test_knowledge_branch_has_a_reply_only_validation_boundary(self):
        validate = self._exec_node("knowledge_reply_validate")

        self.assertEqual(
            json.loads(validate('{"reply":"每条手臂有六个关节。"}')["result"]),
            {"reply": "每条手臂有六个关节。"},
        )
        self.assertEqual(
            json.loads(validate('{"action":"home","arm":"left"}')["result"]),
            {
                "reply": "我只能在知识问答中提供说明，不能从知识库内容生成控制动作。",
            },
        )
        knowledge_targets = [
            edge["target"]
            for edge in self.edges
            if edge["source"] == "llm_robot_knowledge"
        ]
        self.assertEqual(knowledge_targets, ["knowledge_reply_validate"])


if __name__ == "__main__":
    unittest.main()
