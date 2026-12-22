import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from backend import ai_extraction as ai, database, main, documents


class EvidenceQualityTests(unittest.TestCase):
    def test_end_page_never_calls_model(self):
        with patch.object(ai, "_call_chat_completion") as call:
            self.assertEqual(ai._extract_from_chunk("END", "讲义"), {"points": [], "relations": []})
            call.assert_not_called()

    def test_failed_or_unconfigured_service_never_writes_demo_data(self):
        with patch.object(ai, "get_settings", return_value=SimpleNamespace(llm_api_key="")), patch.object(ai, "get_course_chunks", return_value=[{"content": "机器学习"}]), patch.object(ai, "extract_demo_knowledge") as demo:
            result = ai.extract_course_knowledge("quality-test")
            self.assertEqual(result["mode"], "unavailable")
            demo.assert_not_called()

    def test_only_verbatim_evidence_survives(self):
        result = {"points": [
            {"name": "软件架构", "evidence": "软件架构包括分层架构。"},
            {"name": "分层架构", "evidence": "软件架构包括分层架构。"},
            {"name": "机器学习", "evidence": "机器学习需要数据。"}],
            "relations": [
            {"source": "软件架构", "target": "分层架构", "type": "INCLUDES", "evidence": "软件架构包括分层架构。"},
            {"source": "软件架构", "target": "分层架构", "type": "PREREQUISITE_OF", "evidence": "这是模型编造的前置关系。"}]}
        points, relations = ai._normalise_result(result, "软件架构包括分层架构。")
        self.assertEqual([p["name"] for p in points], ["软件架构", "分层架构"])
        self.assertEqual([r["type"] for r in relations], ["INCLUDES"])
        self.assertEqual(relations[0]["evidence"], "软件架构包括分层架构。")

    def test_publication_preserves_review_states(self):
        driver = MagicMock()
        driver.execute_query.return_value.records = [{"course_id": "quality-test", "published": True}]
        with patch.object(database.GraphDatabase, "driver", return_value=driver):
            database.set_course_published("quality-test", True)
        self.assertEqual(driver.execute_query.call_count, 1)
        self.assertNotIn("point.status", driver.execute_query.call_args.args[0])

    def test_local_model_uses_configured_host(self):
        import json
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({"message": {"content": "{}"}}).encode()
        settings = SimpleNamespace(llm_base_url="http://127.0.0.1:11434/v1", llm_model="test", llm_timeout_seconds=1)
        with patch.object(ai, "get_settings", return_value=settings), patch.object(ai.urllib.request, "urlopen", return_value=response) as call:
            ai._call_chat_completion([], 0)
        self.assertEqual(call.call_args.args[0].full_url, "http://127.0.0.1:11434/api/chat")

    def test_failed_model_job_is_not_marked_completed(self):
        main._extraction_jobs["quality-job"] = {"status": "queued"}
        try:
            with patch.object(main, "get_course_statistics", return_value={}), patch.object(main, "extract_course_knowledge", return_value={"mode": "failed", "warning": "模型不可用"}):
                main._run_extraction_job("quality-job", "test", None)
            self.assertEqual(main._extraction_jobs["quality-job"]["status"], "failed")
        finally:
            main._extraction_jobs.pop("quality-job", None)

    def test_sparse_image_page_attempts_ocr_and_keeps_native_text_on_failure(self):
        page = MagicMock()
        page.get_text.side_effect = lambda *_args, **kwargs: "图内文字和标题" if "textpage" in kwargs else "标题"
        page.get_images.return_value = [(1,)]
        text, used, error = documents._extract_pdf_page(page)
        self.assertTrue(used)
        self.assertIn("图内文字", text)
        page.get_textpage_ocr.side_effect = RuntimeError("OCR unavailable")
        text, used, error = documents._extract_pdf_page(page)
        self.assertEqual(text, "标题")
        self.assertFalse(used)
        self.assertIn("OCR unavailable", error)

    def test_qa_does_not_invent_sources_when_model_cites_none(self):
        settings = SimpleNamespace(llm_api_key="local")
        chunk = {"chunk_id": "p3", "document_title": "讲义", "content": "软件架构"}
        with patch.object(ai, "get_settings", return_value=settings), patch.object(ai, "get_course_chunks", return_value=[chunk]), patch.object(ai, "_semantic_chunks", return_value=([chunk], None)), patch.object(ai, "_call_chat_completion", return_value={"choices": [{"message": {"content": '{"answer": "资料未说明", "source_chunk_ids": []}'}}]}):
            result = ai.answer_course_question("test", "食堂菜单？")
        self.assertEqual(result["sources"], [])

    def test_relation_quote_must_support_both_endpoints_and_learning_order(self):
        text = "低代码开发的优势包括降本增效。学习神经网络之前必须先学习机器学习。"
        result = {"points": [{"name": n, "evidence": text} for n in ["低代码开发", "降本增效", "机器学习", "神经网络"]], "relations": [
            {"source": "低代码开发", "target": "降本增效", "type": "PREREQUISITE_OF", "evidence": "降本增效"},
            {"source": "低代码开发", "target": "降本增效", "type": "PREREQUISITE_OF", "evidence": "低代码开发的优势包括降本增效。"},
            {"source": "机器学习", "target": "神经网络", "type": "PREREQUISITE_OF", "evidence": "学习神经网络之前必须先学习机器学习。"}]}
        _, relations = ai._normalise_result(result, text)
        self.assertEqual([(r["source"], r["target"]) for r in relations], [("机器学习", "神经网络")])
