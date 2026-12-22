import io
import unittest
from backend.question_import import parse_questions, read_question_file, normalize_prompt


class QuestionImportTests(unittest.TestCase):
    def test_inline_options_and_answer(self):
        rows = parse_questions([(1, '1. 什么是知识图谱？\nA. 关系网络 B. 图片 C. 视频 D. 音频\n答案：A\n解析：图谱组织概念及关系。')], [{'knowledge_id':'k1','name':'知识图谱'}])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['options'], ['关系网络','图片','视频','音频'])
        self.assertEqual(rows[0]['correct_index'], 0)
        self.assertEqual(rows[0]['knowledge_id'], 'k1')
        self.assertEqual(rows[0]['source_pages'], [1])

    def test_answer_key_at_end_and_cross_page(self):
        rows = parse_questions([(1, '1、第一题？\nA、甲\nB、乙'), (2, '2、第二题？\nA、丙\nB、丁\n参考答案\n1.B  2.A')], [])
        self.assertEqual([r['correct_index'] for r in rows], [1,0])
        self.assertEqual(rows[1]['source_pages'], [2])

    def test_missing_and_multiple_answers_are_not_guessed(self):
        rows = parse_questions([(1, '1. 测试一\nA. 是\nB. 否\n2. 测试二\nA. 甲\nB. 乙\n答案：AB')], [])
        self.assertIsNone(rows[0]['correct_index'])
        self.assertIsNone(rows[1]['correct_index'])
        self.assertTrue(rows[1]['warnings'])

    def test_source_without_explanation_does_not_generate_one(self):
        rows = parse_questions([(1, '1. 测试\nA. 甲\nB. 乙\n答案：B')], [])
        self.assertEqual(rows[0]['explanation'], '')

    def test_text_file_and_unsupported_file(self):
        pages, warnings = read_question_file('test.txt', '1. 题目\nA.甲\nB.乙'.encode())
        self.assertIn('题目', pages[0][1])
        with self.assertRaises(ValueError):read_question_file('test.exe',b'file')
        with self.assertRaises(ValueError):read_question_file('empty.txt',b'')

    def test_separated_multiple_answers_are_not_single_choice(self):
        for answer in ('A B','A、B','A,B','A或B'):
            with self.subTest(answer=answer):
                row=parse_questions([(1,'1. 题目\nA. 甲\nB. 乙\n答案：'+answer)],[])[0]
                self.assertIsNone(row['correct_index'])

    def test_multiple_answers_in_key_are_not_guessed(self):
        for answer in ('A B','A, B','A或B'):
            with self.subTest(answer=answer):
                row=parse_questions([(1,'1. 题目\nA. 甲\nB. 乙\n参考答案\n1.'+answer)],[])[0]
                self.assertIsNone(row['correct_index'])

    def test_answer_key_on_heading_line(self):
        rows=parse_questions([(1,'1. 第一题\nA. 甲\nB. 乙\n参考答案：1.B')],[])
        self.assertEqual(rows[0]['correct_index'],1)

    def test_missing_option_label_requires_teacher_review(self):
        row=parse_questions([(1,'1. 题目\nA. 甲\nC. 丙\n答案：C')],[])[0]
        self.assertTrue(row['requires_review'])
        self.assertEqual(row['option_labels'],['A','C'])

    def test_prompt_normalization(self):
        self.assertEqual(normalize_prompt(' 知识 图谱？ '), normalize_prompt('知识图谱?'))


class ImportRouteTests(unittest.TestCase):
    def test_invalid_knowledge_rejected_before_any_write(self):
        from unittest.mock import patch, Mock
        from fastapi import HTTPException
        from backend import main
        store = Mock()
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'get_knowledge_points', return_value=[{'knowledge_id':'valid','name':'图谱'}]), patch('backend.diagnostics.collection', return_value=store):
            payload = main.QuestionBatchPayload(items=[main.ImportQuestionPayload(knowledge_id='other',prompt='题目',options=['甲','乙'],correct_index=0)])
            with self.assertRaises(HTTPException) as error:
                main.import_diagnostic_questions('course',payload,{'id':1,'role':'teacher'})
        self.assertEqual(error.exception.status_code,400)
        store.update_one.assert_not_called()

    def test_normalized_duplicates_skipped_and_retries_idempotent(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from backend import main
        class Store:
            def __init__(self): self.rows=[{'prompt':'旧题？'}]
            def find(self,*args):return self.rows
            def update_one(self,query,change,upsert=False):
                if any(r.get('_id')==query['_id'] for r in self.rows):return SimpleNamespace(upserted_id=None)
                self.rows.append({'_id':query['_id'],**change['$setOnInsert']});return SimpleNamespace(upserted_id=query['_id'])
        store=Store()
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'get_knowledge_points', return_value=[{'knowledge_id':'valid','name':'图谱'}]), patch('backend.diagnostics.collection', return_value=store):
            items=[main.ImportQuestionPayload(knowledge_id='valid',prompt=p,options=['甲','乙'],correct_index=0) for p in ['旧题?','新题','新 题']]
            payload=main.QuestionBatchPayload(items=items)
            first=main.import_diagnostic_questions('course',payload,{'id':1,'role':'teacher'})
            second=main.import_diagnostic_questions('course',payload,{'id':1,'role':'teacher'})
        self.assertEqual(first['imported'],1)
        self.assertEqual(first['skipped'],2)
        self.assertEqual(second['imported'],0)
        self.assertEqual(len(store.rows),2)
