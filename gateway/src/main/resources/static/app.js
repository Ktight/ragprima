(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const form = $("#queryForm");
  const tokenInput = $("#token");
  const questionInput = $("#question");
  const sessionInput = $("#sessionId");
  const submitButton = $("#submitButton");
  const emptyState = $("#emptyState");
  const loadingState = $("#loadingState");
  const errorState = $("#errorState");
  const answerState = $("#answerState");
  const badges = $("#resultBadges");
  let activeController = null;

  function setView(view) {
    emptyState.hidden = view !== "empty";
    loadingState.hidden = view !== "loading";
    errorState.hidden = view !== "error";
    answerState.hidden = view !== "answer";
  }

  function setBusy(busy) {
    submitButton.disabled = busy;
    submitButton.querySelector("span:first-child").textContent = busy ? "查询中…" : "发送查询";
  }

  function badge(text, warning = false) {
    const item = document.createElement("span");
    item.className = warning ? "badge warn" : "badge";
    item.textContent = text;
    badges.append(item);
  }

  function showError(title, message, traceId = "") {
    badges.replaceChildren();
    $("#errorTitle").textContent = title;
    $("#errorMessage").textContent = message;
    $("#errorTrace").textContent = traceId ? `Trace ID: ${traceId}` : "";
    setView("error");
  }

  function renderSources(sources) {
    const list = $("#sourceList");
    list.replaceChildren();
    $("#sourceCount").textContent = `${sources.length} 项`;
    if (!sources.length) {
      const empty = document.createElement("li");
      empty.className = "source-card";
      empty.textContent = "当前响应没有可核验来源；请检查是否触发安全降级。";
      list.append(empty);
      return;
    }
    sources.forEach((source, index) => {
      const location = source.location || {};
      const item = document.createElement("li");
      item.className = "source-card";
      const title = document.createElement("strong");
      title.textContent = `[${index + 1}] ${location.section_path || source.doc_id || "未命名来源"}`;
      const path = document.createElement("p");
      path.textContent = location.source_path || "未提供来源路径";
      const score = document.createElement("span");
      const numericScore = Number(source.score);
      score.textContent = Number.isFinite(numericScore)
        ? `score ${numericScore.toFixed(3)} · chunk ${source.chunk_id || "—"}`
        : `chunk ${source.chunk_id || "—"}`;
      item.append(title, path, score);
      list.append(item);
    });
  }

  function renderAnswer(data) {
    badges.replaceChildren();
    badge(data.fallback ? "安全降级" : "有据回答", Boolean(data.fallback));
    if (data.cached) badge("缓存命中");
    if (data.degraded) badge(`降级：${data.degrade_level || "unknown"}`, true);
    if (data.route?.intent) badge(`路由：${data.route.intent}`);

    $("#answerText").textContent = data.text || "响应中没有答案文本。";
    const confidence = Math.max(0, Math.min(1, Number(data.confidence) || 0));
    $("#confidenceValue").textContent = `${Math.round(confidence * 100)}%`;
    $("#confidenceBar").style.width = `${confidence * 100}%`;
    $("#traceId").textContent = data.trace_id || "—";
    $("#routeInfo").textContent = data.route?.intent || "static-rag";
    $("#stopReason").textContent = data.stop_reason || "completed";
    renderSources(Array.isArray(data.sources) ? data.sources : []);
    $("#rawJson").textContent = JSON.stringify(data, null, 2);
    setView("answer");
  }

  async function parseResponse(response) {
    const contentType = response.headers.get("content-type") || "";
    if (!contentType.includes("application/json")) {
      throw new Error(`服务返回了非 JSON 响应（HTTP ${response.status}）`);
    }
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(data.error || data.detail || `请求失败（HTTP ${response.status}）`);
      error.code = data.code || `HTTP_${response.status}`;
      error.traceId = data.trace_id || response.headers.get("x-trace-id") || "";
      throw error;
    }
    return data;
  }

  async function submitQuery(event) {
    event.preventDefault();
    const token = tokenInput.value.trim();
    const question = questionInput.value.trim();
    if (!token) {
      showError("缺少访问令牌", "请粘贴由鉴权服务签发的 JWT。令牌不会写入浏览器存储。");
      tokenInput.focus();
      return;
    }
    if (!question) {
      showError("问题不能为空", "请输入需要查询的知识库问题。");
      questionInput.focus();
      return;
    }

    activeController?.abort();
    activeController = new AbortController();
    const timeout = window.setTimeout(() => activeController.abort(), 20000);
    const mode = form.elements.mode.value;
    const payload = { question };
    if (sessionInput.value.trim()) payload.session_id = sessionInput.value.trim();

    setBusy(true);
    badges.replaceChildren();
    setView("loading");
    try {
      const response = await fetch(mode === "agent" ? "/api/agent/query" : "/api/query", {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${token}`,
          "Content-Type": "application/json"
        },
        body: JSON.stringify(payload),
        signal: activeController.signal
      });
      renderAnswer(await parseResponse(response));
    } catch (error) {
      if (error.name === "AbortError") {
        showError("请求超时", "20 秒内未收到响应。请稍后重试，并使用 Trace ID 检查服务日志。");
      } else {
        showError(error.code || "请求失败", error.message, error.traceId);
      }
    } finally {
      window.clearTimeout(timeout);
      setBusy(false);
      activeController = null;
    }
  }

  async function checkHealth() {
    const health = $("#health");
    const text = $("#healthText");
    try {
      const response = await fetch("/actuator/health", { cache: "no-store" });
      const data = await response.json();
      const up = response.ok && data.status === "UP";
      health.className = `health ${up ? "up" : "down"}`;
      text.textContent = up ? "网关运行正常" : "网关状态异常";
    } catch {
      health.className = "health down";
      text.textContent = "无法连接网关";
    }
  }

  form.addEventListener("submit", submitQuery);
  questionInput.addEventListener("input", () => {
    $("#charCount").textContent = `${questionInput.value.length} / 4096`;
  });
  questionInput.addEventListener("keydown", (event) => {
    if (event.ctrlKey && event.key === "Enter") form.requestSubmit();
  });
  $("#toggleToken").addEventListener("click", (event) => {
    const show = tokenInput.type === "password";
    tokenInput.type = show ? "text" : "password";
    event.currentTarget.textContent = show ? "隐藏" : "显示";
    event.currentTarget.setAttribute("aria-label", show ? "隐藏令牌" : "显示令牌");
  });
  $("#clearButton").addEventListener("click", () => {
    activeController?.abort();
    questionInput.value = "";
    $("#charCount").textContent = "0 / 4096";
    badges.replaceChildren();
    setView("empty");
    questionInput.focus();
  });
  document.querySelectorAll("[data-question]").forEach((button) => {
    button.addEventListener("click", () => {
      questionInput.value = button.dataset.question;
      $("#charCount").textContent = `${questionInput.value.length} / 4096`;
      questionInput.focus();
    });
  });

  checkHealth();
  window.setInterval(checkHealth, 15000);
})();
