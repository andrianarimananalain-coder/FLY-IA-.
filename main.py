import logging
import os
import re
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai.errors import APIError
from pydantic import BaseModel, Field

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

app = FastAPI(title="Einstein IA", description="Assistant conversationnel et créateur de pages HTML")
app.mount("/static", StaticFiles(directory=ROOT_DIR / "static"), name="static")


class Message(BaseModel):
    role: Literal["user", "model"]
    content: str = Field(min_length=1, max_length=12_000)


class ChatRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=12_000)
    history: list[Message] = Field(default_factory=list, max_length=20)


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


@app.get("/")
def home() -> FileResponse:
    return FileResponse(ROOT_DIR / "static" / "index.html")


@app.post("/api/chat")
def chat(request: ChatRequest) -> dict[str, str]:
    answer = generate(
        request.prompt,
        request.history,
        "Tu es Einstein IA, un assistant conversationnel utile, précis et chaleureux. "
        "Réponds en français sauf si l'utilisateur préfère une autre langue. "
        "Aide aussi à concevoir des sites web, mais ne renvoie pas de code HTML complet "
        "à moins que l'utilisateur le demande explicitement.",
    )
    return {"answer": answer}


@app.post("/api/generate")
def generate_html(request: ChatRequest) -> dict[str, str]:
    answer = generate(
        request.prompt,
        request.history,
        "Tu es Einstein IA, un développeur web expert. Crée une page HTML complète, "
        "autonome et responsive qui répond à la demande. Inclus le CSS et le JavaScript "
        "nécessaires dans le même document. Renvoie uniquement le code HTML, sans "
        "Markdown ni explication. N'inclus pas de secrets, de collecte de données ni "
        "de requêtes vers des services externes.",
    )
    answer = re.sub(r"^```(?:html)?\s*|\s*```$", "", answer, flags=re.IGNORECASE).strip()
    if len(answer) > 40_000:
        raise HTTPException(status_code=502, detail="Le code généré dépasse la taille maximale autorisée.")
    return {"html": answer}
