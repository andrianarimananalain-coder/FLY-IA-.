const messagesElement = document.querySelector("#messages");
const promptInput = document.querySelector("#prompt");
const promptForm = document.querySelector("#prompt-form");
const sendButton = document.querySelector("#send-button");
const modeButtons = [...document.querySelectorAll(".mode-button")];
const history = [];
let mode = "chat";
let busy = false;

fetch("/api/knowledge/status")
  .then((response) => response.ok ? response.json() : null)
  .then((status) => {
    if (!status) return;
    const engine = document.querySelector("#engine-status");
    engine.textContent = status.gemini === "configured"
      ? `Gemini + ${status.documents} document${status.documents > 1 ? "s" : ""}`
      : `Mode local · ${status.documents} document${status.documents > 1 ? "s" : ""}`;
  })
  .catch(() => {});

const modeCopy = {
  chat: {
    label: "MODE CONVERSATION",
    title: "Parlez avec FLY",
    placeholder: "Écrivez votre message...",
    hint: "FLY peut faire des erreurs. Vérifiez les informations importantes.",
    tip: "Posez une question ou poursuivez une conversation.",
    welcomeTitle: "Bonjour, je suis FLY.",
    welcomeCopy: "Je peux répondre à vos questions, réfléchir avec vous ou vous aider à donner forme à une idée.",
    suggestions: ["Aide-moi à organiser mes idées", "Explique-moi un sujet simplement"],
  },
  html: {
    label: "MODE CRÉATION HTML",
    title: "Créez une page web",
    placeholder: "Décrivez la page web que vous souhaitez...",
    hint: "Décrivez le contenu, le style et les éléments interactifs souhaités.",
    tip: "Décrivez votre site. FLY générera le code et son aperçu.",
    welcomeTitle: "Quelle page voulez-vous créer ?",
    welcomeCopy: "Décrivez votre idée — par exemple un portfolio, une page d'accueil ou une invitation.",
    suggestions: ["Crée une page portfolio moderne", "Imagine une page d'accueil pour un café"],
  },
};

function scrollToLatest() {
  messagesElement.scrollTop = messagesElement.scrollHeight;
}

function addMessage(role, text) {
  const article = document.createElement("article");
  article.className = `message ${role}`;
  const label = document.createElement("div");
  label.className = "message-label";
  label.textContent = role === "user" ? "Vous" : "FLY";
  const body = document.createElement("div");
  body.className = "message-body";
  body.textContent = text;
  article.append(label, body);
  messagesElement.append(article);
  scrollToLatest();
  return article;
}

function showHtmlResult(html) {
  const article = document.createElement("article");
  article.className = "message assistant html-result";
  const label = document.createElement("div");
  label.className = "message-label";
  label.textContent = "FLY · Aperçu HTML";

  const previewWrap = document.createElement("div");
  previewWrap.className = "preview-wrap";
  const preview = document.createElement("iframe");
  preview.className = "html-preview";
  preview.title = "Aperçu de la page HTML générée";
  preview.setAttribute("sandbox", "allow-scripts");
  preview.srcdoc = html;
  previewWrap.append(preview);

  const actions = document.createElement("div");
  actions.className = "preview-actions";
  const download = document.createElement("button");
  download.type = "button";
  download.className = "secondary-button";
  download.textContent = "Télécharger le fichier .html";
  download.addEventListener("click", () => {
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "fly-creation.html";
    link.click();
    URL.revokeObjectURL(url);
  });
  const details = document.createElement("details");
  details.className = "code-details";
  const summary = document.createElement("summary");
  summary.textContent = "Afficher le code";
  const code = document.createElement("pre");
  code.textContent = html;
  details.append(summary, code);
  actions.append(download, details);

  article.append(label, previewWrap, actions);
  messagesElement.append(article);
  scrollToLatest();
}

function setMode(nextMode) {
  mode = nextMode;
  const copy = modeCopy[mode];
  for (const button of modeButtons) {
    const active = button.dataset.mode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }
  document.querySelector("#mode-label").textContent = copy.label;
  document.querySelector("#panel-title").textContent = copy.title;
  document.querySelector("#mode-tip").textContent = copy.tip;
  document.querySelector("#composer-hint").textContent = copy.hint;
  promptInput.placeholder = copy.placeholder;
  document.querySelector("#send-label").textContent = mode === "html" ? "Créer" : "Envoyer";
  document.querySelector("#welcome-title").textContent = copy.welcomeTitle;
  document.querySelector("#welcome-copy").textContent = copy.welcomeCopy;

  const suggestions = document.querySelector("#suggestions");
  suggestions.replaceChildren();
  for (const text of copy.suggestions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "suggestion";
    button.textContent = text;
    button.addEventListener("click", () => {
      promptInput.value = text;
      promptInput.focus();
    });
    suggestions.append(button);
  }
}

for (const button of modeButtons) {
  button.addEventListener("click", () => setMode(button.dataset.mode));
}

document.querySelector("#clear-chat").addEventListener("click", () => {
  history.length = 0;
  messagesElement.replaceChildren(document.querySelector("#welcome"));
  promptInput.focus();
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    promptInput.value = button.textContent;
    promptInput.focus();
  });
});

promptInput.addEventListener("input", () => {
  promptInput.style.height = "auto";
  promptInput.style.height = `${Math.min(promptInput.scrollHeight, 180)}px`;
});

promptForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const prompt = promptInput.value.trim();
  if (!prompt || busy) return;

  const priorHistory = history.slice(-20);
  document.querySelector("#welcome")?.remove();
  addMessage("user", prompt);
  promptInput.value = "";
  promptInput.style.height = "auto";
  busy = true;
  sendButton.disabled = true;
  sendButton.querySelector("#send-label").textContent = mode === "html" ? "Création..." : "Réponse...";
  const loading = addMessage("assistant", mode === "html" ? "Je prépare votre page..." : "FLY réfléchit...");
  loading.classList.add("loading");

  try {
    const response = await fetch(mode === "html" ? "/api/generate" : "/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt, history: priorHistory }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Une erreur est survenue. Réessayez.");
    loading.remove();
    if (mode === "html") {
      showHtmlResult(result.html);
      history.push({ role: "user", content: prompt }, { role: "model", content: result.html });
    } else {
      addMessage("assistant", result.answer);
      history.push({ role: "user", content: prompt }, { role: "model", content: result.answer });
    }
  } catch (error) {
    loading.remove();
    addMessage("assistant error-message", error.message || "Impossible de joindre FLY. Vérifiez votre connexion.");
  } finally {
    busy = false;
    sendButton.disabled = false;
    sendButton.querySelector("#send-label").textContent = mode === "html" ? "Créer" : "Envoyer";
    promptInput.focus();
  }
});
