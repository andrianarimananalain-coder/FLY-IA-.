import logging
import os
import re
import base64
import binascii
from pathlib import Path
from pathlib import PurePosixPath
from typing import Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel, Field

from auth import AccountExistsError, AccountStore, SESSION_DURATION_SECONDS
from knowledge import KnowledgeBase

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
KNOWLEDGE_DIR = Path(os.getenv("KNOWLEDGE_DIR", ROOT_DIR / "knowledge"))
DATABASE_PATH = Path(os.getenv("KNOWLEDGE_DB", ROOT_DIR / "data" / "knowledge.sqlite3"))
knowledge = KnowledgeBase(DATABASE_PATH)
account_store = AccountStore(Path(os.getenv("ACCOUNT_DB", ROOT_DIR / "data" / "accounts.sqlite3")))
SESSION_COOKIE = "oryndelle_session"
SECURE_COOKIES = os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"} or bool(os.getenv("RENDER"))
MAX_ATTACHMENT_BYTES = 6 * 1024 * 1024
MAX_ATTACHMENTS_BYTES = 12 * 1024 * 1024
MAX_ATTACHMENT_TEXT = 120_000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".csv", ".json", ".html", ".htm", ".xml", ".yaml", ".yml",
    ".py", ".js", ".css", ".log", ".ts", ".tsx", ".java", ".c", ".cpp", ".go", ".rs",
}
IMAGE_SIGNATURES = {
    ".jpg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    ".webp": lambda data: len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    ".pdf": lambda data: data.startswith(b"%PDF-"),
}

app = FastAPI(title="FLY IA", description="Assistant conversationnel et créateur de pages HTML")
app.mount("/static", StaticFiles(directory=ROOT_DIR / "static"), name="static")


@app.middleware("http")
async def limit_chat_request_size(request: Request, call_next):
    if request.url.path in {"/api/chat", "/api/generate"}:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                body_size = int(content_length)
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "En-tête Content-Length invalide."})
            if body_size > 18 * 1024 * 1024:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "La taille totale du message et des fichiers dépasse 18 Mo."},
                )
    return await call_next(request)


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


class PromptAttachment(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    data_base64: str | None = Field(default=None, max_length=8_400_000)
    text_content: str | None = Field(default=None, max_length=120_000)


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=12_000)
    history: list[Message] = Field(default_factory=list, max_length=20)
    language: Literal["fr", "en", "es", "de"] = "fr"
    attachments: list[PromptAttachment] = Field(default_factory=list, max_length=8)


class AccountCredentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256)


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


def generate(
    prompt: str,
    history: list[Message],
    system_instruction: str,
    attachment_parts: list[types.Part] | None = None,
) -> str:
    contents = [
        {"role": message.role, "parts": [{"text": message.content}]}
        for message in history
    ]
    contents.append({"role": "user", "parts": [{"text": prompt}, *(attachment_parts or [])]})
    return generate_contents(contents, system_instruction)


def generate_contents(
    contents: list[dict[str, object]],
    system_instruction: str,
) -> str:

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


def prepare_attachments(
    prompt: str, attachments: list[PromptAttachment]
) -> tuple[str, list[types.Part]]:
    text_sections: list[str] = []
    binary_parts: list[types.Part] = []
    total_binary_bytes = 0
    total_text_chars = 0

    for attachment in attachments:
        file_path = PurePosixPath(attachment.name.replace("\\", "/"))
        if file_path.is_absolute() or ".." in file_path.parts:
            raise HTTPException(status_code=400, detail="Le chemin d'un fichier joint est invalide.")
        filename = re.sub(r"[\x00-\x1f\x7f]", "", file_path.as_posix())
        extension = Path(filename).suffix.lower()
        if extension in TEXT_EXTENSIONS:
            if attachment.data_base64 is not None or attachment.text_content is None:
                raise HTTPException(status_code=400, detail=f"Le fichier texte {filename} est invalide.")
            total_text_chars += len(attachment.text_content)
            if total_text_chars > MAX_ATTACHMENT_TEXT:
                raise HTTPException(status_code=413, detail="Les fichiers texte joints dépassent la limite autorisée.")
            text_sections.append(f"--- Fichier joint : {filename} ---\n{attachment.text_content}")
            continue

        if extension not in IMAGE_SIGNATURES or attachment.text_content is not None or not attachment.data_base64:
            raise HTTPException(
                status_code=415,
                detail=f"Format non pris en charge pour {filename}. Utilisez une image, un PDF ou un fichier texte.",
            )
        try:
            data = base64.b64decode(attachment.data_base64, validate=True)
        except (binascii.Error, ValueError) as error:
            raise HTTPException(status_code=400, detail=f"Le fichier {filename} n'est pas valide.") from error
        total_binary_bytes += len(data)
        if len(data) > MAX_ATTACHMENT_BYTES or total_binary_bytes > MAX_ATTACHMENTS_BYTES:
            raise HTTPException(status_code=413, detail="Les fichiers joints dépassent la taille maximale autorisée.")
        if not IMAGE_SIGNATURES[extension](data):
            raise HTTPException(status_code=400, detail=f"Le contenu du fichier {filename} ne correspond pas à son format.")

        mime_type = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".pdf": "application/pdf",
        }[extension]
        binary_parts.append(types.Part.from_bytes(data=data, mime_type=mime_type))

    if text_sections:
        prompt = (
            f"{prompt}\n\nFICHIERS TEXTE FOURNIS PAR L'UTILISATEUR:\n"
            + "\n\n".join(text_sections)
        )
    return prompt, binary_parts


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


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_DURATION_SECONDS,
        httponly=True,
        secure=SECURE_COOKIES,
        samesite="lax",
        path="/",
    )


@app.post("/api/auth/register")
def register_account(credentials: AccountCredentials, response: Response) -> dict[str, dict[str, str]]:
    try:
        account, token = account_store.register(credentials.email, credentials.password)
    except AccountExistsError as error:
        raise HTTPException(status_code=409, detail="Un compte existe déjà avec cette adresse e-mail.") from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    set_session_cookie(response, token)
    return {"account": account}


@app.post("/api/auth/login")
def login_account(credentials: AccountCredentials, response: Response) -> dict[str, dict[str, str]]:
    try:
        result = account_store.authenticate(credentials.email, credentials.password)
    except ValueError:
        result = None
    if result is None:
        raise HTTPException(status_code=401, detail="Adresse e-mail ou mot de passe incorrect.")
    account, token = result
    set_session_cookie(response, token)
    return {"account": account}


@app.get("/api/auth/me")
def current_account(request: Request) -> dict[str, dict[str, str] | None]:
    return {"account": account_store.get_session(request.cookies.get(SESSION_COOKIE))}


@app.post("/api/auth/logout")
def logout_account(request: Request, response: Response) -> dict[str, bool]:
    account_store.delete_session(request.cookies.get(SESSION_COOKIE))
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=SECURE_COOKIES, samesite="lax")
    return {"logged_out": True}


@app.get("/")
def home() -> FileResponse:
    return FileResponse(ROOT_DIR / "static" / "index.html")


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, str]:
    prompt, attachment_parts = prepare_attachments(request.prompt, request.attachments)
    prompt, _ = with_knowledge(prompt)
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        if request.attachments:
            raise HTTPException(status_code=503, detail="L'analyse des fichiers joints nécessite Gemini.")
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
        attachment_parts,
    )
    return {"answer": answer}


@app.post("/api/generate")
def generate_html(request: ChatRequest) -> dict[str, str]:
    prompt, attachment_parts = prepare_attachments(request.prompt, request.attachments)
    prompt, hits = with_knowledge(prompt)
    if not os.getenv("GEMINI_API_KEY"):
        if request.attachments:
            raise HTTPException(status_code=503, detail="L'analyse des fichiers joints nécessite Gemini.")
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
        attachment_parts,
    )
    answer = re.sub(r"^```(?:html)?\s*|\s*```$", "", answer, flags=re.IGNORECASE).strip()
    if len(answer) > 40_000:
        raise HTTPException(status_code=502, detail="Le code généré dépasse la taille maximale autorisée.")
    return {"html": answer}
