import tempfile
import unittest
from pathlib import Path

from knowledge import KnowledgeBase


class KnowledgeBaseTests(unittest.TestCase):
    def test_add_search_and_replace_document(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = KnowledgeBase(Path(directory) / "knowledge.sqlite3")
            changed = database.add_document(
                "Guide FLY",
                "FLY IA utilise une base documentaire pour répondre avec précision.",
                "guides/fly.txt",
            )
            self.assertTrue(changed)
            self.assertEqual(database.stats()["documents"], 1)

            results = database.search("base documentaire précise")
            self.assertTrue(results)
            self.assertEqual(results[0]["source"], "guides/fly.txt")

            changed = database.add_document(
                "Guide FLY",
                "FLY IA peut indexer des procédures internes.",
                "guides/fly.txt",
            )
            self.assertTrue(changed)
            self.assertEqual(database.stats()["documents"], 1)

    def test_directory_ingestion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "knowledge").mkdir()
            (root / "knowledge" / "guide.md").write_text(
                "# Guide\n\nBienvenue dans la documentation locale.",
                encoding="utf-8",
            )

            database = KnowledgeBase(root / "knowledge.sqlite3")
            imported = database.ingest_directory(root / "knowledge")
            self.assertEqual(imported, 1)
            self.assertTrue(database.search("documentation locale"))


if __name__ == "__main__":
    unittest.main()
