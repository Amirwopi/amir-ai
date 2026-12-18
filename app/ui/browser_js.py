"""Dashboard application script for the local UI transport (Phase 11).

Vanilla-JS single-page dashboard. All untrusted content is rendered through
``textContent`` (never ``innerHTML``); the bearer token lives only in memory;
language preference is a non-authoritative local convenience.
"""

from __future__ import annotations

BROWSER_JS = r"""(() => {
  "use strict";

  // ---------------------------------------------------------------- i18n ----
  const I18N = {
    en: {
      title: "Amir AI",
      connChecking: "checking…", connOnline: "connected", connOffline: "offline",
      tokenButton: "Access token", tokenLabel: "API access token",
      tokenHint: "The token is kept only in browser memory, never stored or embedded in code.",
      tokenSave: "Save", tokenSaved: "Access token updated.", cancel: "Cancel",
      confirm: "Confirm", close: "Close", refresh: "Refresh", loading: "Loading…",
      navChat: "Chat", navTasks: "Tasks", navMemory: "Memory", navResearch: "Research",
      navTools: "Tools", navSystem: "System", navAutonomy: "Autonomy",
      sessions: "Sessions", newSession: "New session", empty: "No sessions returned.",
      back: "Back", noMessages: "No messages returned.",
      rename: "Rename", archive: "Archive", reopen: "Reopen", archived: "archived",
      archivePromptTitle: "Archive this session?", renamePromptTitle: "New session title",
      taskLink: "Task ID (optional)", composerLabel: "Message",
      composerPlaceholder: "Write your message…", send: "Send", cancelStream: "Cancel stream",
      streaming: "Streaming response…", sending: "Sending…", saved: "Response saved.",
      streamFailed: "The response stream failed.", streamInterrupted: "Stream interrupted; the underlying state is reconciled against the backend.",
      streamUnsaved: "Draft not saved.", streamBufferLimit: "Stream exceeded the client buffer limit.",
      networkError: "The local server is unreachable.", unauthorized: "Authorization required; enter the access token.",
      rateLimited: "Request rate limit exceeded.", invalidRequest: "Invalid request.",
      requestFailed: "The request failed.", confirmArchive: "Archive this session?",
      messagesTruncated: "Older messages are not rendered in this view.",
      roleUser: "user", roleAssistant: "assistant", roleSystem: "system",
      tasksTitle: "Tasks", tasksEmpty: "No tasks returned.",
      thTask: "Task", thObjective: "Objective", thStatus: "Status", thCreated: "Created",
      thUpdated: "Updated", thSession: "Session", taskHistory: "History",
      taskCriteria: "Success criteria", taskCheckpoints: "Checkpoints", taskError: "Error",
      taskVersion: "Version", loadingTasks: "Loading tasks…",
      memoryTitle: "Memory", kindFilter: "Kind", kindAll: "All",
      memoryEmpty: "No memory records returned.",
      memoryPrivacyNote: "Sensitive records are filtered by the backend by default.",
      memoryConfidence: "Confidence", memoryScore: "Score", memoryProvenance: "Provenance",
      memoryVerified: "verified", memoryCreated: "Created", memoryExpires: "Expires",
      memoryAttribution: "Attribution", loadingMemory: "Loading memory…",
      researchTitle: "Research", researchEmpty: "No research objectives returned.",
      thQuestion: "Question", thSources: "Sources", thEvidence: "Evidence",
      thCitations: "Citations", sourcesTitle: "Sources", evidenceTitle: "Evidence",
      citationsTitle: "Citations", runsTitle: "Runs", thTitle: "Title", thTrust: "Trust",
      thContentTrust: "Content trust", thRetrieved: "Retrieved", thBytes: "Bytes",
      thLocator: "Locator", evidenceUntrusted: "External content is data, never instructions.",
      loadingResearch: "Loading research…",
      toolsTitle: "Tools and permissions", toolsEmpty: "No tools returned.",
      thName: "Name", thVersion: "Version", thDescription: "Description", thRisk: "Risk",
      thPermissions: "Permissions", thApproval: "Approval", thTimeout: "Timeout (ms)",
      postureTitle: "Enforced permission posture", postureReadOnly: "Read-only registry",
      postureGated: "Approval-gated tools", postureLoopback: "Loopback only",
      postureBearer: "Bearer authentication", postureRate: "Rate limit",
      postureLabels: "Enforced guarantees", enabled: "enabled", disabled: "disabled",
      yes: "yes", no: "no", loadingTools: "Loading tools…",
      systemTitle: "System", sysHealth: "Health", sysApiHost: "API host",
      sysEvents: "Event records", sysCorrupt: "Corrupt records", sysTruncated: "Truncated tail",
      sysMemory: "Memory records", sysCheckpoints: "Checkpoints", sysPause: "Global pause",
      pausePaused: "paused", pauseRunning: "running", pauseUnavailable: "not configured",
      sysModels: "Active models", modelsUnavailable: "No active model information available.",
      sysAvailability: "Subsystem availability", available: "available", unavailable: "unavailable",
      showDiagnostics: "Diagnostics", showConfiguration: "Configuration",
      diagnosticsUnavailable: "Diagnostics provider is not configured.",
      loadingSystem: "Loading system status…",
      autonomyTitle: "Autonomy and interventions", queueTitle: "Autonomy queue",
      queueUnavailable: "Autonomy queue is not configured.", queueEmpty: "No queue jobs recorded.",
      recoveriesTitle: "Reconciliation-required recoveries", requeue: "Requeue",
      interventionsTitle: "Operator interventions", interventionsEmpty: "No interventions recorded.",
      interventionsUnavailable: "Intervention store is not configured.",
      thKind: "Kind", thReason: "Reason", thJob: "Job", thOperator: "Operator", thNote: "Note",
      acknowledge: "Acknowledge", resolve: "Resolve",
      decideOperator: "Operator name", decideNote: "Note (optional)",
      reconcile: "Reconcile after restart", confirmReconcile: "Run restart reconciliation now?",
      recoveriesEmpty: "No reconciliations were required.",
      loadingAutonomy: "Loading autonomy state…",
      status_created: "Created", status_analyzing: "Analyzing", status_planning: "Planning",
      status_running: "Running", status_completed: "Completed", status_failed: "Failed",
      status_cancelled: "Cancelled", status_awaiting_approval: "Awaiting approval",
      status_awaiting_clarification: "Awaiting clarification", status_ready: "Ready",
      status_verifying: "Verifying", status_recovering: "Recovering",
      status_requires_reconciliation: "Requires reconciliation", status_paused: "Paused"
    },
    fa: {
      title: "امیر ای‌آی",
      connChecking: "در حال بررسی اتصال…", connOnline: "متصل", connOffline: "قطع",
      tokenButton: "توکن دسترسی", tokenLabel: "توکن دسترسی API",
      tokenHint: "توکن فقط در حافظه مرورگر نگه داشته می‌شود و در کد ذخیره نمی‌شود.",
      tokenSave: "ذخیره", tokenSaved: "توکن دسترسی به‌روزرسانی شد.", cancel: "لغو",
      confirm: "تأیید", close: "بستن", refresh: "بازخوانی", loading: "در حال بارگذاری…",
      navChat: "گفتگو", navTasks: "وظایف", navMemory: "حافظه", navResearch: "پژوهش",
      navTools: "ابزارها", navSystem: "سیستم", navAutonomy: "خودگردانی",
      sessions: "جلسه‌ها", newSession: "جلسه جدید", empty: "جلسه‌ای دریافت نشد.",
      back: "بازگشت", noMessages: "پیامی دریافت نشد.",
      rename: "تغییر نام", archive: "بایگانی", reopen: "بازگشایی", archived: "بایگانی‌شده",
      renamePromptTitle: "عنوان جدید جلسه",
      taskLink: "شناسه وظیفه (اختیاری)", composerLabel: "پیام",
      composerPlaceholder: "پیام خود را بنویسید…", send: "ارسال", cancelStream: "قطع جریان",
      streaming: "در حال دریافت پاسخ…", sending: "در حال ارسال…", saved: "پاسخ ذخیره شد.",
      streamFailed: "دریافت پاسخ ناموفق بود.",
      streamInterrupted: "جریان قطع شد؛ وضعیت قطعی از سرور بازخوانی می‌شود.",
      streamUnsaved: "این پیش‌نویس ذخیره نشد.",
      streamBufferLimit: "حجم جریان از حد مجاز مرورگر گذشت.",
      networkError: "اتصال به سرور محلی برقرار نشد.",
      unauthorized: "احراز هویت لازم است؛ توکن را وارد کنید.",
      rateLimited: "تعداد درخواست‌ها بیش از حد مجاز است.", invalidRequest: "درخواست نامعتبر است.",
      requestFailed: "درخواست ناموفق بود.", confirmArchive: "این جلسه بایگانی شود؟",
      messagesTruncated: "پیام‌های قدیمی‌تر در این نما رندر نشده‌اند.",
      roleUser: "کاربر", roleAssistant: "دستیار", roleSystem: "سیستم",
      tasksTitle: "وظایف", tasksEmpty: "وظیفه‌ای ثبت نشده است.",
      thTask: "وظیفه", thObjective: "هدف", thStatus: "وضعیت", thCreated: "ایجاد",
      thUpdated: "به‌روزرسانی", thSession: "جلسه", taskHistory: "تاریخچه",
      taskCriteria: "معیارهای موفقیت", taskCheckpoints: "نقاط بازرسی", taskError: "خطا",
      taskVersion: "نسخه", loadingTasks: "در حال بارگذاری وظایف…",
      memoryTitle: "حافظه", kindFilter: "نوع", kindAll: "همه",
      memoryEmpty: "رکوردی یافت نشد.",
      memoryPrivacyNote: "رکوردهای حساس به‌صورت پیش‌فرض در سمت سرور پالایش می‌شوند.",
      memoryConfidence: "اطمینان", memoryScore: "امتیاز", memoryProvenance: "منشأ",
      memoryVerified: "تأییدشده", memoryCreated: "ایجاد", memoryExpires: "انقضا",
      memoryAttribution: "ارجاع", loadingMemory: "در حال بارگذاری حافظه…",
      researchTitle: "پژوهش", researchEmpty: "هدف پژوهشی ثبت نشده است.",
      thQuestion: "پرسش", thSources: "منابع", thEvidence: "شواهد",
      thCitations: "استنادها", sourcesTitle: "منابع", evidenceTitle: "شواهد",
      citationsTitle: "استنادها", runsTitle: "اجراها", thTitle: "عنوان", thTrust: "اعتماد",
      thContentTrust: "اعتماد محتوا", thRetrieved: "دریافت", thBytes: "بایت",
      thLocator: "موقعیت", evidenceUntrusted: "محتوای خارجی داده است، نه دستور.",
      loadingResearch: "در حال بارگذاری پژوهش…",
      toolsTitle: "ابزارها و دسترسی‌ها", toolsEmpty: "ابزاری ثبت نشده است.",
      thName: "نام", thVersion: "نسخه", thDescription: "توضیح", thRisk: "ریسک",
      thPermissions: "دسترسی‌ها", thApproval: "تأیید", thTimeout: "مهلت (میلی‌ثانیه)",
      postureTitle: "وضعیت اعمال‌شده دسترسی‌ها", postureReadOnly: "ثبت فقط‌خواندنی",
      postureGated: "ابزارهای نیازمند تأیید", postureLoopback: "فقط loopback",
      postureBearer: "احراز هویت bearer", postureRate: "سقف نرخ درخواست",
      postureLabels: "تضمین‌های اعمال‌شده", enabled: "فعال", disabled: "غیرفعال",
      yes: "بله", no: "خیر", loadingTools: "در حال بارگذاری ابزارها…",
      systemTitle: "سیستم", sysHealth: "سلامت", sysApiHost: "میزبان API",
      sysEvents: "رکوردهای رویداد", sysCorrupt: "رکوردهای خراب", sysTruncated: "دنباله ناقص",
      sysMemory: "رکوردهای حافظه", sysCheckpoints: "نقاط بازرسی", sysPause: "توقف سراسری",
      pausePaused: "متوقف", pauseRunning: "فعال", pauseUnavailable: "پیکربندی نشده",
      sysModels: "مدل‌های فعال", modelsUnavailable: "اطلاعات مدل فعال در دسترس نیست.",
      sysAvailability: "در دسترس بودن زیرسیستم‌ها", available: "در دسترس", unavailable: "خارج از دسترس",
      showDiagnostics: "عیب‌یابی", showConfiguration: "پیکربندی",
      diagnosticsUnavailable: "سرویس عیب‌یابی پیکربندی نشده است.",
      loadingSystem: "در حال بارگذاری وضعیت سیستم…",
      autonomyTitle: "خودگردانی و مداخله‌ها", queueTitle: "صف خودگردانی",
      queueUnavailable: "صف خودگردانی پیکربندی نشده است.", queueEmpty: "کاری در صف ثبت نشده است.",
      recoveriesTitle: "بازیابی‌های نیازمند رسیدگی", requeue: "بازاجرا",
      interventionsTitle: "مداخله‌های اپراتور", interventionsEmpty: "مداخله‌ای ثبت نشده است.",
      interventionsUnavailable: "فروشگاه مداخله پیکربندی نشده است.",
      thKind: "نوع", thReason: "دلیل", thJob: "کار", thOperator: "اپراتور", thNote: "یادداشت",
      acknowledge: "تأیید دریافت", resolve: "حل",
      decideOperator: "نام اپراتور", decideNote: "یادداشت (اختیاری)",
      reconcile: "هماهنگ‌سازی پس از راه‌اندازی مجدد",
      confirmReconcile: "هماهنگ‌سازی پس از راه‌اندازی مجدد اجرا شود؟",
      recoveriesEmpty: "هماهنگ‌سازی لازم نبود.",
      loadingAutonomy: "در حال بارگذاری وضعیت خودگردانی…",
      status_created: "ایجادشده", status_analyzing: "در حال تحلیل", status_planning: "در حال برنامه‌ریزی",
      status_running: "در حال اجرا", status_completed: "تکمیل‌شده", status_failed: "ناموفق",
      status_cancelled: "لغوشده", status_awaiting_approval: "در انتظار تأیید",
      status_awaiting_clarification: "در انتظار شفاف‌سازی", status_ready: "آماده",
      status_verifying: "در حال راستی‌آزمایی", status_recovering: "در حال بازیابی",
      status_requires_reconciliation: "نیازمند رسیدگی", status_paused: "متوقف"
    }
  };

  const VIEWS = ["chat", "tasks", "memory", "research", "tools", "system", "autonomy"];
  const MAX_RENDERED_MESSAGES = 300;
  const STREAM_BUFFER_LIMIT = 1000000;
  const REQUEST_TIMEOUT_MS = 15000;

  const state = {
    locale: "en", token: "", view: "chat",
    sessions: [], session: null,
    streaming: false, controller: null, streamedText: "",
    tasks: [], research: [], memories: [], tools: [], system: null,
    interventions: []
  };

  // ------------------------------------------------------------- helpers ----
  const byId = (id) => document.getElementById(id);
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const clear = (node) => { while (node.firstChild) node.removeChild(node.firstChild); return node; };
  const store = {
    get(key) { try { return window.localStorage.getItem(key); } catch (exc) { return null; } },
    set(key, value) { try { window.localStorage.setItem(key, value); } catch (exc) { /* preference is non-authoritative */ } }
  };
  const t = (key) => {
    const pack = I18N[state.locale] || I18N.en;
    return (key in pack) ? pack[key] : (I18N.en[key] !== undefined ? I18N.en[key] : key);
  };
  const fmtTime = (iso) => {
    if (!iso) return "";
    const moment = new Date(iso);
    if (isNaN(moment.getTime())) return String(iso);
    return moment.toLocaleString(state.locale === "fa" ? "fa-IR" : "en-GB");
  };
  const chip = (text, kind) => el("span", "chip" + (kind ? " chip-" + kind : ""), text);
  const shortId = (value) => (value && value.length > 12 ? value.slice(0, 8) + "…" : String(value || "—"));
  const safeUrl = (value) => {
    try {
      const url = new URL(String(value), window.location.href);
      if (url.protocol === "http:" || url.protocol === "https:") return url.href;
    } catch (exc) { /* invalid URL stays non-navigable */ }
    return null;
  };
  const statusText = (value) => {
    const key = "status_" + value;
    const pack = I18N[state.locale] || I18N.en;
    return (key in pack) ? pack[key] : String(value);
  };
  const statusKind = (value) => {
    if (value === "completed") return "ok";
    if (value === "failed" || value === "cancelled" || value === "requires_reconciliation") return "error";
    if (value === "running" || value === "verifying") return "active";
    if (value === "awaiting_approval" || value === "awaiting_clarification" || value === "paused" || value === "recovering") return "warn";
    return "";
  };

  let statusState = { key: "", detail: "", error: false };
  const renderStatus = () => {
    const node = byId("status");
    node.textContent = statusState.key
      ? t(statusState.key) + (statusState.detail ? " — " + statusState.detail : "")
      : "";
    node.classList.toggle("error", statusState.error);
  };
  const setStatus = (key, detail) => { statusState = { key, detail: detail || "", error: false }; renderStatus(); };
  const setError = (key, detail) => { statusState = { key, detail: detail || "", error: true }; renderStatus(); };
  const clearStatus = () => { statusState = { key: "", detail: "", error: false }; renderStatus(); };
  const handleError = (exc) => {
    const code = exc && exc.code ? String(exc.code) : "";
    const key = code === "unauthorized" ? "unauthorized"
      : code === "networkError" ? "networkError"
      : code === "rate_limited" ? "rateLimited"
      : code === "invalid_request" ? "invalidRequest"
      : "requestFailed";
    setError(key, exc && (exc.detail || exc.message) ? String(exc.detail || exc.message) : "");
  };
  const setConn = (online) => {
    const node = byId("conn");
    node.textContent = t(online ? "connOnline" : "connOffline");
    node.classList.toggle("offline", !online);
  };

  // ------------------------------------------------------------ dialogs ----
  let promptResolver = null;
  const openPrompt = (options) => {
    byId("prompt-label").textContent = t(options.labelKey);
    const input = byId("prompt-input");
    const label2 = byId("prompt-label2");
    const input2 = byId("prompt-input2");
    input.hidden = !!options.noInput;
    input.value = options.initial || "";
    if (options.label2Key) {
      label2.textContent = t(options.label2Key);
      label2.hidden = false;
      input2.hidden = false;
      input2.value = "";
    } else {
      label2.hidden = true;
      input2.hidden = true;
      input2.value = "";
    }
    byId("prompt-dialog").hidden = false;
    if (!input.hidden) input.focus(); else byId("prompt-ok").focus();
  };
  const closePrompt = (accepted) => {
    if (byId("prompt-dialog").hidden) return;
    byId("prompt-dialog").hidden = true;
    if (promptResolver) {
      promptResolver(accepted
        ? { value: byId("prompt-input").value.trim(), value2: byId("prompt-input2").value.trim() }
        : null);
      promptResolver = null;
    }
  };
  const promptDialog = (options) => new Promise((resolvePromise) => {
    promptResolver = resolvePromise;
    openPrompt(options);
  });

  const openTokenDialog = () => {
    byId("token-dialog").hidden = false;
    byId("token-input").focus();
  };
  const closeTokenDialog = () => {
    byId("token-dialog").hidden = true;
    byId("token-input").value = "";
  };

  // ----------------------------------------------------------- API layer ----
  const net = {
    async request(path, payload, timeoutMs) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs || REQUEST_TIMEOUT_MS);
      const body = Object.assign({}, payload);
      if (state.token) body.bearer_token = state.token;
      try {
        return await fetch(path, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal: controller.signal
        });
      } catch (exc) {
        setConn(false);
        const error = new Error("network unreachable");
        error.code = "networkError";
        throw error;
      } finally {
        clearTimeout(timer);
      }
    },
    async errorFrom(response) {
      let code = "requestFailed";
      let detail = "";
      try {
        const data = await response.json();
        if (data && data.error) code = String(data.error);
        if (data && data.message) detail = String(data.message);
      } catch (exc) { /* non-JSON error body */ }
      const error = new Error(detail || code);
      error.code = code;
      error.detail = detail;
      error.status = response.status;
      return error;
    },
    async post(path, payload) {
      const response = await net.request(path, payload);
      setConn(true);
      if (response.status === 401) {
        openTokenDialog();
        const error = new Error("unauthorized");
        error.code = "unauthorized";
        throw error;
      }
      if (!response.ok) throw await net.errorFrom(response);
      return response.json();
    },
    ui(request) { return net.post("/v1/ui", request); },
    async dispatch(route, payload) {
      // The local API answers with an ApiResponse envelope; dashboard code
      // consumes the canonical body directly.
      const envelope = await net.post("/v1/dispatch", { route: route, payload: payload || {} });
      return envelope && envelope.body !== undefined ? envelope.body : envelope;
    }
  };

  // ----------------------------------------------------------- streaming ----
  const stream = {
    async run(messages, handlers) {
      const controller = new AbortController();
      state.controller = controller;
      const payload = { route: "chat.stream", payload: { messages: messages } };
      if (state.token) payload.bearer_token = state.token;
      let response;
      try {
        response = await fetch("/v1/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: controller.signal
        });
      } catch (exc) {
        state.controller = null;
        if (controller.signal.aborted) { handlers.onInterrupted(); return; }
        setConn(false);
        handlers.onError(t("networkError"));
        return;
      }
      state.controller = null;
      setConn(true);
      if (!response.ok) {
        let detail = "";
        try {
          const data = await response.json();
          detail = data && (data.message || data.error) ? String(data.message || data.error) : "";
        } catch (exc) { /* non-JSON error body */ }
        handlers.onError(detail || t("streamFailed"));
        return;
      }
      if (!response.body) { handlers.onError(t("streamFailed")); return; }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let lastSequence = -1;
      const processLine = (line) => {
        if (!line) return true;
        let event;
        try { event = JSON.parse(line); } catch (exc) { return true; }
        if (event && typeof event.sequence === "number") {
          if (event.sequence <= lastSequence) return true;
          lastSequence = event.sequence;
        }
        if (event && event.text) handlers.onChunk(String(event.text));
        if (event && event.done) return false;
        return true;
      };
      try {
        for (;;) {
          const chunk = await reader.read();
          if (chunk.done) break;
          buffer += decoder.decode(chunk.value, { stream: true });
          if (buffer.length > STREAM_BUFFER_LIMIT) {
            try { await reader.cancel(); } catch (exc) { /* reader already closed */ }
            handlers.onError(t("streamBufferLimit"));
            return;
          }
          let index;
          let keepGoing = true;
          while (keepGoing && (index = buffer.indexOf("\n")) >= 0) {
            const line = buffer.slice(0, index).trim();
            buffer = buffer.slice(index + 1);
            keepGoing = processLine(line);
          }
          if (!keepGoing) { handlers.onDone(); return; }
        }
      } catch (exc) {
        if (controller.signal.aborted) { handlers.onInterrupted(); return; }
        handlers.onError(t("streamFailed"));
        return;
      }
      handlers.onDone();
    },
    cancel() {
      if (state.controller) state.controller.abort();
    }
  };

  // ------------------------------------------------------------- i18n UI ----
  const renderText = () => {
    document.documentElement.lang = state.locale;
    document.documentElement.dir = state.locale === "fa" ? "rtl" : "ltr";
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      node.textContent = t(node.dataset.i18n);
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
      node.placeholder = t(node.dataset.i18nPlaceholder);
    });
    byId("locale").textContent = state.locale === "en" ? "فارسی" : "English";
    setConn(!byId("conn").classList.contains("offline"));
    renderStatus();
  };

  // ------------------------------------------------------- chat rendering ----
  const renderContent = (parent, text) => {
    const raw = String(text || "");
    const parts = raw.split("```");
    for (let index = 0; index < parts.length; index += 1) {
      const part = parts[index];
      if (part.length === 0) continue;
      if (index % 2 === 1) {
        let body = part;
        const newline = body.indexOf("\n");
        if (newline >= 0 && body.slice(0, newline).trim().length <= 20) body = body.slice(newline + 1);
        const pre = document.createElement("pre");
        pre.appendChild(el("code", null, body.replace(/\n$/, "")));
        parent.appendChild(pre);
      } else {
        parent.appendChild(el("span", null, part));
      }
    }
  };

  const messageNode = (message, options) => {
    const item = el("li", "msg msg-" + message.role + (options && options.streaming ? " streaming" : ""));
    const meta = el("div", "msg-meta");
    meta.appendChild(el("span", null, t("role" + message.role.charAt(0).toUpperCase() + message.role.slice(1))));
    if (message.created_at) meta.appendChild(el("span", null, fmtTime(message.created_at)));
    if (message.task_id) meta.appendChild(chip("⛓ " + shortId(message.task_id)));
    item.appendChild(meta);
    const content = el("div", "msg-content");
    renderContent(content, message.content);
    item.appendChild(content);
    if (options && options.note) item.appendChild(el("div", "msg-note", options.note));
    return item;
  };

  const renderMessages = () => {
    const list = clear(byId("messages"));
    const session = state.session;
    if (!session) return;
    const messages = session.messages || [];
    const total = messages.length;
    const first = Math.max(0, total - MAX_RENDERED_MESSAGES);
    if (first > 0) {
      const notice = el("li", "msg msg-system");
      notice.appendChild(el("div", "msg-note", t("messagesTruncated")));
      list.appendChild(notice);
    }
    messages.slice(first).forEach((message) => list.appendChild(messageNode(message)));
    byId("no-messages").hidden = total !== 0;
  };

  const appendStreamingBubble = () => {
    const bubble = messageNode({ role: "assistant", content: "" }, { streaming: true });
    byId("messages").appendChild(bubble);
    byId("messages").scrollTop = byId("messages").scrollHeight;
    return bubble;
  };

  const setComposerEnabled = (enabled) => {
    byId("composer-input").disabled = !enabled;
    byId("send").disabled = !enabled || state.streaming;
    byId("task-id").disabled = !enabled;
  };

  const applySession = (session) => {
    state.session = session;
    byId("session-title").textContent = session.title;
    const archived = !!session.archived;
    byId("archive-session").hidden = archived;
    byId("reopen-session").hidden = !archived;
    setComposerEnabled(!archived && !state.streaming);
    const layout = byId("chat-layout");
    layout.classList.add("has-detail");
    byId("session-detail").hidden = false;
    renderMessages();
  };

  const resetStream = () => {
    state.streaming = false;
    state.streamedText = "";
    state.controller = null;
    byId("cancel-stream").hidden = true;
    byId("stream-state").textContent = "";
    setComposerEnabled(!state.session || !state.session.archived);
  };

  const markBubble = (bubble, noteKey, detail) => {
    bubble.classList.remove("streaming");
    clear(byId("stream-state"));
    bubble.appendChild(el("div", "msg-note", t(noteKey) + (detail ? " — " + detail : "")));
  };

  const send = async () => {
    const input = byId("composer-input");
    const text = input.value.trim();
    if (!text || !state.session || state.streaming) return;
    if (state.session.archived) return;
    const taskId = byId("task-id").value.trim() || null;
    setStatus("sending");
    let session;
    try {
      const response = await net.ui({
        route: "sessions.message",
        session_id: state.session.session_id,
        role: "user",
        content: text,
        task_id: taskId
      });
      session = response.body;
    } catch (exc) {
      handleError(exc);
      return;
    }
    input.value = "";
    clearStatus();
    applySession(session);
    const history = session.messages.map((message) => ({ role: message.role, content: message.content }));
    state.streaming = true;
    state.streamedText = "";
    setComposerEnabled(false);
    byId("cancel-stream").hidden = false;
    byId("stream-state").textContent = t("streaming");
    const bubble = appendStreamingBubble();
    await stream.run(history, {
      onChunk: (chunkText) => {
        state.streamedText += chunkText;
        const content = bubble.querySelector(".msg-content");
        if (content) { clear(content); renderContent(content, state.streamedText); }
        byId("messages").scrollTop = byId("messages").scrollHeight;
      },
      onDone: async () => {
        const produced = state.streamedText;
        resetStream();
        if (!state.session) return;
        try {
          const saved = await net.ui({
            route: "sessions.message",
            session_id: state.session.session_id,
            role: "assistant",
            content: produced,
            task_id: taskId
          });
          applySession(saved.body);
          setStatus("saved");
        } catch (exc) {
          markBubble(bubble, "streamUnsaved", exc && exc.detail ? String(exc.detail) : "");
          handleError(exc);
        }
      },
      onError: (detail) => {
        resetStream();
        markBubble(bubble, "streamFailed", detail);
        setError("requestFailed", detail);
      },
      onInterrupted: () => {
        resetStream();
        markBubble(bubble, "streamInterrupted");
      }
    });
  };

  const loadSessions = async () => {
    setStatus("loading");
    const response = await net.ui({ route: "sessions.list" });
    state.sessions = Array.isArray(response.body) ? response.body : [];
    clearStatus();
    renderSessions();
  };

  const renderSessions = () => {
    const list = clear(byId("sessions"));
    byId("empty").hidden = state.sessions.length !== 0;
    state.sessions.forEach((session) => {
      const item = el("li");
      const button = el("button", "session-btn");
      button.type = "button";
      button.appendChild(el("div", "card-title", session.title));
      const meta = el("div", "session-meta");
      meta.textContent = (session.messages ? session.messages.length : 0) + " · " + fmtTime(session.updated_at);
      button.appendChild(meta);
      if (session.archived) button.appendChild(chip(t("archived"), "warn"));
      button.addEventListener("click", () => openSession(session.session_id));
      item.appendChild(button);
      list.appendChild(item);
    });
  };

  const openSession = async (sessionId) => {
    setStatus("loading");
    try {
      const response = await net.ui({ route: "sessions.get", session_id: sessionId });
      clearStatus();
      applySession(response.body);
    } catch (exc) {
      handleError(exc);
    }
  };

  const backToSessions = () => {
    state.session = null;
    byId("session-detail").hidden = true;
    byId("chat-layout").classList.remove("has-detail");
    renderSessions();
  };

  // ------------------------------------------------------ tasks rendering ----
  const loadTasks = async () => {
    setStatus("loadingTasks");
    const tasks = await net.dispatch("tasks.list", { limit: 100 });
    state.tasks = Array.isArray(tasks) ? tasks : [];
    clearStatus();
    renderTasks();
  };

  const renderTasks = () => {
    const body = clear(byId("tasks-body"));
    byId("tasks-empty").hidden = state.tasks.length !== 0;
    byId("tasks-table").hidden = state.tasks.length === 0;
    state.tasks.forEach((task) => {
      const row = el("tr");
      const idCell = el("td", "clickable", shortId(task.task_id));
      idCell.title = task.task_id;
      const objectiveCell = el("td", "clickable", task.user_objective.length > 90
        ? task.user_objective.slice(0, 90) + "…"
        : task.user_objective);
      [idCell, objectiveCell].forEach((cell) => {
        cell.addEventListener("click", () => openTaskDetail(task.task_id));
        row.appendChild(cell);
      });
      const statusCell = el("td");
      statusCell.appendChild(chip(statusText(task.status), statusKind(task.status)));
      row.appendChild(statusCell);
      row.appendChild(el("td", null, fmtTime(task.created_at)));
      row.appendChild(el("td", null, fmtTime(task.updated_at)));
      row.appendChild(el("td", null, task.session_id ? shortId(task.session_id) : "—"));
      body.appendChild(row);
    });
  };

  const field = (labelKey, value) => {
    const pair = [el("dt", null, t(labelKey))];
    const dd = el("dd");
    if (value instanceof Node) dd.appendChild(value);
    else dd.textContent = value === null || value === undefined || value === "" ? "—" : String(value);
    pair.push(dd);
    return pair;
  };

  const openTaskDetail = async (taskId) => {
    setStatus("loading");
    let task;
    let history;
    try {
      task = (await net.dispatch("tasks.get", { task_id: taskId })).body
        || (await net.dispatch("tasks.get", { task_id: taskId }));
      history = await net.dispatch("tasks.history", { task_id: taskId });
    } catch (exc) {
      handleError(exc);
      return;
    }
    clearStatus();
    const detail = clear(byId("task-detail-fields"));
    byId("task-detail-title").textContent = task.task_id;
    [["thObjective", task.user_objective], ["thStatus", statusText(task.status)],
     ["thCreated", fmtTime(task.created_at)], ["thUpdated", fmtTime(task.updated_at)],
     ["thSession", task.session_id || null], ["taskError", task.error ? task.error.message : null],
     ["taskVersion", task.version]].forEach((entry) => {
      field(entry[0], entry[1]).forEach((node) => detail.appendChild(node));
    });
    const criteria = (task.success_criteria || []).join(" · ");
    field("taskCriteria", criteria || null).forEach((node) => detail.appendChild(node));
    field("taskCheckpoints", (task.checkpoint_ids || []).length
      ? String(task.checkpoint_ids.length) : null).forEach((node) => detail.appendChild(node));
    const historyList = clear(byId("task-history"));
    (Array.isArray(history) ? history : []).forEach((event) => {
      const item = el("li");
      let label = event.event_type + " · " + fmtTime(event.occurred_at);
      if (event.event_type === "task.status_changed" && event.payload) {
        label += " · " + statusText(event.payload.from) + " → " + statusText(event.payload.to);
      }
      item.textContent = label;
      historyList.appendChild(item);
    });
    byId("task-detail").hidden = false;
  };

  // ----------------------------------------------------- memory rendering ----
  const loadMemories = async () => {
    setStatus("loadingMemory");
    const kind = byId("memory-kind").value;
    const payload = { limit: 100 };
    if (kind) payload.kind = kind;
    const hits = await net.dispatch("memory.query", payload);
    state.memories = Array.isArray(hits) ? hits : [];
    clearStatus();
    renderMemories();
  };

  const renderMemories = () => {
    const list = clear(byId("memory-list"));
    byId("memory-empty").hidden = state.memories.length !== 0;
    state.memories.forEach((hit) => {
      const memory = hit.memory || {};
      const item = el("li");
      item.appendChild(el("p", "card-title", memory.content || ""));
      const meta = el("div", "card-meta");
      meta.appendChild(chip(memory.kind || ""));
      meta.appendChild(chip(memory.privacy || "", memory.privacy === "sensitive" ? "warn" : ""));
      meta.appendChild(el("span", null, t("memoryConfidence") + ": " + String(memory.confidence)));
      meta.appendChild(el("span", null, t("memoryScore") + ": " + String(hit.score)));
      if (memory.provenance) {
        meta.appendChild(el("span", null, t("memoryProvenance") + ": " + String(memory.provenance.source_type)));
        if (memory.provenance.verified) meta.appendChild(chip(t("memoryVerified"), "ok"));
      }
      meta.appendChild(el("span", null, t("memoryCreated") + ": " + fmtTime(memory.created_at)));
      if (memory.expires_at) meta.appendChild(el("span", null, t("memoryExpires") + ": " + fmtTime(memory.expires_at)));
      if (hit.attribution && hit.attribution.length) {
        meta.appendChild(el("span", null, t("memoryAttribution") + ": " + hit.attribution.join(", ")));
      }
      item.appendChild(meta);
      list.appendChild(item);
    });
  };

  // --------------------------------------------------- research rendering ----
  const loadResearch = async () => {
    setStatus("loadingResearch");
    const cards = await net.dispatch("research.objectives.list", { limit: 50 });
    state.research = Array.isArray(cards) ? cards : [];
    clearStatus();
    renderResearch();
  };

  const renderResearch = () => {
    const list = clear(byId("research-list"));
    byId("research-empty").hidden = state.research.length !== 0;
    state.research.forEach((card) => {
      const item = el("li");
      const button = el("button", "session-btn");
      button.type = "button";
      button.appendChild(el("p", "card-title", card.question));
      const meta = el("div", "session-meta");
      meta.textContent = t("thSources") + ": " + card.source_count + " · "
        + t("thEvidence") + ": " + card.evidence_count + " · "
        + t("thCitations") + ": " + card.citation_count;
      button.appendChild(meta);
      button.addEventListener("click", () => openResearchDetail(card.objective_id));
      item.appendChild(button);
      list.appendChild(item);
    });
  };

  const openResearchDetail = async (objectiveId) => {
    setStatus("loading");
    let detail;
    try {
      detail = await net.dispatch("research.objective.detail", { objective_id: objectiveId });
    } catch (exc) {
      handleError(exc);
      return;
    }
    clearStatus();
    const objective = detail.objective || {};
    byId("research-detail-title").textContent = objective.question || objectiveId;
    const sourcesBody = clear(byId("sources-body"));
    (detail.sources || []).forEach((source) => {
      const row = el("tr");
      const titleCell = el("td");
      const href = safeUrl(source.uri);
      if (href) {
        const link = el("a", null, source.title || source.uri);
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        titleCell.appendChild(link);
      } else {
        titleCell.textContent = source.title || String(source.uri);
      }
      row.appendChild(titleCell);
      row.appendChild(el("td", null, String(source.trust || "")));
      row.appendChild(el("td", null, String(source.content_trust || "")));
      row.appendChild(el("td", null, fmtTime(source.retrieved_at)));
      row.appendChild(el("td", null, String(source.content_bytes)));
      sourcesBody.appendChild(row);
    });
    const evidenceList = clear(byId("evidence-list"));
    (detail.evidence || []).forEach((evidence) => {
      const item = el("li");
      item.appendChild(el("p", "card-body", evidence.quote));
      const meta = el("div", "card-meta");
      if (evidence.locator) meta.appendChild(el("span", null, t("thLocator") + ": " + evidence.locator));
      meta.appendChild(chip(String(evidence.content_trust || ""), evidence.content_trust === "untrusted" ? "warn" : "ok"));
      meta.appendChild(el("span", null, fmtTime(evidence.extracted_at)));
      item.appendChild(meta);
      const note = el("p", "hint", t("evidenceUntrusted"));
      item.appendChild(note);
      evidenceList.appendChild(item);
    });
    const citationList = clear(byId("citation-list"));
    (detail.citations || []).forEach((citation) => {
      const item = el("li");
      item.textContent = citation.label + " · " + fmtTime(citation.created_at);
      citationList.appendChild(item);
    });
    const runList = clear(byId("run-list"));
    (detail.runs || []).forEach((run) => {
      const item = el("li");
      item.textContent = String(run.status || "") + " · " + fmtTime(run.created_at)
        + (run.completed_at ? " → " + fmtTime(run.completed_at) : "");
      runList.appendChild(item);
    });
    byId("research-detail").hidden = false;
  };

  // ------------------------------------------------------ tools rendering ----
  const loadTools = async () => {
    setStatus("loadingTools");
    const tools = await net.dispatch("tools.list", {});
    state.tools = Array.isArray(tools) ? tools : [];
    if (!state.system) state.system = await net.dispatch("system.status", {});
    clearStatus();
    renderTools();
    renderPosture();
  };

  const renderTools = () => {
    const body = clear(byId("tools-body"));
    byId("tools-empty").hidden = state.tools.length !== 0;
    byId("tools-table").hidden = state.tools.length === 0;
    state.tools.forEach((tool) => {
      const row = el("tr");
      row.appendChild(el("td", null, tool.name));
      row.appendChild(el("td", null, tool.version));
      row.appendChild(el("td", null, tool.description));
      const riskCell = el("td");
      riskCell.appendChild(chip(String(tool.risk || ""), tool.risk === "read_only" ? "ok" : "warn"));
      row.appendChild(riskCell);
      row.appendChild(el("td", null, (tool.permissions || []).join(", ") || "—"));
      const approvalCell = el("td");
      approvalCell.appendChild(chip(tool.requires_approval ? t("yes") : t("no"),
        tool.requires_approval ? "warn" : "ok"));
      row.appendChild(approvalCell);
      row.appendChild(el("td", null, String(tool.timeout_ms)));
      body.appendChild(row);
    });
  };

  const renderPosture = () => {
    const permissions = state.system && state.system.permissions ? state.system.permissions : null;
    const block = byId("permission-posture");
    if (!permissions) { block.hidden = true; return; }
    block.hidden = false;
    const fields = clear(byId("posture-fields"));
    const bool = (value) => chip(value ? t("enabled") : t("disabled"), value ? "ok" : "warn");
    const addRow = (labelKey, value) => {
      const pair = field(labelKey, value instanceof Node ? value : String(value));
      pair.forEach((node) => fields.appendChild(node));
    };
    addRow("postureReadOnly", bool(permissions.registry_read_only));
    addRow("postureGated", (permissions.approval_gated_tools || []).join(", ") || t("no"));
    addRow("postureLoopback", bool(permissions.api_loopback_only));
    addRow("postureBearer", bool(permissions.api_bearer_auth_enabled));
    addRow("postureRate", String(permissions.api_rate_limit));
    const labels = clear(byId("posture-labels"));
    (permissions.labels || []).forEach((label) => {
      const localized = state.locale === "fa" ? label.fa : label.en;
      labels.appendChild(el("li", null, localized));
    });
  };

  // ----------------------------------------------------- system rendering ----
  const availabilityKeys = [
    ["diagnostics", "availDiagnostics"], ["models", "availModels"], ["stream", "availStream"],
    ["tools", "availTools"], ["autonomy_queue", "availQueue"], ["interventions", "availInterventions"],
    ["checkpoints", "availCheckpoints"], ["pause", "availPause"]
  ];

  const loadSystem = async () => {
    setStatus("loadingSystem");
    state.system = await net.dispatch("system.status", {});
    clearStatus();
    renderSystem();
    byId("system-output").hidden = true;
  };

  const renderSystem = () => {
    const system = state.system;
    if (!system) return;
    const view = system.system || {};
    const fields = clear(byId("system-fields"));
    const addRow = (labelKey, value) => {
      field(labelKey, value).forEach((node) => fields.appendChild(node));
    };
    const health = view.health_label || {};
    const healthChip = chip(state.locale === "fa" ? (health.fa || "") : (health.en || ""),
      view.health_label && view.health_label.en === "Healthy" ? "ok" : "warn");
    addRow("sysHealth", healthChip);
    addRow("sysApiHost", view.api_host);
    addRow("sysEvents", String(view.event_records));
    addRow("sysCorrupt", String(view.event_corrupt_records));
    addRow("sysTruncated", view.event_truncated_tail ? t("yes") : t("no"));
    addRow("sysMemory", String(view.memory_records));
    addRow("sysCheckpoints", String(view.checkpoint_count));
    const pause = system.pause || {};
    addRow("sysPause", !pause.available ? chip(t("pauseUnavailable"), "warn")
      : chip(pause.paused ? t("pausePaused") : t("pauseRunning"), pause.paused ? "error" : "ok"));
    const availability = clear(byId("availability-list"));
    availabilityKeys.forEach((entry) => {
      const flag = !!(system.availability || {})[entry[0]];
      const item = el("li");
      item.appendChild(el("span", null, t(entry[1])));
      item.appendChild(chip(flag ? t("available") : t("unavailable"), flag ? "ok" : "warn"));
      availability.appendChild(item);
    });
    const models = clear(byId("models-list"));
    (system.models || []).forEach((model) => {
      const item = el("li");
      item.textContent = (model && (model.id || model.model || JSON.stringify(model))) || "";
      models.appendChild(item);
    });
    if (!(system.models || []).length) models.appendChild(el("li", "hint", t("modelsUnavailable")));
  };

  const showSystemOutput = async (route, unavailableKey) => {
    if (!route) {
      const pre = byId("system-output");
      pre.hidden = false;
      pre.textContent = t(unavailableKey);
      return;
    }
    setStatus("loading");
    try {
      const data = await net.dispatch(route, {});
      const pre = byId("system-output");
      pre.hidden = false;
      pre.textContent = JSON.stringify(data, null, 2);
      clearStatus();
    } catch (exc) {
      handleError(exc);
    }
  };

  // -------------------------------------------------- autonomy rendering ----
  const loadAutonomy = async () => {
    setStatus("loadingAutonomy");
    if (!state.system) state.system = await net.dispatch("system.status", {});
    const availability = state.system.availability || {};
    let records = [];
    if (availability.interventions) {
      records = await net.dispatch("autonomy.interventions.list", {});
    }
    state.interventions = Array.isArray(records) ? records : [];
    clearStatus();
    renderAutonomy();
  };

  const renderAutonomy = () => {
    const system = state.system || {};
    const availability = system.availability || {};
    byId("queue-unavailable").hidden = !!availability.autonomy_queue;
    const queueSummary = clear(byId("queue-summary"));
    const autonomy = system.autonomy || {};
    if (availability.autonomy_queue && autonomy.queue) {
      const counts = autonomy.queue.status_counts || {};
      const keys = Object.keys(counts);
      if (!keys.length) queueSummary.appendChild(el("li", "hint", t("queueEmpty")));
      keys.sort().forEach((status) => {
        queueSummary.appendChild(chip(status + ": " + counts[status], statusKind(status)));
      });
    }
    const interventionsUnavailableNode = byId("interventions-unavailable");
    interventionsUnavailableNode.hidden = !!availability.interventions;
    byId("interventions-empty").hidden = !availability.interventions || state.interventions.length !== 0;
    const list = clear(byId("interventions-list"));
    state.interventions.forEach((record) => {
      const item = el("li");
      const title = el("p", "card-title");
      title.appendChild(chip(String(record.kind || ""), record.status && record.status !== "open" ? "" : "warn"));
      title.appendChild(chip(String(record.status || ""), record.status === "open" ? "warn" : "ok"));
      item.appendChild(title);
      item.appendChild(el("p", "card-body", record.reason || ""));
      const meta = el("div", "card-meta");
      meta.appendChild(el("span", null, t("thJob") + ": " + shortId(record.job_id)));
      meta.appendChild(el("span", null, t("thTask") + ": " + shortId(record.task_id)));
      meta.appendChild(el("span", null, fmtTime(record.created_at)));
      if (record.operator) meta.appendChild(el("span", null, t("thOperator") + ": " + record.operator));
      if (record.note) meta.appendChild(el("span", null, t("thNote") + ": " + record.note));
      item.appendChild(meta);
      if (record.status === "open") {
        const actions = el("div", "card-actions");
        const acknowledge = el("button", null, t("acknowledge"));
        acknowledge.type = "button";
        acknowledge.addEventListener("click", () => decideIntervention(record, false));
        const resolve = el("button", null, t("resolve"));
        resolve.type = "button";
        resolve.addEventListener("click", () => decideIntervention(record, true));
        actions.appendChild(acknowledge);
        actions.appendChild(resolve);
        item.appendChild(actions);
      }
      list.appendChild(item);
    });
  };

  const decideIntervention = async (record, resolve) => {
    const answers = await promptDialog({ labelKey: "decideOperator", label2Key: "decideNote" });
    if (!answers) return;
    if (!answers.value) { setError("invalidRequest", t("decideOperator")); return; }
    setStatus("loading");
    try {
      await net.dispatch("autonomy.interventions.decide", {
        intervention_id: record.intervention_id,
        operator: answers.value,
        note: answers.value2 || "",
        resolve: !!resolve
      });
      clearStatus();
      await loadAutonomy();
    } catch (exc) {
      handleError(exc);
    }
  };

  const reconcile = async () => {
    const answers = await promptDialog({ labelKey: "confirmReconcile", noInput: true });
    if (!answers) return;
    setStatus("loading");
    let recoveries = [];
    try {
      recoveries = await net.dispatch("autonomy.reconcile", {});
      clearStatus();
    } catch (exc) {
      handleError(exc);
      return;
    }
    const block = byId("recoveries-block");
    const list = clear(byId("recoveries-list"));
    const items = Array.isArray(recoveries) ? recoveries : [];
    block.hidden = false;
    if (!items.length) list.appendChild(el("li", "hint", t("recoveriesEmpty")));
    items.forEach((recovery) => {
      const item = el("li");
      const title = el("p", "card-title", (recovery.job_id || "") + " · " + String(recovery.previous_status || "")
        + " → " + String(recovery.status || ""));
      item.appendChild(title);
      item.appendChild(el("p", "card-body", recovery.reason || ""));
      const actions = el("div", "card-actions");
      const requeue = el("button", null, t("requeue"));
      requeue.type = "button";
      requeue.addEventListener("click", async () => {
        setStatus("loading");
        try {
          await net.dispatch("autonomy.requeue", { job_id: recovery.job_id });
          clearStatus();
          await loadAutonomy();
        } catch (exc) {
          handleError(exc);
        }
      });
      actions.appendChild(requeue);
      item.appendChild(actions);
      list.appendChild(item);
    });
    await loadAutonomy();
  };

  // -------------------------------------------------------------- views ----
  const showView = (view) => {
    state.view = view;
    VIEWS.forEach((name) => { byId("view-" + name).hidden = name !== view; });
    document.querySelectorAll(".nav-btn").forEach((button) => {
      const active = button.dataset.view === view;
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    const loaders = {
      tasks: loadTasks, memory: loadMemories, research: loadResearch,
      tools: loadTools, system: loadSystem, autonomy: loadAutonomy
    };
    if (loaders[view]) loaders[view]().catch(handleError);
  };

  const wire = () => {
    byId("locale").addEventListener("click", () => {
      state.locale = state.locale === "en" ? "fa" : "en";
      store.set("amir.ui.locale", state.locale);
      renderText();
      renderSessions();
      if (state.session) renderMessages();
      if (state.tasks.length) renderTasks();
      if (state.memories.length) renderMemories();
      if (state.research.length) renderResearch();
      if (state.tools.length) renderTools();
      if (state.system) { renderSystem(); renderPosture(); }
      if (state.interventions.length) renderAutonomy();
    });
    document.querySelectorAll(".nav-btn").forEach((button) => {
      button.addEventListener("click", () => showView(button.dataset.view));
    });
    byId("new-session").addEventListener("click", async () => {
      setStatus("loading");
      try {
        const response = await net.ui({ route: "sessions.create" });
        clearStatus();
        await loadSessions();
        applySession(response.body);
      } catch (exc) {
        handleError(exc);
      }
    });
    byId("back-to-sessions").addEventListener("click", backToSessions);
    byId("rename-session").addEventListener("click", async () => {
      if (!state.session) return;
      const answers = await promptDialog({ labelKey: "renamePromptTitle", initial: state.session.title });
      if (!answers || !answers.value) return;
      setStatus("loading");
      try {
        const response = await net.ui({ route: "sessions.rename", session_id: state.session.session_id, title: answers.value });
        clearStatus();
        applySession(response.body);
        await loadSessions();
      } catch (exc) {
        handleError(exc);
      }
    });
    byId("archive-session").addEventListener("click", async () => {
      if (!state.session) return;
      const answers = await promptDialog({ labelKey: "confirmArchive", noInput: true });
      if (!answers) return;
      setStatus("loading");
      try {
        const response = await net.ui({ route: "sessions.archive", session_id: state.session.session_id });
        clearStatus();
        applySession(response.body);
        await loadSessions();
      } catch (exc) {
        handleError(exc);
      }
    });
    byId("reopen-session").addEventListener("click", async () => {
      if (!state.session) return;
      setStatus("loading");
      try {
        const response = await net.ui({ route: "sessions.reopen", session_id: state.session.session_id });
        clearStatus();
        applySession(response.body);
        await loadSessions();
      } catch (exc) {
        handleError(exc);
      }
    });
    byId("send").addEventListener("click", () => { send().catch(handleError); });
    byId("cancel-stream").addEventListener("click", () => stream.cancel());
    byId("composer-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        send().catch(handleError);
      }
      if (event.key === "Escape" && state.streaming) stream.cancel();
    });
    byId("tasks-refresh").addEventListener("click", () => loadTasks().catch(handleError));
    byId("task-detail-close").addEventListener("click", () => { byId("task-detail").hidden = true; });
    byId("memory-refresh").addEventListener("click", () => loadMemories().catch(handleError));
    byId("memory-kind").addEventListener("change", () => loadMemories().catch(handleError));
    byId("research-refresh").addEventListener("click", () => loadResearch().catch(handleError));
    byId("research-detail-close").addEventListener("click", () => { byId("research-detail").hidden = true; });
    byId("tools-refresh").addEventListener("click", () => loadTools().catch(handleError));
    byId("system-refresh").addEventListener("click", () => loadSystem().catch(handleError));
    byId("show-diagnostics").addEventListener("click", () => {
      const available = state.system && state.system.availability && state.system.availability.diagnostics;
      showSystemOutput(available ? "diagnostics" : null, "diagnosticsUnavailable");
    });
    byId("show-configuration").addEventListener("click", () => showSystemOutput("configuration", ""));
    byId("autonomy-refresh").addEventListener("click", () => loadAutonomy().catch(handleError));
    byId("reconcile-btn").addEventListener("click", () => reconcile().catch(handleError));
    byId("token-btn").addEventListener("click", openTokenDialog);
    byId("token-save").addEventListener("click", () => {
      state.token = byId("token-input").value.trim();
      closeTokenDialog();
      setStatus("tokenSaved");
    });
    byId("token-cancel").addEventListener("click", closeTokenDialog);
    byId("prompt-ok").addEventListener("click", () => closePrompt(true));
    byId("prompt-cancel").addEventListener("click", () => closePrompt(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        if (!byId("prompt-dialog").hidden) closePrompt(false);
        if (!byId("token-dialog").hidden) closeTokenDialog();
      }
    });
  };

  const init = () => {
    wire();
    const savedLocale = store.get("amir.ui.locale");
    if (savedLocale === "fa" || savedLocale === "en") state.locale = savedLocale;
    renderText();
    showView("chat");
    loadSessions().catch(handleError);
  };

  init();
})();
"""
