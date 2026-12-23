import tempfile
import unittest
from pathlib import Path

from auth import AccountExistsError, AccountStore


class AccountStoreTests(unittest.TestCase):
    def test_registration_login_and_session_revocation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = AccountStore(Path(directory) / "accounts.sqlite3")
            account, token = store.register("User@Example.com", "correct-horse-battery")

            self.assertEqual(account["email"], "user@example.com")
            self.assertEqual(store.get_session(token), account)
            self.assertIsNone(store.authenticate("user@example.com", "incorrect-password"))

            logged_in, login_token = store.authenticate(
                "USER@example.com", "correct-horse-battery"
            )
            self.assertEqual(logged_in, account)
            self.assertEqual(store.get_session(login_token), account)

            store.delete_session(login_token)
            self.assertIsNone(store.get_session(login_token))

    def test_duplicate_email_is_case_insensitive(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = AccountStore(Path(directory) / "accounts.sqlite3")
            store.register("user@example.com", "correct-horse-battery")
            with self.assertRaises(AccountExistsError):
                store.register("USER@example.com", "another-secure-password")

    def test_rejects_short_password(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = AccountStore(Path(directory) / "accounts.sqlite3")
            with self.assertRaises(ValueError):
                store.register("user@example.com", "short")


if __name__ == "__main__":
    unittest.main()
