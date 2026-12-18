"""Dashboard stylesheet for the local UI transport (Phase 11)."""

from __future__ import annotations

BROWSER_CSS = """:root {
  color-scheme: dark;
  --bg: #10131a; --bg-raised: #171c26; --bg-input: #1d2432; --bg-inset: #0c0f15;
  --border: #303a50; --border-strong: #53607a;
  --text: #eef2ff; --text-muted: #aeb8cc;
  --accent: #6ea8ff; --accent-strong: #3b82f6;
  --ok: #34d399; --warn: #fbbf24; --error: #f87171;
  font-family: system-ui, sans-serif;
}
* { box-sizing: border-box; }
html, body { margin: 0; }
body { background: var(--bg); color: var(--text); font-size: 15px; line-height: 1.5; }
#app { max-width: 1180px; margin: 0 auto; padding: 1rem 1rem 3rem; }
h1 { font-size: 1.3rem; margin: 0; }
h2, h3, h4 { margin: .2rem 0 .6rem; font-size: 1.05rem; }
h4 { font-size: .92rem; color: var(--text-muted); }
.topbar { align-items: center; display: flex; flex-wrap: wrap; gap: 1rem; justify-content: space-between; }
.brand { align-items: baseline; display: flex; gap: .75rem; }
.topbar-actions { display: flex; gap: .5rem; }
.conn { border: 1px solid var(--border); border-radius: 999px; color: var(--text-muted);
  font-size: .78rem; padding: .1rem .6rem; }
.conn.offline { border-color: var(--error); color: var(--error); }
.nav { display: flex; flex-wrap: wrap; gap: .4rem; margin: .9rem 0 .3rem; }
.nav-btn.active { background: var(--accent-strong); border-color: var(--accent); color: #fff; }
button { background: var(--bg-input); border: 1px solid var(--border-strong); border-radius: .5rem;
  color: inherit; cursor: pointer; font: inherit; padding: .5rem .8rem; }
button:hover { background: #2b3750; }
button:disabled { cursor: not-allowed; opacity: .5; }
button:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible,
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.icon-btn { padding: .35rem .6rem; }
.status { color: var(--text-muted); margin: .2rem 0 .7rem; min-height: 1.4rem; }
.status.error { color: var(--error); }
.view[hidden] { display: none; }
.section-heading { align-items: center; display: flex; flex-wrap: wrap; gap: .6rem;
  justify-content: space-between; margin-bottom: .6rem; }
.section-heading h2, .section-heading h3 { margin: 0; }
.grow { flex: 1 1 auto; overflow-wrap: anywhere; }
.controls { align-items: center; display: flex; flex-wrap: wrap; gap: .5rem; }
.pane { background: var(--bg-raised); border: 1px solid var(--border); border-radius: .75rem; padding: .9rem; }
.empty, .hint { color: var(--text-muted); }
.hint { font-size: .85rem; }
.visually-hidden { clip: rect(0 0 0 0); clip-path: inset(50%); height: 1px; overflow: hidden;
  position: absolute; white-space: nowrap; width: 1px; }

.chat-layout { align-items: start; display: grid; gap: 1rem; grid-template-columns: 300px minmax(0, 1fr); }
#sessions, .cards { list-style: none; margin: .4rem 0 0; padding: 0; }
#sessions li, .cards li { background: var(--bg-input); border: 1px solid var(--border);
  border-radius: .6rem; margin: .5rem 0; padding: .6rem .7rem; }
.session-btn { border: 0; padding: 0; text-align: start; width: 100%; }
.session-meta { color: var(--text-muted); font-size: .78rem; margin-top: .2rem; }
.messages { display: flex; flex-direction: column; list-style: none; margin: 0;
  max-height: 46vh; overflow-y: auto; padding: 0; }
.msg { background: var(--bg-input); border: 1px solid var(--border); border-radius: .6rem;
  margin: .45rem 0; padding: .55rem .8rem; }
.msg-user { border-inline-start: 3px solid var(--accent-strong); }
.msg-assistant { border-inline-start: 3px solid var(--ok); }
.msg-system { border-inline-start: 3px solid var(--border-strong); }
.msg.streaming { opacity: .8; }
.msg-meta { color: var(--text-muted); display: flex; flex-wrap: wrap; font-size: .75rem; gap: .5rem;
  margin-bottom: .25rem; }
.msg-content { overflow-wrap: anywhere; white-space: pre-wrap; }
.msg-content pre { background: var(--bg-inset); border: 1px solid var(--border); border-radius: .5rem;
  direction: ltr; margin: .4rem 0; overflow-x: auto; padding: .6rem; text-align: start;
  white-space: pre; }
.msg-note { color: var(--error); font-size: .8rem; margin-top: .3rem; }
.composer { border-top: 1px solid var(--border); display: flex; flex-direction: column; gap: .5rem;
  margin-top: .8rem; padding-top: .8rem; }
.composer-row { align-items: center; display: flex; gap: .5rem; }
.composer-row input { flex: 1 1 auto; }
textarea, input, select { background: var(--bg-input); border: 1px solid var(--border-strong);
  border-radius: .5rem; color: inherit; font: inherit; padding: .5rem .6rem; }
textarea { resize: vertical; width: 100%; }
.composer-actions { align-items: center; display: flex; flex-wrap: wrap; gap: .5rem;
  justify-content: flex-end; }

.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; font-size: .88rem; width: 100%; }
th, td { border: 1px solid var(--border); padding: .45rem .6rem; text-align: start;
  vertical-align: top; }
th { background: var(--bg-input); color: var(--text-muted); font-weight: 600; }
td.clickable { cursor: pointer; }
tr:hover td.clickable { background: #222b3f; }
.detail { background: var(--bg-raised); border: 1px solid var(--border); border-radius: .75rem;
  margin-top: 1rem; padding: .9rem; }
.fields { display: grid; gap: .3rem 1.2rem; grid-template-columns: max-content minmax(0, 1fr);
  margin: 0; }
.fields dt { color: var(--text-muted); font-weight: 600; }
.fields dd { margin: 0; overflow-wrap: anywhere; }
.history { list-style: disc; margin: .3rem 0 0; padding-inline-start: 1.4rem; }
.history li { margin: .25rem 0; overflow-wrap: anywhere; }
.chips-list { display: flex; flex-wrap: wrap; gap: .4rem; list-style: none; margin: .3rem 0 0; padding: 0; }
.chip { background: var(--bg-input); border: 1px solid var(--border-strong); border-radius: 999px;
  font-size: .76rem; padding: .05rem .55rem; white-space: nowrap; }
.chip-ok { border-color: var(--ok); color: var(--ok); }
.chip-warn { border-color: var(--warn); color: var(--warn); }
.chip-error { border-color: var(--error); color: var(--error); }
.chip-active { border-color: var(--accent); color: var(--accent); }
.card-title { font-weight: 600; margin: 0 0 .3rem; overflow-wrap: anywhere; }
.card-body { overflow-wrap: anywhere; white-space: pre-wrap; }
.card-meta { color: var(--text-muted); display: flex; flex-wrap: wrap; font-size: .76rem;
  gap: .4rem; margin-top: .4rem; }
.card-actions { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .5rem; }
.code-output { background: var(--bg-inset); border: 1px solid var(--border); border-radius: .5rem;
  direction: ltr; max-height: 40vh; overflow: auto; padding: .7rem; text-align: start;
  white-space: pre-wrap; }

.dialog-overlay { align-items: center; background: rgba(6, 8, 12, .72); display: flex;
  inset: 0; justify-content: center; padding: 1rem; position: fixed; z-index: 10; }
.dialog-overlay[hidden] { display: none; }
.dialog { background: var(--bg-raised); border: 1px solid var(--border-strong);
  border-radius: .75rem; display: flex; flex-direction: column; gap: .6rem; max-width: 30rem;
  padding: 1rem; width: 100%; }
.dialog label { color: var(--text-muted); font-size: .85rem; }
.dialog-actions { display: flex; gap: .5rem; justify-content: flex-end; }

@media (max-width: 820px) {
  .chat-layout { grid-template-columns: 1fr; }
  .chat-layout.has-detail #session-list-view { display: none; }
  .fields { grid-template-columns: 1fr; }
  .fields dt { margin-top: .3rem; }
}
[dir="rtl"] .session-btn { text-align: right; }
[dir="rtl"] td, [dir="rtl"] th { text-align: right; }
"""
