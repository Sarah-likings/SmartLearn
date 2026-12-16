import io
import json
import sys
import unittest
from typing import get_type_hints
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import TypeAdapter

sys.path.insert(0, "course-graph")

from backend import ai_extraction, auth, main


class BackendLogicTests(unittest.TestCase):
    def test_normalise_result_filters_invalid_relations_and_duplicates(self):
        points, relations = ai_extraction._normalise_result({
            "points": [
                {"name": "机器学习", "type": "技术", "confidence": 0.9},
                {"name": "算法", "type": "概念", "confidence": "unknown"},
                {"name": "机器学习", "type": "技术", "confidence": 0.8},
                {"name": "", "type": "概念"},
            ],
            "relations": [
                {"source": "机器学习", "target": "机器学习", "type": "RELATED_TO"},
                {"source": "机器学习", "target": "不存在", "type": "RELATED_TO"},
                {"source": "机器学习", "target": "机器学习", "type": "NOT_ALLOWED"},
            ],
        })
        self.assertEqual([point["name"] for point in points], ["机器学习", "算法"])
        self.assertEqual(points[1]["confidence"], 0.7)
        self.assertEqual(relations, [])

    def test_cosine_similarity(self):
        self.assertAlmostEqual(ai_extraction._cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(ai_extraction._cosine_similarity([1, 0], [0, 1]), 0.0)
        self.assertEqual(ai_extraction._cosine_similarity([], [1]), 0.0)

    def test_session_expiration_and_logout(self):
        auth._sessions.clear()
        with patch.object(auth.time, "time", side_effect=[100.0, 100.0, 100.0 + auth.SESSION_TTL_SECONDS + 1]):
            token = auth.create_session({"id": 1, "role": "student"})
            self.assertIsNotNone(auth.get_session(token))
            self.assertIsNone(auth.get_session(token))
        auth._sessions.clear()

    def test_extraction_endpoint_response_accepts_keyword_fallback_metadata(self):
        response_type = get_type_hints(main.run_knowledge_extraction)["return"]
        result = TypeAdapter(response_type).validate_python({
            "knowledge_points": 3,
            "relations": 1,
            "mode": "keyword-fallback",
            "warning": "未配置模型密钥",
        })
        self.assertEqual(result["mode"], "keyword-fallback")

    def test_chat_completion_retries_without_response_format(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": '{"ok": true}'}}],
                }).encode("utf-8")

        rejected = ai_extraction.urllib.error.HTTPError(
            "http://llm.test/v1/chat/completions", 400, "unsupported", {}, io.BytesIO()
        )
        settings = SimpleNamespace(
            llm_base_url="http://llm.test/v1",
            llm_model="demo-model",
            llm_api_key="demo-key",
            llm_timeout_seconds=1,
        )
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction.urllib.request, "urlopen", side_effect=[rejected, FakeResponse()]
        ) as urlopen:
            result = ai_extraction._call_chat_completion(
                [{"role": "user", "content": "test"}], 0.1
            )

        self.assertEqual(result["choices"][0]["message"]["content"], '{"ok": true}')
        self.assertEqual(urlopen.call_count, 2)
        retry_payload = json.loads(urlopen.call_args_list[1].args[0].data.decode("utf-8"))
        self.assertNotIn("response_format", retry_payload)

    def test_embeddings_are_requested_in_batches_of_twenty(self):
        class FakeResponse:
            def __init__(self, size):
                self.size = size

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return json.dumps({
                    "data": [
                        {"index": index, "embedding": [float(index)]}
                        for index in range(self.size)
                    ],
                }).encode("utf-8")

        settings = SimpleNamespace(
            llm_base_url="http://llm.test/v1",
            embedding_model="demo-embedding",
            llm_api_key="demo-key",
            llm_timeout_seconds=1,
        )
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction.urllib.request,
            "urlopen",
            side_effect=[FakeResponse(20), FakeResponse(1)],
        ) as urlopen:
            vectors = ai_extraction._call_embeddings([f"text-{index}" for index in range(21)])

        self.assertEqual(len(vectors), 21)
        self.assertEqual(urlopen.call_count, 2)
        batch_sizes = [
            len(json.loads(call.args[0].data.decode("utf-8"))["input"])
            for call in urlopen.call_args_list
        ]
        self.assertEqual(batch_sizes, [20, 1])

    def test_extraction_falls_back_when_model_service_fails(self):
        settings = SimpleNamespace(llm_api_key="configured")
        chunks = [{"chunk_id": "chunk-1", "content": "机器学习和深度学习"}]
        fallback = {"knowledge_points": 2, "mentions": 2, "relations": 1}
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction, "get_course_chunks", return_value=chunks
        ), patch.object(
            ai_extraction, "_extract_chunk_result", side_effect=RuntimeError("timeout")
        ), patch.object(
            ai_extraction, "extract_keyword_knowledge", return_value=fallback.copy()
        ):
            result = ai_extraction.extract_course_knowledge("course-test")

        self.assertEqual(result["mode"], "keyword-fallback")
        self.assertEqual(result["relations"], 1)
        self.assertIn("自动切换关键词抽取", result["warning"])


if __name__ == "__main__":
    unittest.main()
