import os
import unittest
from unittest.mock import patch

from main import ChatRequest, chat, generate_html
from pydantic import ValidationError


class LanguagePreferenceTests(unittest.TestCase):
    def test_chat_uses_selected_response_language(self) -> None:
        request = ChatRequest(prompt="Hallo", language="de")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            with patch("main.generate", return_value="Guten Tag") as generate:
                self.assertEqual(chat(request), {"answer": "Guten Tag"})

        self.assertIn("allemand", generate.call_args.args[2])

    def test_html_generation_uses_selected_page_language(self) -> None:
        request = ChatRequest(prompt="Build a landing page", language="es")
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
            with patch("main.generate", return_value="<html><body>Hola</body></html>") as generate:
                result = generate_html(request)

        self.assertIn("Hola", result["html"])
        self.assertIn("espagnol", generate.call_args.args[2])

    def test_rejects_unsupported_language(self) -> None:
        with self.assertRaises(ValidationError):
            ChatRequest(prompt="Hello", language="it")


if __name__ == "__main__":
    unittest.main()
