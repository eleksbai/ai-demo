const state = {
  sessionId: "",
  documents: [],
  messages: [],
  activeView: "chat",
};

const els = {
  sessionBadge: document.querySelector("#sessionBadge"),
  navItems: document.querySelectorAll(".nav-item"),
  views: document.querySelectorAll(".app-view"),
  fileInput: document.querySelector("#fileInput"),
  uploadButton: document.querySelector("#uploadButton"),
  uploadStatus: document.querySelector("#uploadStatus"),
  refreshButton: document.querySelector("#refreshButton"),
  documentList: document.querySelector("#documentList"),
  sourceToggle: document.querySelector("#sourceToggle"),
  messages: document.querySelector("#messages"),
  chatForm: document.querySelector("#chatForm"),
  messageInput: document.querySelector("#messageInput"),
  sendButton: document.querySelector("#sendButton"),
};

function historyKey() {
  return `ai_customer_history:${state.sessionId}:global`;
}

function loadHistory() {
  if (!state.sessionId) {
    state.messages = [];
    return;
  }
  try {
    state.messages = JSON.parse(localStorage.getItem(historyKey()) || "[]");
  } catch {
    state.messages = [];
  }
}

function saveHistory() {
  if (state.sessionId) {
    localStorage.setItem(historyKey(), JSON.stringify(state.messages));
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: {
      ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let detail = `请求失败：${response.status}`;
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch {
      // Keep the fallback detail.
    }
    throw new Error(detail);
  }
  return response.json();
}

function setStatus(text, isError = false) {
  els.uploadStatus.textContent = text;
  els.uploadStatus.style.color = isError ? "#b42318" : "";
}

function renderDocuments() {
  els.documentList.innerHTML = "";
  if (!state.documents.length) {
    els.documentList.innerHTML = '<div class="empty">还没有导入产品说明书</div>';
    return;
  }

  state.documents.forEach((doc) => {
    const item = document.createElement("article");
    item.className = "document-item";
    item.innerHTML = `
      <span class="document-title"></span>
      <span class="document-actions">
        <span class="document-meta">${doc.chunk_count} 个片段</span>
        <button class="delete-document" type="button">删除</button>
      </span>
    `;
    item.querySelector(".document-title").textContent = doc.filename;
    item.querySelector(".delete-document").addEventListener("click", (event) => {
      event.stopPropagation();
      deleteDocument(doc.document_id);
    });
    els.documentList.appendChild(item);
  });
}

function renderMessages() {
  els.messages.innerHTML = "";
  if (!state.messages.length) {
    els.messages.innerHTML = '<div class="empty">还没有对话记录</div>';
    return;
  }

  state.messages.forEach((message) => {
    const bubble = document.createElement("article");
    bubble.className = `message ${message.role}`;
    bubble.textContent = message.content;

    if (message.sources?.length) {
      const sources = document.createElement("div");
      sources.className = "sources";
      message.sources.forEach((source) => {
        const sourceEl = document.createElement("div");
        sourceEl.className = "source";
        const location = source.page ? `第 ${source.page} 页` : `片段 ${source.chunk_index ?? ""}`;
        sourceEl.innerHTML = `<span class="source-title"></span><span></span>`;
        sourceEl.querySelector(".source-title").textContent = `${source.filename} · ${location}`;
        sourceEl.querySelector("span:last-child").textContent = source.text;
        sources.appendChild(sourceEl);
      });
      bubble.appendChild(sources);
    }

    els.messages.appendChild(bubble);
  });
  els.messages.scrollTop = els.messages.scrollHeight;
}

function render() {
  els.sessionBadge.textContent = state.sessionId ? state.sessionId.slice(0, 8) : "未连接";
  els.navItems.forEach((item) => {
    item.classList.toggle("active", item.dataset.view === state.activeView);
  });
  els.views.forEach((view) => {
    view.classList.toggle("active", view.id === `${state.activeView}View`);
  });
  renderDocuments();
  renderMessages();
}

async function loadSession() {
  const data = await api("/api/session");
  state.sessionId = data.session_id;
}

async function loadDocuments() {
  state.documents = await api("/api/documents");
}

async function uploadDocument() {
  const file = els.fileInput.files[0];
  if (!file) {
    setStatus("请选择一个文件。", true);
    return;
  }

  const formData = new FormData();
  formData.append("file", file);
  els.uploadButton.disabled = true;
  setStatus("正在上传并索引...");

  try {
    const doc = await api("/api/documents", { method: "POST", body: formData });
    state.documents.push(doc);
    setStatus(`已索引：${doc.filename}`);
    els.fileInput.value = "";
    render();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    els.uploadButton.disabled = false;
  }
}

async function deleteDocument(documentId) {
  await api(`/api/documents/${documentId}`, { method: "DELETE" });
  state.documents = state.documents.filter((doc) => doc.document_id !== documentId);
  render();
}

async function sendMessage(event) {
  event.preventDefault();
  const content = els.messageInput.value.trim();
  if (!content) return;

  state.messages.push({ role: "user", content });
  els.messageInput.value = "";
  renderMessages();
  saveHistory();

  els.sendButton.disabled = true;
  try {
    const data = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message: content,
        show_sources: els.sourceToggle.checked,
      }),
    });
    state.messages.push({
      role: "assistant",
      content: data.answer,
      sources: data.sources || [],
    });
  } catch (error) {
    state.messages.push({ role: "assistant", content: error.message });
  } finally {
    els.sendButton.disabled = false;
    saveHistory();
    renderMessages();
  }
}

els.navItems.forEach((item) => {
  item.addEventListener("click", () => {
    state.activeView = item.dataset.view;
    render();
  });
});
els.uploadButton.addEventListener("click", uploadDocument);
els.refreshButton.addEventListener("click", async () => {
  await loadDocuments();
  render();
});
els.chatForm.addEventListener("submit", sendMessage);

(async function init() {
  try {
    await loadSession();
    await loadDocuments();
    loadHistory();
    render();
  } catch (error) {
    els.sessionBadge.textContent = "连接失败";
    setStatus(error.message, true);
  }
})();
