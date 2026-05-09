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
  chatStatus: document.querySelector("#chatStatus"),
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
    const savedMessages = JSON.parse(localStorage.getItem(historyKey()) || "[]");
    state.messages = Array.isArray(savedMessages)
      ? savedMessages.filter((message) => !message.pending)
      : [];
  } catch {
    state.messages = [];
  }
}

function saveHistory() {
  if (!state.sessionId) {
    return;
  }
  try {
    const persistedMessages = state.messages.filter((message) => !message.pending);
    localStorage.setItem(historyKey(), JSON.stringify(persistedMessages));
  } catch (error) {
    console.warn("Failed to save chat history.", error);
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

function setChatStatus(text, isError = false) {
  els.chatStatus.textContent = text;
  els.chatStatus.style.color = isError ? "#b42318" : "";
}

function formatFileSize(size) {
  if (!Number.isFinite(size) || size <= 0) return "未知大小";
  if (size < 1024 * 1024) return `${Math.ceil(size / 1024)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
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
      <span class="document-detail"></span>
      <span class="document-actions">
        <span class="document-meta"></span>
        <span class="document-buttons">
          <button class="download-document" type="button">下载</button>
          <button class="delete-document" type="button">删除</button>
        </span>
      </span>
    `;
    item.querySelector(".document-title").textContent = doc.filename;
    item.querySelector(".document-detail").textContent =
      `${doc.source_type || "unknown"} · ${formatFileSize(doc.file_size)}`;
    item.querySelector(".document-meta").textContent = `${doc.chunk_count} 个片段`;
    item.querySelector(".download-document").addEventListener("click", (event) => {
      event.stopPropagation();
      window.location.href = `/api/documents/${doc.document_id}/download`;
    });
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
    bubble.className = `message ${message.role}${message.pending ? " pending" : ""}`;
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

function recentConversationHistory() {
  return state.messages
    .filter((message) => !message.pending && (message.role === "user" || message.role === "assistant"))
    .slice(-6)
    .map((message) => ({
      role: message.role,
      content: message.content,
    }));
}

async function sendMessage(event) {
  event.preventDefault();
  const content = els.messageInput.value.trim();
  if (!content) return;

  const history = recentConversationHistory();
  state.messages.push({ role: "user", content });
  state.messages.push({
    role: "assistant",
    content: "正在查询产品资料...",
    pending: true,
  });
  els.messageInput.value = "";
  renderMessages();
  setChatStatus("正在向后端发送请求...");

  els.sendButton.disabled = true;
  try {
    console.info("Sending chat request to backend.");
    const data = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        message: content,
        show_sources: els.sourceToggle.checked,
        history,
      }),
    });
    state.messages[state.messages.length - 1] = {
      role: "assistant",
      content: data.answer || "未找到相关产品信息。",
      sources: data.sources || [],
    };
    console.info("Backend chat response received.", data);
    setChatStatus("后端已返回结果。");
  } catch (error) {
    console.error("Chat request failed.", error);
    state.messages[state.messages.length - 1] = {
      role: "assistant",
      content: error.message,
    };
    setChatStatus(`请求失败：${error.message}`, true);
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
els.messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    els.chatForm.requestSubmit();
  }
});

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
