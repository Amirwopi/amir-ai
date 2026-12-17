"""Dependency-free browser shell for the local UI transport."""

from __future__ import annotations

BROWSER_HTML = """<!doctype html>
<html lang="en" dir="ltr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Amir AI</title>
  <link rel="stylesheet" href="/app.css">
</head>
<body>
  <main id="app" data-state="actual-state-only">
    <header class="topbar">
      <h1 data-i18n="title">Amir AI</h1>
      <button id="locale" type="button" aria-label="Switch language">فارسی</button>
    </header>
    <p id="status" class="status" role="status" aria-live="polite"></p>
    <section id="session-list-view" aria-labelledby="sessions-heading">
      <div class="section-heading">
        <h2 id="sessions-heading" data-i18n="sessions">Sessions</h2>
        <button id="new-session" type="button" data-i18n="newSession">New session</button>
      </div>
      <p id="empty" class="empty" data-i18n="empty">No sessions returned.</p>
      <ul id="sessions" aria-live="polite"></ul>
    </section>
    <section id="session-detail" aria-labelledby="session-title" hidden>
      <div class="section-heading">
        <h2 id="session-title"></h2>
        <button id="back-to-sessions" type="button" data-i18n="back">Back to sessions</button>
      </div>
      <ol id="messages" aria-live="polite"></ol>
      <p id="no-messages" class="empty" data-i18n="noMessages">No messages returned.</p>
    </section>
  </main>
  <script src="/app.js" defer></script>
</body>
</html>
"""

BROWSER_CSS = """:root { color-scheme: dark; font-family: system-ui, sans-serif; }
body { margin: 0; background: #10131a; color: #eef2ff; }
main { max-width: 760px; margin: 0 auto; padding: 2rem 1rem; }
.topbar, .section-heading {
  align-items: center; display: flex; justify-content: space-between; gap: 1rem;
}
button {
  border: 1px solid #53607a; border-radius: .5rem; background: #20283a;
  color: inherit; cursor: pointer; padding: .55rem .8rem;
}
button:hover { background: #2b3750; }
ul { list-style: none; margin: 1rem 0 0; padding: 0; }
li { border: 1px solid #303a50; border-radius: .6rem; margin: .6rem 0; padding: .8rem; }
li button { border: 0; padding: 0; text-align: start; width: 100%; }
.empty, .status { color: #aeb8cc; }
.status:empty { min-height: 1.4rem; }
[dir="rtl"] { text-align: right; }
"""

BROWSER_JS = r"""(() => {
  const state = { locale: "en", sessions: [] };
  const labels = {
    en: {
      title: "Amir AI", sessions: "Sessions", newSession: "New session",
      empty: "No sessions returned.", back: "Back to sessions",
      noMessages: "No messages returned.", loading: "Loading…",
      requestFailed: "The local session request failed."
    },
    fa: {
      title: "امیر ای‌آی", sessions: "جلسه‌ها", newSession: "جلسه جدید",
      empty: "جلسه‌ای دریافت نشد.", back: "بازگشت به جلسه‌ها",
      noMessages: "پیامی دریافت نشد.", loading: "در حال بارگذاری…",
      requestFailed: "درخواست جلسه محلی ناموفق بود."
    }
  };
  const byId = (id) => document.getElementById(id);
  const renderText = () => {
    const lang = labels[state.locale];
    document.documentElement.lang = state.locale;
    document.documentElement.dir = state.locale === "fa" ? "rtl" : "ltr";
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      node.textContent = lang[node.dataset.i18n];
    });
    byId("locale").textContent = state.locale === "en" ? "فارسی" : "English";
    byId("status").textContent = state.statusKey ? lang[state.statusKey] : "";
  };
  const setStatus = (key) => {
    state.statusKey = key;
    renderText();
  };
  const renderSessions = () => {
    const list = byId("sessions");
    list.replaceChildren();
    byId("session-list-view").hidden = false;
    byId("session-detail").hidden = true;
    byId("empty").hidden = state.sessions.length !== 0;
    state.sessions.forEach((session) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${session.title} (${session.messages.length})`;
      button.addEventListener("click", () => renderMessages(session));
      item.appendChild(button);
      list.appendChild(item);
    });
  };
  const renderMessages = (session) => {
    const list = byId("messages");
    list.replaceChildren();
    byId("session-list-view").hidden = true;
    byId("session-detail").hidden = false;
    byId("session-title").textContent = session.title;
    byId("no-messages").hidden = session.messages.length !== 0;
    session.messages.forEach((message) => {
      const item = document.createElement("li");
      item.textContent = `${message.role}: ${message.content}`;
      list.appendChild(item);
    });
  };
  const loadSessions = async () => {
    setStatus("loading");
    const response = await fetch("/v1/ui", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ route: "sessions.list" })
    });
    if (!response.ok) throw new Error("session request failed");
    const payload = await response.json();
    state.sessions = payload.body;
    state.statusKey = "";
    renderText();
    renderSessions();
  };
  byId("locale").addEventListener("click", () => {
    state.locale = state.locale === "en" ? "fa" : "en";
    renderText();
  });
  byId("back-to-sessions").addEventListener("click", renderSessions);
  byId("new-session").addEventListener("click", async () => {
    setStatus("loading");
    const response = await fetch("/v1/ui", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ route: "sessions.create" })
    });
    if (response.ok) await loadSessions();
    else setStatus("requestFailed");
  });
  renderText();
  loadSessions().catch(() => {
    byId("empty").hidden = false;
    setStatus("requestFailed");
  });
})();
"""
