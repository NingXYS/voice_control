import json
import os
import sys
import unittest
from unittest import mock


ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import voice_chat_backend
import voice_web_search
from voice_chat_backend import SentenceAssembler, StreamingChatBackend, split_spoken_sentences


class SentenceAssemblerTests(unittest.TestCase):
    def test_first_sentence_can_end_on_comma(self):
        assembler = SentenceAssembler()
        first = assembler.push("今天晴，")
        self.assertEqual(first, ["今天晴，"])
        rest = assembler.push("风力不大。")
        rest += assembler.finish()
        self.assertEqual(rest, ["风力不大。"])

    def test_split_spoken_sentences_keeps_clauses(self):
        self.assertEqual(
            split_spoken_sentences("你好。我是机械臂助手。"),
            ["你好。", "我是机械臂助手。"],
        )
        import voice_tts
        self.assertEqual(
            voice_tts.split_spoken_sentences("好的。正在执行。"),
            ["好的。", "正在执行。"],
        )


class StreamingChatBackendTests(unittest.TestCase):
    def test_unconfigured_backend_does_not_call_http(self):
        session = mock.Mock()
        spoken = []
        backend = StreamingChatBackend(api_key="", session=session, enable_search=False)
        result = backend.run("今天天气怎么样", speaker=spoken.append)
        self.assertEqual(result[0]["reply"], voice_chat_backend._UNCONFIGURED_REPLY)
        session.post.assert_not_called()
        self.assertEqual(spoken, [voice_chat_backend._UNCONFIGURED_REPLY])

    def _stream_response(self, chunks):
        response = mock.Mock(status_code=200)
        response.iter_lines.return_value = chunks
        return response

    def test_streaming_tokens_speak_first_sentence_early(self):
        chunks = [
            'data: {"choices":[{"delta":{"content":"今天晴，"}}]}',
            'data: {"choices":[{"delta":{"content":"温度合适。"}}]}',
            "data: [DONE]",
        ]
        response = self._stream_response(chunks)
        session = mock.Mock()
        session.post.return_value = response
        spoken = []
        backend = StreamingChatBackend(
            api_key="key",
            session=session,
            enable_search=False,
            base_url="https://api.x.ai/v1",
        )
        result = backend.run("今天天气怎么样", speaker=spoken.append)
        self.assertEqual(result, [{"reply": "今天晴，温度合适。"}])
        self.assertEqual(spoken, ["今天晴，", "温度合适。"])
        self.assertIsNotNone(backend.last_first_token_ms)
        response.close.assert_called()
        payload = session.post.call_args.kwargs["json"]
        self.assertTrue(payload["stream"])
        self.assertEqual(payload["max_tokens"], 256)
        self.assertEqual(session.post.call_args.kwargs["timeout"], (5.0, backend.timeout))

    def test_search_enabled_content_still_streams_without_waiting_for_tools(self):
        response = self._stream_response([
            'data: {"choices":[{"delta":{"content":"这是个笑话。"}}]}',
            "data: [DONE]",
        ])
        session = mock.Mock()
        session.post.return_value = response
        spoken = []
        backend = StreamingChatBackend(api_key="key", session=session, enable_search=True)
        result = backend.run("讲个笑话", speaker=spoken.append)
        self.assertEqual(result, [{"reply": "这是个笑话。"}])
        self.assertEqual(spoken, ["这是个笑话。"])
        self.assertEqual(session.post.call_count, 1)

    def test_tool_call_runs_search_and_does_not_emit_action(self):
        first = self._stream_response([
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call1","function":{"name":"web_search","arguments":""}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"{\\"query\\":\\"北京天气\\"}"}}]}}]}',
            "data: [DONE]",
        ])
        second = self._stream_response([
            'data: {"choices":[{"delta":{"content":"北京今天晴。"}}]}',
            "data: [DONE]",
        ])
        session = mock.Mock()
        session.post.side_effect = [first, second]
        spoken = []
        backend = StreamingChatBackend(
            api_key="key",
            session=session,
            enable_search=True,
        )
        with mock.patch.object(voice_chat_backend, "web_search", return_value="晴，25度") as search:
            result = backend.run("今天北京天气怎么样", speaker=spoken.append)
        search.assert_called_once()
        self.assertEqual(search.call_args.args[0], "北京天气")
        self.assertEqual(result, [{"reply": "北京今天晴。"}])
        self.assertEqual(spoken[0], voice_chat_backend._SEARCH_ACK)
        self.assertNotIn("action", result[0])
        first.close.assert_called()
        second.close.assert_called()

    def test_action_json_reply_is_replaced_and_not_spoken_raw(self):
        payload = json.dumps({
            "action": "move_cartesian",
            "arm": "left",
            "x": 0,
            "y": 0,
            "z": 0.1,
            "relative": True,
        }, ensure_ascii=False)
        response = self._stream_response([
            f'data: {{"choices":[{{"delta":{{"content":{json.dumps(payload)}}}}}]}}',
            "data: [DONE]",
        ])
        session = mock.Mock()
        session.post.return_value = response
        spoken = []
        backend = StreamingChatBackend(api_key="key", session=session, enable_search=False)
        result = backend.run("今天天气怎么样", speaker=spoken.append)
        self.assertEqual(result, [{"reply": voice_chat_backend._ACTION_LEAK_REPLY}])
        self.assertEqual(spoken, [voice_chat_backend._ACTION_LEAK_REPLY])


class WebSearchTests(unittest.TestCase):
    def test_tavily_formats_answer_and_results(self):
        response = mock.Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "answer": "晴，25度",
            "results": [{"title": "天气", "content": "北京晴", "url": "https://example.com"}],
        }
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test", "WEB_SEARCH_PROVIDER": "tavily"}), \
            mock.patch.object(voice_web_search.requests, "post", return_value=response) as post:
            text = voice_web_search.web_search("北京天气")
        self.assertIn("晴，25度", text)
        self.assertIn("北京晴", text)
        post.assert_called_once()

    def test_missing_key_is_speakable(self):
        with mock.patch.dict(os.environ, {"TAVILY_API_KEY": "", "WEB_SEARCH_PROVIDER": "tavily"}, clear=False):
            os.environ.pop("TAVILY_API_KEY", None)
            text = voice_web_search.web_search("北京天气")
        self.assertIn("还没配置", text)


if __name__ == "__main__":
    unittest.main()
