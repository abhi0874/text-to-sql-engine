"use strict";
const liveConfig = window.TEXT2SQL_ONLINE;
let challenge = "";
let widget;
let submitting = false;
const liveStatus = document.getElementById("live-status");
const submitLive = document.getElementById("submit-live");
const resultLive = document.getElementById("live-result");
const livePanel = document.getElementById("live-panel");
const recordedToggle = document.getElementById("choose-recorded");
function chooseMode(live) {
  livePanel.hidden = !live;
  document.getElementById("recorded-pane").hidden = live;
  document.getElementById("open-live").setAttribute("aria-expanded", String(live));
  recordedToggle.setAttribute("aria-pressed", String(!live));
  document.getElementById("operating-mode").textContent = live ? "Restricted Live AI" : "Recorded mode";
  if (!live) {
    document.getElementById("live-access").value = "";
    return;
  }
  const configured = Boolean(liveConfig.api_base && liveConfig.turnstile_site_key);
  document.getElementById("live-form").hidden = !configured;
  if (!configured) {
    liveStatus.textContent = "Live AI is disabled in this export. Recorded examples remain available.";
    return;
  }
  if (document.getElementById("turnstile-script")) return;
  liveStatus.textContent = "Complete the verification to submit a live question.";
  const script = document.createElement("script");
  script.id = "turnstile-script";
  script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
  script.onload = () => {
    widget = window.turnstile.render("#challenge", {
      sitekey: liveConfig.turnstile_site_key,
      action: "query",
      size: document.getElementById("challenge").clientWidth < 300 ? "compact" : "normal",
      callback: (token) => {
        challenge = token;
        submitLive.disabled = false;
      },
      "expired-callback": () => {
        challenge = "";
        submitLive.disabled = true;
      },
      "error-callback": () => {
        challenge = "";
        submitLive.disabled = true;
        liveStatus.textContent = "Verification unavailable. Recorded mode still works.";
      },
    });
  };
  script.onerror = () => {
    script.remove();
    liveStatus.textContent = "Verification could not load. Recorded mode still works.";
  };
  document.head.append(script);
}
recordedToggle.addEventListener("click", () => chooseMode(false));
document.getElementById("open-live").addEventListener("click", () => chooseMode(livePanel.hidden));
document.getElementById("live-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const access = document.getElementById("live-access").value;
  if (
    submitting ||
    livePanel.hidden ||
    !challenge ||
    !document.getElementById("live-consent").checked ||
    access.length < 32
  )
    return;
  submitting = true;
  submitLive.disabled = true;
  resultLive.textContent = "";
  document.getElementById("live-output").hidden = true;
  document.getElementById("live-form").setAttribute("aria-busy", "true");
  liveStatus.textContent =
    "Waiting for the free backend. Waking it can take about a minute. This submission is not retried automatically.";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 120000);
  try {
    const response = await fetch(liveConfig.api_base + "/v1/query", {
      method: "POST",
      credentials: "omit",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + access },
      body: JSON.stringify({
        question: document.getElementById("live-question").value,
        turnstile_token: challenge,
      }),
      signal: controller.signal,
    });
    const data = await response.json();
    const messages = {
      live_disabled: "Live mode is disabled.",
      private_access_required:
        "Private access is required. Contact the project owner through your existing private channel.",
      busy: "Another visitor is using live generation. Try later.",
      daily_budget_exhausted: "The shared daily AI budget is exhausted.",
      submission_limit: "Today's submission allowance is exhausted.",
      verification_failed: "Verification failed. Complete a new challenge.",
      verification_reused: "This verification token has already been used.",
      security_rejected: "The mandatory SQL gate rejected the generated query. It was not executed.",
      provider_failed: "The AI provider or outbound budget is unavailable. No paid fallback is used.",
      dependency_unavailable:
        "The free backend or database is unavailable or waking. Recorded mode remains available.",
      retry_exhausted: "The bounded correction limit was reached.",
      generation_failed: "The model did not return usable SQL.",
      response_too_large: "The query result exceeded the response size limit.",
      execution_failed: "The query could not be safely completed; cost or timeout limits may apply.",
    };
    if (!response.ok) {
      liveStatus.textContent = messages[data.code] || "Live request rejected or temporarily unavailable.";
      return;
    }
    liveStatus.textContent =
      "Live response — full-schema context, Gemini. Historical Qwen accuracy does not establish Gemini accuracy.";
    paintSQL(document.getElementById("live-candidate"), data.candidate_sql || "");
    paintSQL(document.getElementById("live-safe"), data.safe_sql || "");
    drawTable(document.getElementById("live-rows"), data.columns || [], data.rows || []);
    document.getElementById("live-summary").textContent =
      data.rows.length +
      " rows · " +
      (data.truncated ? "Truncated" : "Not truncated") +
      " · Retries used: " +
      data.retries_used;
    document.getElementById("live-validation").textContent = data.validation.accepted
      ? "Accepted by the deterministic AST gate."
      : JSON.stringify(data.validation.violations);
    document.getElementById("live-output").hidden = false;
    document
      .getElementById("live-tables")
      .replaceChildren(...(data.retrieved_tables || []).map((name) => element("span", name, "table-tag")));
    const last = data.attempts?.at(-1);
    const metadata = [
      last?.model,
      last?.prompt_version,
      Number.isFinite(data.estimated_cost) ? "Estimated plan cost " + data.estimated_cost : "",
    ];
    document.getElementById("live-metadata").textContent = metadata.filter(Boolean).join(" · ");
    resultLive.textContent = JSON.stringify(data, null, 2);
  } catch (_) {
    liveStatus.textContent =
      "The backend may be asleep or unavailable. A timed-out submission may still consume allowance. Recorded examples remain available.";
  } finally {
    submitting = false;
    document.getElementById("live-form").setAttribute("aria-busy", "false");
    clearTimeout(timer);
    challenge = "";
    document.getElementById("live-access").value = "";
    if (window.turnstile && widget !== undefined) window.turnstile.reset(widget);
  }
});
