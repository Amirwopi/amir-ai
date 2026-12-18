"""Dashboard HTML shell for the local UI transport (Phase 11)."""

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
      <div class="brand">
        <h1 data-i18n="title">Amir AI</h1>
        <span id="conn" class="conn" role="status" data-i18n="connChecking">…</span>
      </div>
      <div class="topbar-actions">
        <button id="token-btn" type="button" data-i18n="tokenButton">Access token</button>
        <button id="locale" type="button" aria-label="Switch language">فارسی</button>
      </div>
    </header>
    <nav id="nav" class="nav" aria-label="Primary">
      <button type="button" class="nav-btn" data-view="chat" data-i18n="navChat">Chat</button>
      <button type="button" class="nav-btn" data-view="tasks" data-i18n="navTasks">Tasks</button>
      <button type="button" class="nav-btn" data-view="memory" data-i18n="navMemory">Memory</button>
      <button type="button" class="nav-btn" data-view="research" data-i18n="navResearch">Research</button>
      <button type="button" class="nav-btn" data-view="tools" data-i18n="navTools">Tools</button>
      <button type="button" class="nav-btn" data-view="system" data-i18n="navSystem">System</button>
      <button type="button" class="nav-btn" data-view="autonomy" data-i18n="navAutonomy">Autonomy</button>
    </nav>
    <p id="status" class="status" role="status" aria-live="polite"></p>

    <div id="token-dialog" class="dialog-overlay" hidden>
      <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="token-label">
        <label id="token-label" for="token-input" data-i18n="tokenLabel">Access token</label>
        <input id="token-input" type="password" autocomplete="off">
        <p class="hint" data-i18n="tokenHint"></p>
        <div class="dialog-actions">
          <button id="token-save" type="button" data-i18n="tokenSave">Save</button>
          <button id="token-cancel" type="button" data-i18n="cancel">Cancel</button>
        </div>
      </div>
    </div>

    <div id="prompt-dialog" class="dialog-overlay" hidden>
      <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="prompt-label">
        <label id="prompt-label" for="prompt-input"></label>
        <input id="prompt-input" type="text">
        <label id="prompt-label2" for="prompt-input2" hidden></label>
        <textarea id="prompt-input2" rows="3" hidden></textarea>
        <div class="dialog-actions">
          <button id="prompt-ok" type="button" data-i18n="confirm">Confirm</button>
          <button id="prompt-cancel" type="button" data-i18n="cancel">Cancel</button>
        </div>
      </div>
    </div>

    <section id="view-chat" class="view" aria-label="Chat workspace">
      <div class="chat-layout" id="chat-layout">
        <aside id="session-list-view" class="pane" aria-labelledby="sessions-heading">
          <div class="section-heading">
            <h2 id="sessions-heading" data-i18n="sessions">Sessions</h2>
            <button id="new-session" type="button" data-i18n="newSession">New session</button>
          </div>
          <p id="empty" class="empty" data-i18n="empty">No sessions returned.</p>
          <ul id="sessions" aria-live="polite"></ul>
        </aside>
        <section id="session-detail" class="pane" aria-labelledby="session-title" hidden>
          <div class="section-heading">
            <button id="back-to-sessions" type="button" class="icon-btn" data-i18n="back">Back</button>
            <h2 id="session-title" class="grow"></h2>
            <div class="session-actions">
              <button id="rename-session" type="button" data-i18n="rename">Rename</button>
              <button id="archive-session" type="button" data-i18n="archive">Archive</button>
              <button id="reopen-session" type="button" data-i18n="reopen" hidden>Reopen</button>
            </div>
          </div>
          <ol id="messages" class="messages" aria-live="polite"></ol>
          <p id="no-messages" class="empty" data-i18n="noMessages">No messages returned.</p>
          <div class="composer">
            <div class="composer-row">
              <label class="field-label" for="task-id" data-i18n="taskLink">Task ID (optional)</label>
              <input id="task-id" type="text" maxlength="256" autocomplete="off">
            </div>
            <label class="visually-hidden" for="composer-input" data-i18n="composerLabel">Message</label>
            <textarea id="composer-input" rows="3" data-i18n-placeholder="composerPlaceholder"></textarea>
            <div class="composer-actions">
              <span id="stream-state" class="hint" role="status" aria-live="polite"></span>
              <button id="send" type="button" data-i18n="send">Send</button>
              <button id="cancel-stream" type="button" data-i18n="cancelStream" hidden>Cancel stream</button>
            </div>
          </div>
        </section>
      </div>
    </section>

    <section id="view-tasks" class="view" hidden aria-labelledby="tasks-title">
      <div class="section-heading">
        <h2 id="tasks-title" data-i18n="tasksTitle">Tasks</h2>
        <button id="tasks-refresh" type="button" data-i18n="refresh">Refresh</button>
      </div>
      <p id="tasks-empty" class="empty" data-i18n="tasksEmpty">No tasks returned.</p>
      <div class="table-wrap">
        <table id="tasks-table" hidden>
          <thead>
            <tr>
              <th data-i18n="thTask">Task</th>
              <th data-i18n="thObjective">Objective</th>
              <th data-i18n="thStatus">Status</th>
              <th data-i18n="thCreated">Created</th>
              <th data-i18n="thUpdated">Updated</th>
              <th data-i18n="thSession">Session</th>
            </tr>
          </thead>
          <tbody id="tasks-body"></tbody>
        </table>
      </div>
      <div id="task-detail" class="detail" hidden>
        <div class="section-heading">
          <h3 id="task-detail-title" class="grow"></h3>
          <button id="task-detail-close" type="button" data-i18n="close">Close</button>
        </div>
        <dl id="task-detail-fields" class="fields"></dl>
        <h4 data-i18n="taskHistory">History</h4>
        <ul id="task-history" class="history"></ul>
      </div>
    </section>

    <section id="view-memory" class="view" hidden aria-labelledby="memory-title">
      <div class="section-heading">
        <h2 id="memory-title" data-i18n="memoryTitle">Memory</h2>
        <div class="controls">
          <label class="field-label" for="memory-kind" data-i18n="kindFilter">Kind</label>
          <select id="memory-kind">
            <option value="" data-i18n="kindAll">All</option>
            <option value="working">working</option>
            <option value="episodic">episodic</option>
            <option value="fact">fact</option>
            <option value="procedural">procedural</option>
          </select>
          <button id="memory-refresh" type="button" data-i18n="refresh">Refresh</button>
        </div>
      </div>
      <p class="hint" data-i18n="memoryPrivacyNote"></p>
      <p id="memory-empty" class="empty" data-i18n="memoryEmpty">No memory records returned.</p>
      <ul id="memory-list" class="cards"></ul>
    </section>

    <section id="view-research" class="view" hidden aria-labelledby="research-title">
      <div class="section-heading">
        <h2 id="research-title" data-i18n="researchTitle">Research</h2>
        <button id="research-refresh" type="button" data-i18n="refresh">Refresh</button>
      </div>
      <p id="research-empty" class="empty" data-i18n="researchEmpty">No research objectives returned.</p>
      <ul id="research-list" class="cards"></ul>
      <div id="research-detail" class="detail" hidden>
        <div class="section-heading">
          <h3 id="research-detail-title" class="grow"></h3>
          <button id="research-detail-close" type="button" data-i18n="close">Close</button>
        </div>
        <h4 data-i18n="sourcesTitle">Sources</h4>
        <div class="table-wrap">
          <table id="sources-table">
            <thead>
              <tr>
                <th data-i18n="thTitle">Title</th>
                <th data-i18n="thTrust">Trust</th>
                <th data-i18n="thContentTrust">Content</th>
                <th data-i18n="thRetrieved">Retrieved</th>
                <th data-i18n="thBytes">Bytes</th>
              </tr>
            </thead>
            <tbody id="sources-body"></tbody>
          </table>
        </div>
        <h4 data-i18n="evidenceTitle">Evidence</h4>
        <ul id="evidence-list" class="cards"></ul>
        <h4 data-i18n="citationsTitle">Citations</h4>
        <ul id="citation-list" class="history"></ul>
        <h4 data-i18n="runsTitle">Runs</h4>
        <ul id="run-list" class="history"></ul>
      </div>
    </section>

    <section id="view-tools" class="view" hidden aria-labelledby="tools-title">
      <div class="section-heading">
        <h2 id="tools-title" data-i18n="toolsTitle">Tools and permissions</h2>
        <button id="tools-refresh" type="button" data-i18n="refresh">Refresh</button>
      </div>
      <p id="tools-empty" class="empty" data-i18n="toolsEmpty">No tools returned.</p>
      <div class="table-wrap">
        <table id="tools-table" hidden>
          <thead>
            <tr>
              <th data-i18n="thName">Name</th>
              <th data-i18n="thVersion">Version</th>
              <th data-i18n="thDescription">Description</th>
              <th data-i18n="thRisk">Risk</th>
              <th data-i18n="thPermissions">Permissions</th>
              <th data-i18n="thApproval">Approval</th>
              <th data-i18n="thTimeout">Timeout (ms)</th>
            </tr>
          </thead>
          <tbody id="tools-body"></tbody>
        </table>
      </div>
      <div id="permission-posture" class="detail" hidden>
        <h3 data-i18n="postureTitle">Enforced permission posture</h3>
        <dl id="posture-fields" class="fields"></dl>
        <ul id="posture-labels" class="history"></ul>
      </div>
    </section>

    <section id="view-system" class="view" hidden aria-labelledby="system-title">
      <div class="section-heading">
        <h2 id="system-title" data-i18n="systemTitle">System</h2>
        <div class="controls">
          <button id="system-refresh" type="button" data-i18n="refresh">Refresh</button>
          <button id="show-diagnostics" type="button" data-i18n="showDiagnostics">Diagnostics</button>
          <button id="show-configuration" type="button" data-i18n="showConfiguration">Configuration</button>
        </div>
      </div>
      <dl id="system-fields" class="fields"></dl>
      <h4 data-i18n="sysAvailability">Subsystem availability</h4>
      <ul id="availability-list" class="chips-list"></ul>
      <h4 data-i18n="sysModels">Active models</h4>
      <ul id="models-list" class="history"></ul>
      <pre id="system-output" class="code-output" hidden></pre>
    </section>

    <section id="view-autonomy" class="view" hidden aria-labelledby="autonomy-title">
      <div class="section-heading">
        <h2 id="autonomy-title" data-i18n="autonomyTitle">Autonomy and interventions</h2>
        <div class="controls">
          <button id="autonomy-refresh" type="button" data-i18n="refresh">Refresh</button>
          <button id="reconcile-btn" type="button" data-i18n="reconcile">Reconcile after restart</button>
        </div>
      </div>
      <h4 data-i18n="queueTitle">Autonomy queue</h4>
      <p id="queue-unavailable" class="empty" data-i18n="queueUnavailable" hidden></p>
      <ul id="queue-summary" class="chips-list"></ul>
      <div id="recoveries-block" hidden>
        <h4 data-i18n="recoveriesTitle">Reconciliation-required recoveries</h4>
        <ul id="recoveries-list" class="cards"></ul>
      </div>
      <h4 data-i18n="interventionsTitle">Operator interventions</h4>
      <p id="interventions-unavailable" class="empty" data-i18n="interventionsUnavailable" hidden></p>
      <p id="interventions-empty" class="empty" data-i18n="interventionsEmpty">No interventions recorded.</p>
      <ul id="interventions-list" class="cards"></ul>
    </section>
  </main>
  <script src="/app.js" defer></script>
</body>
</html>
"""
