const messagesElement = document.querySelector("#messages");
const promptInput = document.querySelector("#prompt");
const promptForm = document.querySelector("#prompt-form");
const sendButton = document.querySelector("#send-button");
const languageSelect = document.querySelector("#response-language");
const attachmentList = document.querySelector("#attachment-list");
const attachmentError = document.querySelector("#attachment-error");
const filesInput = document.querySelector("#files-input");
const folderInput = document.querySelector("#folder-input");
const attachButton = document.querySelector("#attach-button");
const attachMenu = document.querySelector("#attach-menu");
const accountDialog = document.querySelector("#account-dialog");
const accountForm = document.querySelector("#account-form");
const modeButtons = [...document.querySelectorAll(".mode-button")];
const history = [];
const attachments = [];
let mode = "chat";
let busy = false;
let authMode = "register";
let account = null;
const allowedTextExtensions = new Set([
  ".txt", ".md", ".csv", ".json", ".html", ".htm", ".xml", ".yaml", ".yml",
  ".py", ".js", ".css", ".log", ".ts", ".tsx", ".java", ".c", ".cpp", ".go", ".rs",
]);
const binaryMimeByExtension = {
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".png": "image/png",
  ".webp": "image/webp",
  ".pdf": "application/pdf",
};
const maxFileSize = 6 * 1024 * 1024;
const maxTotalSize = 12 * 1024 * 1024;
const maxAttachmentCount = 8;

function showAttachmentError(message = "") {
  attachmentError.textContent = message;
  attachmentError.hidden = !message;
}

function renderAttachments() {
  attachmentList.replaceChildren();
  attachmentList.hidden = attachments.length === 0;
  for (const [index, attachment] of attachments.entries()) {
    const chip = document.createElement("span");
    chip.className = "attachment-chip";
    chip.title = attachment.name;
    const name = document.createElement("span");
    name.textContent = attachment.name;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "attachment-remove";
    remove.setAttribute("aria-label", `Retirer ${attachment.name}`);
    remove.textContent = "×";
    remove.addEventListener("click", () => {
      attachments.splice(index, 1);
      renderAttachments();
    });
    chip.append(name, remove);
    attachmentList.append(chip);
  }
}

function fileToBase64(file) {
  return file.arrayBuffer().then((buffer) => {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let offset = 0; offset < bytes.length; offset += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
    }
    return btoa(binary);
  });
}

async function addSelectedFiles(fileList) {
  const problems = [];
  for (const file of fileList) {
    const extension = `.${file.name.split(".").pop().toLowerCase()}`;
    if (!allowedTextExtensions.has(extension) && !binaryMimeByExtension[extension]) {
      problems.push(`${file.name} : format non pris en charge`);
      continue;
    }
    if (file.size > maxFileSize) {
      problems.push(`${file.name} : taille maximale de 6 Mo`);
      continue;
    }
    if (attachments.length >= maxAttachmentCount) {
      problems.push("Limite de 8 fichiers par message");
      break;
    }
    const alreadyAttached = attachments.reduce((total, item) => total + item.size, 0);
    if (alreadyAttached + file.size > maxTotalSize) {
      problems.push("Limite totale de 12 Mo par message");
      break;
    }

    const name = file.webkitRelativePath || file.name;
    if (allowedTextExtensions.has(extension)) {
      try {
        attachments.push({ name, text_content: await file.text(), size: file.size });
      } catch {
        problems.push(`${file.name} : impossible de lire le fichier`);
      }
    } else {
      try {
        attachments.push({
          name,
          data_base64: await fileToBase64(file),
          size: file.size,
        });
      } catch {
        problems.push(`${file.name} : impossible de lire le fichier`);
      }
    }
  }
  renderAttachments();
  showAttachmentError(problems.join(" · "));
}

attachButton.addEventListener("click", () => {
  const open = attachMenu.hidden;
  attachMenu.hidden = !open;
  attachButton.setAttribute("aria-expanded", String(open));
});

for (const button of attachMenu.querySelectorAll("[data-file-picker]")) {
  button.addEventListener("click", () => {
    attachMenu.hidden = true;
    attachButton.setAttribute("aria-expanded", "false");
    (button.dataset.filePicker === "folder" ? folderInput : filesInput).click();
  });
}

for (const input of [filesInput, folderInput]) {
  input.addEventListener("change", async () => {
    await addSelectedFiles(input.files);
    input.value = "";
  });
}

document.addEventListener("click", (event) => {
  if (!event.target.closest(".attach-control")) {
    attachMenu.hidden = true;
    attachButton.setAttribute("aria-expanded", "false");
  }
});

function setAuthMode(nextMode) {
  authMode = nextMode;
  for (const button of document.querySelectorAll(".auth-tab")) {
    const active = button.dataset.authMode === authMode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  }
  const passwordInput = document.querySelector("#account-password");
  passwordInput.autocomplete = authMode === "register" ? "new-password" : "current-password";
  passwordInput.minLength = authMode === "register" ? 12 : 1;
  document.querySelector("#account-help").textContent = authMode === "register"
    ? "Utilisez au moins 12 caractères. Ce compte est propre à Oryndelle AI."
    : "Saisissez le mot de passe de votre compte Oryndelle AI.";
  document.querySelector("#account-submit").textContent = authMode === "register"
    ? "Créer mon compte"
    : "Se connecter";
  document.querySelector("#account-error").hidden = true;
}

function showAccount(accountInfo) {
  account = accountInfo;
  document.querySelector("#account-button").textContent = account
    ? "Mon compte"
    : "Compte Oryndelle AI";
  document.querySelector("#account-forms").hidden = Boolean(account);
  document.querySelector("#account-profile").hidden = !account;
  if (account) {
    document.querySelector("#account-email-label").textContent = account.email;
  }
}

document.querySelector("#account-button").addEventListener("click", () => {
  accountDialog.showModal();
});
document.querySelector("#account-close").addEventListener("click", () => accountDialog.close());
document.querySelectorAll(".auth-tab").forEach((button) => {
  button.addEventListener("click", () => setAuthMode(button.dataset.authMode));
});

accountForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = document.querySelector("#account-submit");
  const errorElement = document.querySelector("#account-error");
  submit.disabled = true;
  errorElement.hidden = true;
  try {
    const response = await fetch(`/api/auth/${authMode === "register" ? "register" : "login"}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.querySelector("#account-email").value,
        password: document.querySelector("#account-password").value,
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Impossible de traiter la demande.");
    showAccount(result.account);
    accountForm.reset();
  } catch (error) {
    errorElement.textContent = error.message || "Impossible de joindre Oryndelle AI.";
    errorElement.hidden = false;
  } finally {
    submit.disabled = false;
  }
});

document.querySelector("#account-logout").addEventListener("click", async () => {
  const response = await fetch("/api/auth/logout", { method: "POST" });
  if (response.ok) showAccount(null);
});

fetch("/api/auth/me")
  .then((response) => response.ok ? response.json() : null)
  .then((result) => {
    if (result) showAccount(result.account);
  })
  .catch(() => {});

const savedLanguage = localStorage.getItem("fly-response-language");
if (["fr", "en", "es", "de"].includes(savedLanguage)) {
  languageSelect.value = savedLanguage;
}

languageSelect.addEventListener("change", () => {
  localStorage.setItem("fly-response-language", languageSelect.value);
});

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
  attachments.length = 0;
  renderAttachments();
  showAttachmentError();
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
  const typedPrompt = promptInput.value.trim();
  if ((!typedPrompt && attachments.length === 0) || busy) return;
  const prompt = typedPrompt || (mode === "html"
    ? "Crée une page web adaptée aux fichiers joints."
    : "Analyse les fichiers joints et explique leur contenu.");
  const requestAttachments = attachments.map(({ size, ...attachment }) => attachment);

  const priorHistory = history.slice(-20);
  document.querySelector("#welcome")?.remove();
  const fileNames = attachments.map((attachment) => attachment.name);
  addMessage("user", fileNames.length ? `${prompt}\n\nFichiers joints : ${fileNames.join(", ")}` : prompt);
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
      body: JSON.stringify({
        prompt,
        history: priorHistory,
        language: languageSelect.value,
        attachments: requestAttachments,
      }),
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
    attachments.length = 0;
    renderAttachments();
    showAttachmentError();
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
