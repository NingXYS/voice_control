import os
import sys
import unittest
from unittest import mock


ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from voice_intent_router import (
    ROUTE_AMBIENT,
    ROUTE_CHAT,
    ROUTE_DIFY_ACTION,
    ROUTE_LOCAL_ACTION,
    ROUTE_LOCAL_REPLY,
    route_intent,
)
import voice_text_pipeline


class IntentRouterTests(unittest.TestCase):
    def test_fixed_knowledge_is_local_reply(self):
        self.assertEqual(route_intent("你有几个关节"), ROUTE_LOCAL_REPLY)
        self.assertEqual(route_intent("能不能联网"), ROUTE_LOCAL_REPLY)

    def test_explicit_arm_command_is_local_action(self):
        self.assertEqual(route_intent("左臂向上10厘米"), ROUTE_LOCAL_ACTION)
        self.assertEqual(route_intent("右臂向前五厘米"), ROUTE_LOCAL_ACTION)
        self.assertEqual(route_intent("左臂关节1旋转30度"), ROUTE_LOCAL_ACTION)

    def test_underspecified_control_stays_off_chat(self):
        self.assertEqual(route_intent("左臂向上"), ROUTE_LOCAL_REPLY)
        self.assertEqual(route_intent("右臂回零位"), ROUTE_DIFY_ACTION)
        self.assertEqual(route_intent("查询左臂状态"), ROUTE_DIFY_ACTION)

    def test_weather_and_news_go_to_chat(self):
        self.assertEqual(route_intent("今天天气怎么样"), ROUTE_CHAT)
        self.assertEqual(route_intent("英伟达是什么公司"), ROUTE_CHAT)
        self.assertEqual(route_intent("帮我查一下今天有什么新闻"), ROUTE_CHAT)

    def test_ambient_chatter_is_rejected(self):
        self.assertEqual(
            route_intent("你会干什么就只能当个什么三号位家人看看可能还有扭泳的"),
            ROUTE_AMBIENT,
        )

    def test_verbal_fillers_do_not_hit_dify(self):
        for text in ("嗯", "啊", "哦", "那个"):
            with self.subTest(text=text):
                self.assertEqual(route_intent(text), ROUTE_AMBIENT)

    def test_process_text_chat_never_calls_dify_or_executor(self):
        speaker = mock.Mock()
        executor = mock.Mock()

        class DialogueMustNotRun:
            def run(self, _text):
                raise AssertionError("chat path must bypass Dify")

        class Chat:
            def run(self, text, speaker=None):
                self.text = text
                if speaker:
                    speaker("北京今天晴。")
                return [{"reply": "北京今天晴。"}]

        chat = Chat()
        result = voice_text_pipeline.process_text(
            "今天天气怎么样",
            executor=executor,
            speaker=speaker,
            dialogue=DialogueMustNotRun(),
            chat=chat,
        )
        self.assertEqual(result, [{"reply": "北京今天晴。"}])
        self.assertEqual(chat.text, "今天天气怎么样")
        executor.assert_not_called()
        speaker.assert_called_once_with("北京今天晴。")

    def test_process_text_drops_action_payloads_from_chat(self):
        class Chat:
            def run(self, _text, speaker=None):
                return [{
                    "action": "move_cartesian",
                    "arm": "left",
                    "x": 0,
                    "y": 0,
                    "z": 0.1,
                    "relative": True,
                }]

        executor = mock.Mock()
        result = voice_text_pipeline.process_text(
            "今天天气怎么样",
            executor=executor,
            chat=Chat(),
            dialogue=lambda _text: [{"reply": "不该走到这里"}],
        )
        self.assertIsNone(result)
        executor.assert_not_called()

    def test_local_action_still_acknowledges_without_dify(self):
        spoken = []
        result = voice_text_pipeline.process_text(
            "左臂向下10厘米",
            executor=None,
            speaker=spoken.append,
            dialogue=lambda _text: (_ for _ in ()).throw(
                AssertionError("local action must skip Dify")
            ),
        )
        self.assertEqual(result[0]["action"], "move_cartesian")
        self.assertEqual(result[0]["arm"], "left")
        self.assertEqual(result[0]["z"], -0.1)
        self.assertEqual(spoken, [voice_text_pipeline.ACTION_EXECUTION_REPLY])

    def test_chat_exception_speaks_error_and_skips_dify(self):
        speaker = mock.Mock()

        class Boom:
            def run(self, _text, speaker=None):
                raise RuntimeError("network down")

        result = voice_text_pipeline.process_text(
            "今天天气怎么样",
            speaker=speaker,
            chat=Boom(),
            dialogue=lambda _text: (_ for _ in ()).throw(AssertionError("chat failure must skip Dify")),
        )
        self.assertEqual(result, [{"reply": "我这边网络有点慢，请再说一次。"}])
        speaker.assert_called_once_with("我这边网络有点慢，请再说一次。")


if __name__ == "__main__":
    unittest.main()
