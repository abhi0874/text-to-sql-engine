"use strict";
const liveConfig = window.TEXT2SQL_ONLINE;
let challenge = "";
let widget;
const liveStatus = document.getElementById("live-status");
const submitLive = document.getElementById("submit-live");
const resultLive = document.getElementById("live-result");
document.getElementById("open-live").addEventListener("click", () => {
  const panel = document.getElementById("live-panel");
  panel.hidden = !panel.hidden;
  document.getElementById("open-live").setAttribute("aria-expanded", String(!panel.hidden));
  if (panel.hidden) return;
  if (!liveConfig.api_base || !liveConfig.turnstile_site_key) {
    liveStatus.textContent = "Live AI is disabled pending free-account and deployment verification. Recorded examples remain available.";
    return;
  }
  if (document.getElementById("turnstile-script")) return;
  const script = document.createElement("script");
  script.id = "turnstile-script";
  script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
  script.onload = () => { widget = window.turnstile.render("#challenge", {
    sitekey: liveConfig.turnstile_site_key, action: "query",
    callback: token => { challenge = token; submitLive.disabled = false; },
    "expired-callback": () => { challenge = ""; submitLive.disabled = true; },
    "error-callback": () => { challenge = ""; submitLive.disabled = true; liveStatus.textContent = "Verification unavailable. Recorded mode still works."; }
  }); };
  script.onerror = () => { script.remove(); liveStatus.textContent = "Verification could not load. Recorded mode still works."; };
  document.head.append(script);
});
document.getElementById("live-form").addEventListener("submit", async event => {
  event.preventDefault();
  const access = document.getElementById("live-access").value;
  if (!challenge || !document.getElementById("live-consent").checked || access.length < 32) return;
  submitLive.disabled = true; resultLive.textContent = "";
  liveStatus.textContent = "Waiting for the free backend. Waking it can take about a minute. This submission is not retried automatically.";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 120000);
  try {
    const response = await fetch(liveConfig.api_base + "/v1/query", {
      method: "POST", credentials: "omit", headers: {"Content-Type": "application/json", "Authorization": "Bearer " + access},
      body: JSON.stringify({question: document.getElementById("live-question").value, turnstile_token: challenge}), signal: controller.signal
    });
    const data = await response.json();
    const messages = {
      live_disabled: "Live mode is disabled.", private_access_required: "Private access is required. Contact the project owner through your existing private channel.", busy: "Another visitor is using live generation. Try later.",
      daily_budget_exhausted: "The shared daily AI budget is exhausted.", submission_limit: "Today's submission allowance is exhausted.",
      verification_failed: "Verification failed. Complete a new challenge.", verification_reused: "This verification token has already been used.",
      security_rejected: "The mandatory SQL gate rejected the generated query. It was not executed.",
      provider_failed: "The AI provider or outbound budget is unavailable. No paid fallback is used.",
      dependency_unavailable: "The free backend or database is unavailable or waking. Recorded mode remains available.",
      retry_exhausted: "The bounded correction limit was reached.", generation_failed: "The model did not return usable SQL.",
      execution_failed: "The query could not be safely completed; cost or timeout limits may apply."
    };
    if (!response.ok) { liveStatus.textContent = messages[data.code] || "Live request rejected or temporarily unavailable."; return; }
    liveStatus.textContent = "Live response — full-schema context, Gemini. Historical Qwen accuracy does not establish Gemini accuracy.";
    resultLive.textContent = JSON.stringify({candidate_sql: data.candidate_sql, safe_sql: data.safe_sql, validation: data.validation, retries_used: data.retries_used, columns: data.columns, rows: data.rows, truncated: data.truncated}, null, 2);
  } catch (_) { liveStatus.textContent = "The backend may be asleep or unavailable. A timed-out submission may still consume allowance. Recorded examples remain available."; }
  finally { clearTimeout(timer); challenge = ""; document.getElementById("live-access").value = ""; if (window.turnstile && widget !== undefined) window.turnstile.reset(widget); }
});
