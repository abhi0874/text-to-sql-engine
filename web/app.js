"use strict";

const byId = (id) => document.getElementById(id);
const text = (id, value) => {
  byId(id).textContent = value;
};
let sessions = [];
let pending = 0;

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = String(value);
  if (className) node.className = className;
  return node;
}

function render(record) {
  const blocked = record.validation_outcome === "blocked";
  text("context-mode", record.context_mode === "full" ? "Full schema context" : "Pruned schema context");
  text("record-title", record.title);
  text("question", record.question);
  const state = byId("validation-state");
  state.textContent = blocked ? "Blocked by AST gate" : "Accepted by AST gate";
  state.className = "state " + (blocked ? "blocked" : "accepted");
  byId("tables").replaceChildren(...record.selected_tables.map((name) => element("span", name, "table-tag")));
  paintSQL(byId("candidate"), record.candidate_sql);
  paintSQL(
    byId("safe-sql"),
    record.final_safe_sql || "No safe SQL. Candidate rejected before analytical execution.",
  );
  byId("copy-safe").disabled = !record.final_safe_sql;
  text(
    "validation-detail",
    blocked
      ? record.violations.map((v) => v.code + " / " + v.category).join("; ")
      : "Accepted: the recorded candidate passed deterministic validation.",
  );
  text(
    "retry-detail",
    "Retries used: " + record.retry_count + ". Retry allowed: " + (record.retry_allowed ? "yes" : "no") + ".",
  );
  text("row-summary", record.row_count + " rows / " + (record.truncated ? "truncated" : "not truncated"));
  const container = byId("result-table");
  drawTable(container, record.columns, record.rows);
  text(
    "result-empty",
    blocked
      ? "Zero analytical executions in the recorded security case. Replay itself never executes SQL."
      : record.rows.length
        ? "Rows are stored presentation data, not a newly executed query."
        : "The recorded query returned no rows.",
  );
  text(
    "provenance",
    JSON.stringify(
      { provenance: record.provenance, model: record.model, prompt_version: record.prompt_version },
      null,
      2,
    ),
  );
  text("session-id", "Session: " + record.session_id);
  text(
    "record-hash",
    record.sha256
      ? "Recording SHA-256: " + record.sha256
      : "Integrity: validated against the recording bundle index.",
  );
}

async function selectSession(id, remember = true) {
  if (!sessions.some((item) => item.session_id === id)) return;
  const request = ++pending;
  byId("record").setAttribute("aria-busy", "true");
  text("load-status", "Loading selected recording…");
  byId("reload").hidden = true;
  try {
    const record = await readJSON("/v1/demo/sessions/" + encodeURIComponent(id));
    if (request !== pending) return;
    render(record);
    for (const button of byId("sessions").querySelectorAll("button"))
      button.setAttribute("aria-pressed", String(button.dataset.session === id));
    const url = new URL(location.href);
    url.searchParams.set("session", id);
    if (remember) history.replaceState(null, "", url);
    text("load-status", "Recording loaded. No live execution.");
  } catch (_) {
    if (request !== pending) return;
    text("load-status", "Unable to load this local recording. Reload to try again.");
    byId("reload").hidden = false;
  } finally {
    if (request === pending) byId("record").setAttribute("aria-busy", "false");
  }
}

async function load() {
  text("load-status", "Loading the local recording index…");
  byId("reload").hidden = true;
  try {
    const data = await readJSON("/v1/demo/sessions");
    sessions = data.sessions;
    byId("sessions").replaceChildren();
    for (const item of sessions) {
      const button = element("button", item.title, "session-button");
      button.type = "button";
      button.dataset.session = item.session_id;
      button.setAttribute("aria-pressed", "false");
      const label =
        item.session_id === "security-block"
          ? "Security rejection"
          : item.context_mode === "full" || item.session_id === "full-success"
            ? "Full-schema success"
            : "Pruned success";
      button.append(element("span", "Replay · " + label));
      button.addEventListener("click", () => selectSession(item.session_id));
      byId("sessions").append(button);
    }
    text("bundle-hash", "Bundle SHA-256: " + data.bundle_sha256);
    if (!sessions.length) {
      text("load-status", "No indexed recordings are available.");
      byId("record").setAttribute("aria-busy", "false");
      return;
    }
    const requested = new URL(location.href).searchParams.get("session");
    await selectSession(
      sessions.some((s) => s.session_id === requested) ? requested : sessions[0].session_id,
      false,
    );
  } catch (_) {
    text("load-status", "The local recording index is unavailable. Reload to try again.");
    byId("reload").hidden = false;
    byId("record").setAttribute("aria-busy", "false");
  }
}
byId("reload").addEventListener("click", load);
load();

function drawTable(container, columns, rows) {
  container.replaceChildren();
  if (columns.length) {
    const table = element("table");
    const head = element("thead");
    const header = element("tr");
    for (const name of columns) {
      const cell = element("th", name);
      cell.scope = "col";
      header.append(cell);
    }
    head.append(header);
    const body = element("tbody");
    for (const row of rows) {
      const line = element("tr");
      for (const value of row)
        line.append(
          element("td", value === null ? "NULL" : typeof value === "object" ? JSON.stringify(value) : value),
        );
      body.append(line);
    }
    table.append(head, body);
    container.append(table);
  }
}

function paintSQL(container, sql) {
  container.replaceChildren();
  const lines = sql.split("\n");
  for (const [index, line] of lines.entries()) {
    const node = element("span", undefined, "sql-line");
    node.dataset.line = String(index + 1);
    const tokens = line.split(
      /('(?:''|[^'])*'|"(?:""|[^"])*"|\b(?:SELECT|FROM|WHERE|JOIN|LEFT|INNER|CROSS|ON|AS|GROUP|BY|ORDER|ASC|DESC|COUNT|LIMIT|CASE|WHEN|THEN|ELSE|END|AND|OR|WITH|SUM|NULL|DISTINCT)\b)/gi,
    );
    for (const [position, token] of tokens.entries()) {
      const kind = position % 2 ? (/^['"]/.test(token) ? "str" : "kw") : "";
      node.append(element("span", token, kind));
    }
    if (index < lines.length - 1) node.append(element("span", "\n"));
    container.append(node);
  }
}
