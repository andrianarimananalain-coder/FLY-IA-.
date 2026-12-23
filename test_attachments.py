import base64
import unittest

from fastapi import HTTPException

from main import PromptAttachment, prepare_attachments


class PromptAttachmentTests(unittest.TestCase):
    def test_text_file_is_added_to_prompt(self) -> None:
        prompt, parts = prepare_attachments(
            "Summarize this",
            [PromptAttachment(name="notes.md", text_content="Important project notes.")],
        )

        self.assertIn("FICHIERS TEXTE FOURNIS", prompt)
        self.assertIn("Important project notes.", prompt)
        self.assertEqual(parts, [])

    def test_png_is_converted_to_gemini_image_part(self) -> None:
        image_data = b"\x89PNG\r\n\x1a\nimage"
        prompt, parts = prepare_attachments(
            "Describe it",
            [
                PromptAttachment(
                    name="picture.png",
                    data_base64=base64.b64encode(image_data).decode("ascii"),
                )
            ],
        )

        self.assertEqual(prompt, "Describe it")
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0].inline_data.mime_type, "image/png")
        self.assertEqual(parts[0].inline_data.data, image_data)

    def test_rejects_mismatched_image_signature(self) -> None:
        with self.assertRaises(HTTPException) as error:
            prepare_attachments(
                "Describe it",
                [
                    PromptAttachment(
                        name="picture.png",
                        data_base64=base64.b64encode(b"not an image").decode("ascii"),
                    )
                ],
            )

        self.assertEqual(error.exception.status_code, 400)

    def test_rejects_unsupported_extensions(self) -> None:
        with self.assertRaises(HTTPException) as error:
            prepare_attachments(
                "Review this",
                [PromptAttachment(name="archive.zip", data_base64="dGVzdA==")],
            )

        self.assertEqual(error.exception.status_code, 415)

    def test_rejects_parent_directory_paths(self) -> None:
        with self.assertRaises(HTTPException) as error:
            prepare_attachments(
                "Review this",
                [PromptAttachment(name="../notes.md", text_content="Private path")],
            )

        self.assertEqual(error.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
