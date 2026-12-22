import io
import json
import sys
import unittest
from typing import get_type_hints
from types import SimpleNamespace
from unittest.mock import patch
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from fastapi import HTTPException

from pydantic import TypeAdapter

sys.path.insert(0, "course-graph")

from backend import ai_extraction, auth, main


class BackendLogicTests(unittest.TestCase):
    def test_builtin_admin_cannot_be_disabled_or_demoted(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, role TEXT, status TEXT, display_name TEXT)"))
            connection.execute(text("INSERT INTO users VALUES (1, 'admin', 'admin', 'active', '系统管理员')"))
        with patch.object(auth, "get_engine", return_value=engine):
            for role, status in (("admin", "disabled"), ("teacher", "active")):
                with self.assertRaises(ValueError):
                    auth.update_user(1, role, status, "系统管理员")
            with engine.connect() as connection:
                row = connection.execute(text("SELECT role, status FROM users WHERE id=1")).one()
        self.assertEqual(tuple(row), ("admin", "active"))

    def test_admin_cannot_disable_or_delete_own_account(self):
        actor = {"id": 2, "role": "admin", "username": "second_admin"}
        payload = main.UserPayload(display_name="Second", role="admin", status="disabled")
        with patch.object(main, "update_user") as update_user:
            with self.assertRaises(HTTPException) as update_error:
                main.admin_update_user(2, payload, actor)
            update_user.assert_not_called()
        self.assertEqual(update_error.exception.status_code, 403)
        with patch.object(main, "delete_user") as delete_user:
            with self.assertRaises(HTTPException) as delete_error:
                main.admin_delete_user(2, actor)
            delete_user.assert_not_called()
        self.assertEqual(delete_error.exception.status_code, 403)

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
        with patch.object(auth, "get_engine", side_effect=RuntimeError("database unavailable")), patch.object(auth.time, "time", side_effect=[100.0, 100.0, 100.0 + auth.SESSION_TTL_SECONDS + 1]):
            token = auth.create_session({"id": 1, "role": "student"})
            self.assertIsNotNone(auth.get_session(token))
            self.assertIsNone(auth.get_session(token))
        auth._sessions.clear()

    def test_extraction_endpoint_response_accepts_demo_metadata(self):
        response_type = get_type_hints(main.run_knowledge_extraction)["return"]
        result = TypeAdapter(response_type).validate_python({
            "knowledge_points": 3,
            "relations": 1,
            "mode": "keyword-demo",
            "warning": "未配置模型密钥",
        })
        self.assertEqual(result["mode"], "keyword-demo")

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

    def test_local_model_can_finish_a_response_longer_than_old_token_limit(self):
        class FakeResponse:
            def __init__(self, content):
                self.content = content

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self):
                return json.dumps({"message": {"content": self.content}}).encode("utf-8")

        def fake_urlopen(request, timeout):
            payload = json.loads(request.data.decode("utf-8"))
            content = '{"points": [], "relations": []}'
            if payload["options"]["num_predict"] < 1200:
                content = content[:-2]
            return FakeResponse(content)

        settings = SimpleNamespace(
            llm_base_url="http://host.docker.internal:11434/v1",
            llm_model="qwen3:4b",
            llm_api_key="local",
            llm_timeout_seconds=1,
        )
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            result = ai_extraction._extract_from_chunk("软件架构", "课程资料")
        self.assertEqual(result, {"points": [], "relations": []})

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
                        {"index": index, "embedding": [float(index + 1)]}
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

    def test_extraction_failure_does_not_write_demo_data(self):
        settings = SimpleNamespace(llm_api_key="configured")
        chunks = [{"chunk_id": "chunk-1", "content": "机器学习和深度学习"}]
        fallback = {"knowledge_points": 2, "mentions": 2, "relations": 1}
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction, "get_course_chunks", return_value=chunks
        ), patch.object(
            ai_extraction, "_extract_chunk_result", side_effect=RuntimeError("timeout")
        ), patch.object(
            ai_extraction, "extract_demo_knowledge", return_value=fallback.copy()
        ):
            result = ai_extraction.extract_course_knowledge("course-test")

        self.assertEqual(result["mode"], "failed")
        self.assertEqual(result["relations"], 0)
        self.assertIn("未写入演示数据", result["warning"])

    def test_extraction_reports_malformed_model_output_separately_from_service_failure(self):
        settings = SimpleNamespace(llm_api_key="configured")
        chunks = [{"chunk_id": "chunk-1", "content": "软件架构"}]
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction, "get_course_chunks", return_value=chunks
        ), patch.object(
            ai_extraction, "_extract_chunk_result", side_effect=RuntimeError("模型返回的内容不是合法 JSON")
        ), patch.object(
            ai_extraction, "extract_demo_knowledge", return_value={"knowledge_points": 1, "mentions": 1, "relations": 0}
        ):
            result = ai_extraction.extract_course_knowledge("course-test")
        self.assertIn("模型输出格式错误", result["warning"])
        self.assertNotIn("模型服务暂时不可用", result["warning"])

    def test_extraction_reports_each_finished_chunk(self):
        chunks = [
            {"chunk_id": "chunk-1", "content": "软件架构"},
            {"chunk_id": "chunk-2", "content": "应用开发"},
        ]
        progress = []
        settings = SimpleNamespace(llm_api_key="configured")
        with patch.object(ai_extraction, "get_settings", return_value=settings), patch.object(
            ai_extraction, "get_course_chunks", return_value=chunks
        ), patch.object(
            ai_extraction, "_extract_chunk_result", side_effect=lambda chunk: (chunk, {"points": [], "relations": []})
        ), patch.object(
            ai_extraction, "_supplement_extracted_points", side_effect=lambda _chunks, extracted: extracted
        ), patch.object(
            ai_extraction, "_save_extraction", return_value={"mode": "llm", "knowledge_points": 0, "mentions": 0, "relations": 0}
        ):
            ai_extraction.extract_course_knowledge("course-test", progress_callback=lambda done, total: progress.append((done, total)))
        self.assertEqual(progress, [(1, 2), (2, 2)])


if __name__ == "__main__":
    unittest.main()
