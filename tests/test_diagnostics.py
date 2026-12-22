import unittest
from unittest.mock import patch
from fastapi import HTTPException
from backend import diagnostics, main


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.question = dict(question_id="q1", knowledge_id="k1", knowledge_name="基础", prompt="问题", options=["甲", "乙"], correct_index=1, explanation="依据")

    def test_student_question_does_not_reveal_answer(self):
        public = diagnostics.public_question(self.question)
        self.assertNotIn("correct_index", public)
        self.assertNotIn("explanation", public)
        self.assertEqual(diagnostics.public_question(self.question, True)["correct_index"], 1)

    def test_grading_and_invalid_option(self):
        self.assertTrue(diagnostics.grade(self.question, 1)["correct"])
        self.assertFalse(diagnostics.grade(self.question, 0)["correct"])
        with self.assertRaises(HTTPException):
            diagnostics.grade(self.question, 2)

    def test_storage_failure_is_explicit(self):
        with patch.object(diagnostics, "_collection", return_value=None):
            with self.assertRaises(HTTPException) as error:
                diagnostics.collection("diagnostic_questions")
        self.assertEqual(error.exception.status_code, 503)

    def test_answer_requires_course_access_before_storage(self):
        with patch.object(main, "ensure_course_access", side_effect=HTTPException(403, "denied")), patch.object(diagnostics, "collection") as store:
            with self.assertRaises(HTTPException):
                main.answer_diagnostic("course", "q1", main.DiagnosticAnswerPayload(selected_index=0), {"id": 2, "role": "student"})
            store.assert_not_called()
