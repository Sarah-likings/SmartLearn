import secrets
import unittest
from unittest.mock import patch

from backend import auth


class AdminBootstrapTests(unittest.TestCase):
    @patch("backend.auth.get_settings")
    @patch("backend.auth.get_engine")
    def test_initial_password_required_only_for_new_or_placeholder_account(self, engine, settings):
        connection = engine.return_value.begin.return_value.__enter__.return_value
        row = connection.execute.return_value.mappings.return_value.first
        settings.return_value.admin_initial_password = ""
        for existing in (None, {"password_hash": "demo-only"}):
            row.return_value = existing
            with self.assertRaisesRegex(RuntimeError, "ADMIN_INITIAL_PASSWORD"):
                auth.ensure_demo_admin()
        row.return_value = {"password_hash": "existing"}
        settings.reset_mock()
        auth.ensure_demo_admin()
        settings.assert_not_called()

    @patch("backend.auth.get_settings")
    @patch("backend.auth.get_engine")
    def test_initial_password_stored_as_hash(self, engine, settings):
        connection = engine.return_value.begin.return_value.__enter__.return_value
        password = secrets.token_urlsafe(24)
        settings.return_value.admin_initial_password = password
        for existing in (None, {"password_hash": "demo-only"}):
            connection.execute.return_value.mappings.return_value.first.return_value = existing
            auth.ensure_demo_admin()
            params = connection.execute.call_args.args[1]
            self.assertTrue(auth.verify_password(password, params["password_hash"]))
