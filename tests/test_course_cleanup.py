import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
from backend import main, mongo_store


class MemoryCollection:
    def __init__(self, rows, database):
        self.rows = rows
        self.database = database

    def delete_many(self, query):
        before = len(self.rows)
        self.rows[:] = [row for row in self.rows if row['course_id'] != query['course_id']]
        return SimpleNamespace(deleted_count=before - len(self.rows))


class CourseCleanupTests(unittest.TestCase):
    def test_batch_review_changes_only_requested_course_and_deduplicates(self):
        points = {'point-a': {'course': 'course-a', 'status': 'candidate'},
                  'point-b': {'course': 'course-b', 'status': 'candidate'}}
        def belongs(course_id, knowledge_id):
            return knowledge_id in points and points[knowledge_id]['course'] == course_id
        def update(knowledge_id, name, kind, status):
            points[knowledge_id]['status'] = status
            return points[knowledge_id]
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'knowledge_point_belongs_to_course', side_effect=belongs), patch.object(main, 'update_knowledge_point', side_effect=update):
            result = main.batch_review_knowledge_points('course-a', main.BatchReviewPayload(knowledge_ids=['point-a', 'point-a', 'point-b', 'missing'], status='approved'), {'id': 1, 'role': 'teacher'})
        self.assertEqual(result['updated'], 1)
        self.assertEqual(points['point-a']['status'], 'approved')
        self.assertEqual(points['point-b']['status'], 'candidate')

    def test_course_delete_removes_all_mongo_records_only_for_target_course(self):
        names = ('knowledge_details', 'course_versions', 'diagnostic_questions', 'diagnostic_attempts', 'learning_assessments')
        db = {}
        for name in names:
            db[name] = MemoryCollection([{'course_id': 'course-a'}, {'course_id': 'course-b'}], db)
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'course_exists', return_value=True), patch.object(main, 'delete_course', return_value=[]), patch.object(main, 'delete_course_memberships'), patch.object(mongo_store, '_collection', return_value=db['knowledge_details']):
            result = main.remove_course('course-a', {'id': 1, 'role': 'teacher'})
        self.assertTrue(result['deleted'])
        for name in names:
            with self.subTest(collection=name):
                self.assertEqual(db[name].rows, [{'course_id': 'course-b'}])

    def test_mongo_unavailable_prevents_graph_deletion(self):
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'course_exists', return_value=True), patch.object(main, 'delete_course', return_value=[]) as graph_delete, patch.object(main, 'delete_course_memberships'), patch.object(mongo_store, '_collection', return_value=None):
            with self.assertRaises(HTTPException) as error:
                main.remove_course('course-a', {'id': 1, 'role': 'teacher'})
        self.assertEqual(error.exception.status_code, 503)
        graph_delete.assert_not_called()

    def test_mongo_delete_error_prevents_graph_deletion(self):
        db = {}
        collection = MemoryCollection([], db)
        db['knowledge_details'] = collection
        with patch.object(main, 'ensure_course_access'), patch.object(main, 'course_exists', return_value=True), patch.object(main, 'delete_course', return_value=[]) as graph_delete, patch.object(main, 'delete_course_memberships'), patch.object(mongo_store, '_collection', return_value=collection), patch.object(collection, 'delete_many', side_effect=RuntimeError('storage unavailable')):
            with self.assertRaises(HTTPException) as error:
                main.remove_course('course-a', {'id': 1, 'role': 'teacher'})
        self.assertEqual(error.exception.status_code, 503)
        graph_delete.assert_not_called()
