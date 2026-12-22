import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from fastapi import HTTPException
from backend import main, diagnostics
from backend.submission_review import graph_quality, classroom_summary, review_html


class SubmissionReviewTests(unittest.TestCase):
    def setUp(self):
        self.points=[{'knowledge_id':'a','name':'基础','status':'approved'}, {'knowledge_id':'b','name':'目标','status':'approved'}, {'knowledge_id':'c','name':'后续','status':'approved'}]
        self.edge=lambda a,b: dict(source_id=a,target_id=b,relation_type='PREREQUISITE_OF',evidence='原文',chunk_id='chunk')

    def test_cycle_marks_affected_descendants_and_valid_dag_passes(self):
        good=graph_quality(self.points,[self.edge('a','b'),self.edge('b','c')])
        self.assertTrue(good['structural_ready'])
        bad=graph_quality(self.points,[self.edge('a','b'),self.edge('b','a'),self.edge('b','c')])
        self.assertFalse(bad['structural_ready'])
        self.assertEqual(next(i for i in bad['issues'] if i['kind']=='cycle')['count'],3)

    def test_self_duplicate_foreign_endpoint_missing_sources_and_pending(self):
        points=[dict(knowledge_id='a',name='A',status='candidate')]
        edge=self.edge('a','a'); edge['evidence']=''
        result=graph_quality(points,[edge,edge,self.edge('a','foreign')])
        kinds={i['kind'] for i in result['issues']}
        self.assertTrue({'self','duplicate','dangling','evidence','pending','cycle'}<=kinds)

    def test_empty_graph_is_not_ready_and_isolated_is_review_only(self):
        self.assertFalse(graph_quality([],[])['structural_ready'])
        report=graph_quality(self.points,[])
        self.assertTrue(report['structural_ready'])
        self.assertEqual(next(i for i in report['issues'] if i['kind']=='isolated')['count'],3)

    def test_classroom_only_current_active_students_and_distinct_latest_questions(self):
        members=[dict(user_id=1,role='student',status='active'),dict(user_id=2,role='student',status='active'),dict(user_id=3,role='student',status='disabled'),dict(user_id=4,role='teacher')]
        attempts=[dict(user_id=1,question_id=str(i),knowledge_id='b',correct=False) for i in range(3)]
        attempts += [dict(user_id=1,question_id='0',knowledge_id='b',correct=True)]*10
        attempts += [dict(user_id=999,question_id='extra',knowledge_id='b',correct=True)]
        report=classroom_summary(self.points,members,attempts,[])
        target=next(p for p in report['items'] if p['knowledge_id']=='b')
        self.assertEqual(report['student_count'],2)
        self.assertEqual(report['participants'],1)
        self.assertEqual(target['review_students'],1)
        self.assertEqual(target['insufficient_students'],1)
        self.assertIsNone(report['average_gain'])

    def test_formal_post_replaces_old_classroom_evidence(self):
        now=datetime.now(timezone.utc)
        questions=[dict(question_id=str(n),knowledge_id='b',knowledge_name='目标',options=['A','B'],correct_index=0,explanation='答案') for n in range(3)]
        assessment=dict(user_id=1,forms={'pre':questions,'post':questions},pre={'score':0,'submitted_at':now},post={'score':100,'submitted_at':now},post_answers={str(n):0 for n in range(3)})
        attempts=[dict(user_id=1,question_id='old',knowledge_id='b',correct=False,created_at=now)]
        report=classroom_summary(self.points,[dict(user_id=1,role='student')],attempts,[assessment])
        self.assertEqual(report['paired'],1);self.assertEqual(report['average_gain'],100)
        self.assertEqual(next(p for p in report['items'] if p['knowledge_id']=='b')['supported_students'],1)

    def test_no_students_no_false_percentages(self):
        report=classroom_summary(self.points,[],[],[])
        self.assertEqual(report['student_count'],0);self.assertEqual(report['participants'],0)
        self.assertIsNone(report['average_gain'])

    def test_html_escapes_course_and_knowledge_names(self):
        points=[dict(knowledge_id='a',name='<script>alert(1)</script>',status='approved')]
        report=dict(quality=graph_quality(points,[]),classroom=classroom_summary(points,[],[],[]),assessment_readiness={'message':'未准备'})
        html=review_html('<img src=x>',report,'now')
        self.assertNotIn('<script>',html);self.assertNotIn('<img src=x>',html)
        self.assertIn('&lt;script&gt;',html);self.assertIn('暂无配对数据',html)

    def test_review_and_report_check_permission_before_reading_data(self):
        with patch.object(main,'ensure_course_access',side_effect=HTTPException(403)),patch.object(diagnostics,'collection') as store:
            for route in (main.course_submission_review,main.download_submission_report):
                with self.assertRaises(HTTPException):route('course',{'id':2,'role':'student'})
            store.assert_not_called()
