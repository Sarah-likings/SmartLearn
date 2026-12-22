import copy
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from fastapi import HTTPException
from backend import diagnostics, main


class LearningEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.points = [{'knowledge_id': 'a', 'name': '基础'}, {'knowledge_id': 'b', 'name': '目标'}]
        self.relations = [{'source_id': 'a', 'target_id': 'b', 'relation_type': 'PREREQUISITE_OF'}]
        self.questions = [dict(question_id=f'{stage}{n}', knowledge_id='b', knowledge_name='目标', prompt=f'{stage}问题{n}', options=['甲', '乙'], correct_index=0, explanation='解析', purpose=stage, difficulty='medium') for stage in ('pre', 'post') for n in range(3)]
        self.student = {'id': 7, 'role': 'student'}

    def test_repetition_does_not_inflate_evidence_and_latest_wins(self):
        attempts = [dict(question_id='q', knowledge_id='b', correct=True)] + [dict(question_id='q', knowledge_id='b', correct=False)] * 10
        item = diagnostics.diagnose(self.points, [], attempts)['items'][1]
        self.assertEqual(item['questions'], 1)
        self.assertEqual(item['accuracy'], 100)
        self.assertEqual(item['status'], 'insufficient')

    def test_prerequisite_first_and_missing_evidence_is_explicit(self):
        attempts = [dict(question_id=str(i), knowledge_id='b', correct=False) for i in range(3)]
        report = diagnostics.diagnose(self.points, self.relations, attempts)
        self.assertEqual([r['knowledge_id'] for r in report['recommendations']], ['a', 'b'])
        self.assertEqual(report['recommendations'][0]['status'], 'insufficient')

    def test_cycles_terminate(self):
        relations = self.relations + [dict(source_id='b', target_id='a', relation_type='PREREQUISITE_OF')]
        attempts = [dict(question_id=str(i), knowledge_id='b', correct=False) for i in range(3)]
        report = diagnostics.diagnose(self.points, relations, attempts)
        self.assertTrue(report['cycle_detected'])
        self.assertEqual(len(report['recommendations']), 2)

    def test_matched_coverage_and_difficulty_required(self):
        self.assertEqual(len(diagnostics.matched_forms(self.questions)['pre']), 3)
        questions = copy.deepcopy(self.questions)
        questions[-1]['difficulty'] = 'hard'
        with self.assertRaises(HTTPException):
            diagnostics.matched_forms(questions)
        with self.assertRaises(HTTPException):
            diagnostics.matched_forms(self.questions[:2])

    def test_reused_prompt_rejected(self):
        questions = copy.deepcopy(self.questions)
        questions[-1]['prompt'] = questions[0]['prompt']
        with self.assertRaises(HTTPException):
            diagnostics.matched_forms(questions)
        practice = {**self.questions[0], 'purpose': 'practice'}
        with self.assertRaises(HTTPException):
            diagnostics.matched_forms(self.questions + [practice])

    def test_assessment_access_checked_before_storage(self):
        with patch.object(main, 'ensure_course_access', side_effect=HTTPException(403)), patch.object(diagnostics, 'collection') as storage:
            with self.assertRaises(HTTPException):
                main.start_assessment('c', self.student)
            storage.assert_not_called()

    def test_reserved_question_cannot_be_answered_as_practice(self):
        store = MagicMock()
        store.find_one.return_value = self.questions[-1]
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'get_knowledge_points', return_value=self.points), patch.object(diagnostics, 'collection', return_value=store):
            with self.assertRaises(HTTPException) as error:
                main.answer_diagnostic('c', 'post2', main.DiagnosticAnswerPayload(selected_index=0), self.student)
            self.assertEqual(error.exception.status_code, 404)
            store.insert_one.assert_not_called()

    def test_student_only_receives_current_form_without_answers(self):
        store = MagicMock()
        store.find.return_value = [{'_id': 's', 'forms': diagnostics.matched_forms(self.questions)}]
        with patch.object(main, 'ensure_course_access'), patch.object(diagnostics, 'collection', return_value=store):
            result = main.read_assessment('c', self.student)
        self.assertEqual(result['stage'], 'pre')
        self.assertTrue(all(q['purpose'] == 'pre' for q in result['questions']))
        self.assertNotIn('correct_index', result['questions'][0])
        self.assertNotIn('explanation', result['questions'][0])
        self.assertEqual(store.find.call_args.args[0], {'course_id': 'c', 'user_id': 7})

    def test_post_before_pre_and_incomplete_submission_rejected(self):
        store = MagicMock()
        store.find_one.return_value = {'_id': 's', 'forms': diagnostics.matched_forms(self.questions)}
        with patch.object(main, 'ensure_course_access'), patch.object(diagnostics, 'collection', return_value=store):
            for stage, code in [('post', 409), ('pre', 400)]:
                with self.assertRaises(HTTPException) as error:
                    main.submit_assessment('c', main.AssessmentAnswersPayload(stage=stage, answers={}), self.student)
                self.assertEqual(error.exception.status_code, code)
        store.update_one.assert_not_called()

    def test_atomic_submit_uses_frozen_questions_and_prevents_overwrite(self):
        store = MagicMock()
        store.find_one.return_value = {'_id': 's', 'forms': diagnostics.matched_forms(self.questions), 'started_at': datetime.now(timezone.utc)}
        store.update_one.return_value.modified_count = 1
        payload = main.AssessmentAnswersPayload(stage='pre', answers={f'pre{n}': 0 for n in range(3)})
        with patch.object(main, 'ensure_course_access'), patch.object(diagnostics, 'collection', return_value=store), patch.object(main, 'read_assessment', return_value={'stage': 'post'}):
            main.submit_assessment('c', payload, self.student)
            query, mutation = store.update_one.call_args.args
            self.assertEqual(query, {'_id': 's', 'pre': {'$exists': False}})
            self.assertEqual(mutation['$set']['pre']['score'], 100)
            store.update_one.return_value.modified_count = 0
            with self.assertRaises(HTTPException) as error:
                main.submit_assessment('c', payload, self.student)
            self.assertEqual(error.exception.status_code, 409)

    def test_teacher_statistics_exclude_unpaired_students(self):
        store = MagicMock()
        store.find.return_value = [dict(pre={'score': 20}, post={'score': 80}), dict(pre={'score': 50})]
        with patch.object(main, 'ensure_course_access'), patch.object(diagnostics, 'collection', return_value=store):
            result = main.read_assessment('c', {'id': 2, 'role': 'teacher'})
        self.assertEqual(result, {'started': 2, 'paired': 1, 'average_gain': 60})

    def test_post_replaces_pre_and_old_practice_evidence(self):
        from datetime import timedelta
        now = datetime.now(timezone.utc)
        practice = MagicMock()
        practice.find.return_value.sort.return_value = [dict(question_id='old', knowledge_id='b', correct=False, created_at=now - timedelta(days=1))]
        formal = MagicMock()
        formal.find_one.return_value = dict(forms=diagnostics.matched_forms(self.questions), pre={'submitted_at': now - timedelta(hours=1)}, post={'submitted_at': now}, pre_answers={f'pre{n}': 1 for n in range(3)}, post_answers={f'post{n}': 0 for n in range(3)})
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'get_knowledge_points', return_value=self.points), patch.object(main, 'get_knowledge_relations', return_value=self.relations), patch.object(diagnostics, 'collection', side_effect=lambda name: practice if name == 'diagnostic_attempts' else formal):
            result = main.diagnostic_insights('c', self.student)
        self.assertEqual(result['items'][1]['status'], 'supported')
        self.assertEqual(result['items'][1]['questions'], 3)
        self.assertEqual(result['items'][1]['accuracy'], 100)

    def test_export_contains_scores_without_student_identity(self):
        store = MagicMock()
        store.find.return_value = [dict(user_id=987654321, forms=diagnostics.matched_forms(self.questions), pre={'score': 30}, post={'score': 90})]
        with patch.object(main, 'ensure_course_access'), patch.object(diagnostics, 'collection', return_value=store):
            response = main.export_assessments('c', {'id': 2, 'role': 'teacher'})
        content = response.body.decode('utf-8-sig')
        self.assertNotIn('987654321', content)
        self.assertNotIn('解析', content)
        self.assertIn('30,90,60', content)

    def test_existing_assessment_start_is_idempotent(self):
        store = MagicMock()
        store.find_one.return_value = {'_id': 's'}
        with patch.object(main, 'ensure_course_access'), patch.object(diagnostics, 'collection', return_value=store), patch.object(main, 'read_assessment', return_value={'stage': 'pre'}):
            self.assertEqual(main.start_assessment('c', self.student), {'stage': 'pre'})
        store.update_one.assert_not_called()
