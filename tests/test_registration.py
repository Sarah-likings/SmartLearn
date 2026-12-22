import unittest
from unittest.mock import patch
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool
from fastapi import HTTPException
from pydantic import ValidationError
from backend import auth, main


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        with self.engine.begin() as conn:
            conn.execute(text('PRAGMA foreign_keys=ON'))
            conn.execute(text('CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, display_name TEXT, role TEXT, status TEXT)'))
            conn.execute(text('CREATE TABLE account_bindings (user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, identity_number TEXT UNIQUE, phone TEXT UNIQUE NOT NULL, phone_verified BOOLEAN NOT NULL DEFAULT FALSE)'))
        self.engine_patch = patch.object(auth, 'get_engine', return_value=self.engine)
        self.engine_patch.start()
        self.addCleanup(self.engine_patch.stop)
        self.addCleanup(self.engine.dispose)

    def test_student_registers_atomic_unverified_binding_and_can_login_by_phone(self):
        result = auth.register_user('student', 'S2026001', '13900000001', 'Testing-password')
        self.assertEqual(result, {'username': 'S2026001', 'role': 'student', 'phone_verified': False})
        self.assertEqual(auth.login_user('S2026001', 'Testing-password')['role'], 'student')
        self.assertEqual(auth.login_user('13900000001', 'Testing-password')['username'], 'S2026001')
        self.assertIsNone(auth.login_user('13900000001', 'wrong'))
        with self.engine.connect() as conn:
            row = conn.execute(text('SELECT password_hash, phone_verified FROM users JOIN account_bindings ON user_id=id')).one()
        self.assertNotEqual(row.password_hash, 'Testing-password')
        self.assertFalse(row.phone_verified)

    def test_teacher_can_register_by_number_or_phone(self):
        self.assertEqual(auth.register_user('teacher', 'T100', '13900000002', 'Testing-password')['username'], 'T100')
        self.assertEqual(auth.register_user('teacher', '', '13900000003', 'Testing-password')['username'], '13900000003')

    def test_duplicate_identity_and_phone_rejected_without_extra_account(self):
        auth.register_user('student', 'S100', '13900000004', 'Testing-password')
        for identity, phone in [('S100', '13900000005'), ('S101', '13900000004')]:
            with self.assertRaises(ValueError):
                auth.register_user('student', identity, phone, 'Testing-password')
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text('SELECT COUNT(*) FROM users')).scalar_one(), 1)

    def test_alias_conflicts_rejected_in_both_creation_paths(self):
        auth.create_user('13900000006', 'Testing-password', '旧账号', 'student')
        with self.assertRaises(ValueError):
            auth.register_user('student', 'S102', '13900000006', 'Testing-password')
        auth.register_user('student', 'S103', '13900000007', 'Testing-password')
        with self.assertRaises(ValueError):
            auth.create_user('13900000007', 'Testing-password', '新账号', 'student')

    def test_binding_failure_rolls_back_user(self):
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TRIGGER reject_binding BEFORE INSERT ON account_bindings BEGIN SELECT RAISE(ABORT, 'test failure'); END"))
        with self.assertRaises(IntegrityError):
            auth.register_user('student', 'S104', '13900000008', 'Testing-password')
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text('SELECT COUNT(*) FROM users')).scalar_one(), 0)

    def test_admin_registration_and_invalid_phone_or_password_rejected(self):
        valid = dict(role='student', identity_number='S105', phone='13900000009', password='Testing-password')
        for values in [dict(role='admin'), dict(phone='1234'), dict(password='short'), dict(phone_verified=True), dict(identity_number='a b')]:
            with self.assertRaises(ValidationError):
                main.RegistrationPayload(**{**valid, **values})
        with self.assertRaises(ValueError):
            auth.register_user('admin', 'root2', '13900000009', 'Testing-password')

    def test_student_id_required_and_duplicate_api_returns_409(self):
        with self.assertRaises(HTTPException) as error:
            main.auth_register(main.RegistrationPayload(role='student', phone='13900000010', password='Testing-password'))
        self.assertEqual(error.exception.status_code, 400)
        payload = main.RegistrationPayload(role='student', identity_number='S106', phone='13900000010', password='Testing-password')
        self.assertFalse(main.auth_register(payload)['phone_verified'])
        with self.assertRaises(HTTPException) as error:
            main.auth_register(payload)
        self.assertEqual(error.exception.status_code, 409)

    def test_admin_and_public_login_are_separated_before_session_creation(self):
        admin = dict(id=1, username='admin', role='admin')
        teacher = dict(id=2, username='teacher', role='teacher')
        payload = main.LoginPayload(username='x', password='password')
        with patch.object(main, 'login_user', return_value=admin), patch.object(main, 'create_session') as session:
            with self.assertRaises(HTTPException): main.auth_login(payload)
            session.assert_not_called()
        with patch.object(main, 'login_user', return_value=teacher), patch.object(main, 'create_session') as session:
            with self.assertRaises(HTTPException): main.admin_login(payload)
            with self.assertRaises(HTTPException): main.auth_login(main.LoginPayload(username='x', password='password', role='student'))
            session.assert_not_called()
        with patch.object(main, 'login_user', return_value=admin), patch.object(main, 'create_session', return_value='token'), patch.object(main, 'write_audit_log'):
            self.assertEqual(main.admin_login(payload)['token'], 'token')

    def test_deleting_user_removes_binding_and_disabled_account_cannot_login(self):
        auth.register_user('student', 'S107', '13900000011', 'Testing-password')
        with self.engine.begin() as conn:
            conn.execute(text("UPDATE users SET status='disabled'"))
        self.assertIsNone(auth.login_user('13900000011', 'Testing-password'))
        with self.engine.begin() as conn:
            conn.execute(text('DELETE FROM users'))
            self.assertEqual(conn.execute(text('SELECT COUNT(*) FROM account_bindings')).scalar_one(), 0)
