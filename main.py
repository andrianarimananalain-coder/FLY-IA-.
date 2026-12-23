import logging
import os
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai.errors import APIError
from pydantic import BaseModel, Field

from knowledge import KnowledgeBase

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
KNOWLEDGE_DIR = Path(os.getenv("KNOWLEDGE_DIR", ROOT_DIR / "knowledge"))
DATABASE_PATH = Path(os.getenv("KNOWLEDGE_DB", ROOT_DIR / "data" / "knowledge.sqlite3"))
knowledge = KnowledgeBase(DATABASE_PATH)

app = FastAPI(title="FLY IA", description="Assistant conversationnel et créateur de pages HTML")
app.mount("/static", StaticFiles(directory=ROOT_DIR / "static"), name="static")


@app.on_event("startup")
def ingest_knowledge_directory() -> None:
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    imported = knowledge.ingest_directory(KNOWLEDGE_DIR)
    logger.info("Knowledge base ready: %s", knowledge.stats())
    if imported:
        logger.info("Imported %d knowledge document(s)", imported)


class Message(BaseModel):
    role: Literal["user", "model"]
    content: str = Field(min_length=1, max_length=12_000)


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=12_000)
    history: list[Message] = Field(default_factory=list, max_length=20)
    language: Literal["fr", "en", "es", "de"] = "fr"


class KnowledgeDocument(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=200_000)
    source: str | None = Field(default=None, max_length=500)


LANGUAGE_NAMES = {
    "fr": "français",
    "en": "anglais",
    "es": "espagnol",
    "de": "allemand",
}


def get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Gemini n'est pas configuré. Ajoutez GEMINI_API_KEY dans votre fichier .env.",
        )
    return genai.Client(api_key=api_key)


def generate(prompt: str, history: list[Message], system_instruction: str) -> str:
    contents = [
        {"role": message.role, "parts": [{"text": message.content}]}
        for message in history
    ]
    contents.append({"role": "user", "parts": [{"text": prompt}]})

    try:
        response = get_client().models.generate_content(
            model=MODEL,
            contents=contents,
            config={
                "system_instruction": system_instruction,
                "temperature": 0.4,
                "max_output_tokens": 8192,
            },
        )
    except APIError as error:
        logger.exception("Gemini request failed")
        raise HTTPException(status_code=502, detail="Gemini n'a pas pu répondre. Réessayez dans un instant.") from error

    answer = response.text
    if not answer or not answer.strip():
        raise HTTPException(status_code=502, detail="Gemini a renvoyé une réponse vide.")
    return answer.strip()


def with_knowledge(prompt: str) -> tuple[str, list[dict[str, str]]]:
    hits = knowledge.search(prompt, limit=8)
    if not hits:
        return prompt, []

    context = "\n\n".join(
        f"[Source: {hit['source']} | Titre: {hit['title']}]\n{hit['content']}"
        for hit in hits
    )
    augmented_prompt = (
        "Utilise les informations vérifiées ci-dessous comme connaissances prioritaires. "
        "Si elles ne répondent pas à la question, indique clairement les limites. "
        "Ne cite pas une source qui n'est pas dans le contexte.\n\n"
        f"CONNAISSANCES DE LA BASE FLY IA:\n{context}\n\n"
        f"QUESTION DE L'UTILISATEUR:\n{prompt}"
    )
    return augmented_prompt, hits


@app.get("/api/knowledge/status")
def knowledge_status() -> dict[str, int | str]:
    stats = knowledge.stats()
    return {
        "documents": stats["documents"],
        "chunks": stats["chunks"],
        "gemini": "configured" if bool(os.getenv("GEMINI_API_KEY")) else "local",
    }


@app.post("/api/knowledge/documents")
def add_knowledge_document(document: KnowledgeDocument) -> dict[str, str | int | bool]:
    source = document.source or f"api/{uuid4().hex}.txt"
    changed = knowledge.add_document(document.title, document.content, source)
    return {"added": changed, "source": source, **knowledge.stats()}


@app.post("/api/knowledge/reindex")
def reindex_knowledge() -> dict[str, str | int]:
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    imported = knowledge.ingest_directory(KNOWLEDGE_DIR)
    stats = knowledge.stats()
    return {"imported": imported, "documents": stats["documents"], "chunks": stats["chunks"]}


@app.get("/")
def home() -> FileResponse:
    return FileResponse(ROOT_DIR / "static" / "index.html")


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, str]:
    prompt, _ = with_knowledge(request.prompt)
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        local_answer = knowledge.local_answer(request.prompt)
        if local_answer:
            return {"answer": local_answer}
        return {
            "answer": "Aucune information pertinente n'est encore présente dans ma base locale. "
            "Ajoutez des documents via /api/knowledge/documents ou dans le dossier knowledge/"
        }

    answer = generate(
        prompt,
        request.history,
        "Tu es FLY IA, un assistant conversationnel utile, précis et chaleureux. "
        f"Réponds toujours en {LANGUAGE_NAMES[request.language]}, sauf si l'utilisateur demande explicitement une traduction. "
        "Aide aussi à concevoir des sites web, mais ne renvoie pas de code HTML complet "
        "à moins que l'utilisateur le demande explicitement.",
    )
    return {"answer": answer}


@app.post("/api/generate")
def generate_html(request: ChatRequest) -> dict[str, str]:
    prompt, hits = with_knowledge(request.prompt)
    if not os.getenv("GEMINI_API_KEY"):
        for hit in hits:
            if "<html" in hit["content"].lower():
                html = re.sub(r"^```(?:html)?\s*|\s*```$", "", hit["content"], flags=re.IGNORECASE).strip()
                if len(html) <= 40_000:
                    return {"html": html}
        raise HTTPException(
            status_code=503,
            detail="La génération HTML nécessite Gemini. Ajoutez une page HTML complète à la base locale pour un modèle prêt à l'emploi.",
        )

    answer = generate(
        prompt,
        request.history,
        "Tu es FLY IA, un développeur web expert. Crée une page HTML complète, autonome et "
        f"responsive. Rédige tous les textes visibles dans la langue {LANGUAGE_NAMES[request.language]}. "
        "La page doit répondre à la demande. Inclus le CSS et le JavaScript "
        "nécessaires dans le même document. Renvoie uniquement le code HTML, sans "
        "Markdown ni explication. N'inclus pas de secrets, de collecte de données ni "
        "de requêtes vers des services externes.",
    )
    answer = re.sub(r"^```(?:html)?\s*|\s*```$", "", answer, flags=re.IGNORECASE).strip()
    if len(answer) > 40_000:
        raise HTTPException(status_code=502, detail="Le code généré dépasse la taille maximale autorisée.")
    return {"html": answer}
