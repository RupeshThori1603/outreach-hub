/* OutreachHub popup — assisted manual mode.
 *
 * Rules this file must never break:
 *  - it only touches pages YOU opened (activeTab),
 *  - it never clicks Send, never navigates, never scrapes behind a login,
 *  - every fill passes the server's 20s human-pace gate and daily cap first.
 */
"use strict";

const HAS_CHROME = typeof chrome !== "undefined" && !!(chrome.storage && chrome.scripting);

const apiUrlInput = document.getElementById("apiUrl");
const tokenInput = document.getElementById("token");
const saveBtn = document.getElementById("saveBtn");
const captureBtn = document.getElementById("captureBtn");
const fillBtn = document.getElementById("fillBtn");
const confirmBtn = document.getElementById("confirmBtn");
const warnBtn = document.getElementById("warnBtn");
const logEl = document.getElementById("log");
const connDot = document.getElementById("connDot");
const connHint = document.getElementById("connHint");
const platformBadge = document.getElementById("platformBadge");
const capValue = document.getElementById("capValue");
const paceValue = document.getElementById("paceValue");
const pausedBox = document.getElementById("pausedBox");

let lastDraft = null;
let lastPlatform = "other";
let statusTimer = null;

function log(msg) {
  logEl.textContent = msg;
}

function detectPlatform(url) {
  let host = "";
  try {
    host = new URL(url || "").hostname.toLowerCase();
  } catch {
    host = (url || "").toLowerCase();
  }
  if (host.endsWith("linkedin.com")) return "linkedin";
  if (host.endsWith("x.com") || host.endsWith("twitter.com")) return "x";
  if (host.endsWith("wellfound.com")) return "wellfound";
  return "other";
}

async function getConfig() {
  const data = await chrome.storage.local.get(["apiUrl", "token"]);
  return {
    apiUrl: (data.apiUrl || "http://localhost:8000").replace(/\/$/, ""),
    token: data.token || "",
  };
}

async function callApi(path, options = {}) {
  const { apiUrl, token } = await getConfig();
  if (!token) throw new Error("Paste your API token from Settings first.");
  const res = await fetch(`${apiUrl}${path}`, {
    method: options.method || (options.body ? "POST" : "GET"),
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || res.statusText || "Request failed");
  return data;
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id) throw new Error("No active tab found.");
  return tab;
}

/* ------------------------------------------------------------------ status */

function renderStatus(st) {
  platformBadge.textContent = st.platform;
  capValue.textContent = `${st.used} / ${st.cap} used today`;

  if (st.paused_until) {
    pausedBox.style.display = "block";
    pausedBox.textContent = `Paused on ${st.platform} until ${new Date(
      st.paused_until
    ).toLocaleString()}. Take a break and halve the cap.`;
  } else {
    pausedBox.style.display = "none";
  }

  if (st.seconds_until_next_fill > 0) {
    paceValue.textContent = `wait ${st.seconds_until_next_fill}s`;
    paceValue.classList.remove("ready");
  } else if (st.paused_until) {
    paceValue.textContent = "paused";
    paceValue.classList.remove("ready");
  } else {
    paceValue.textContent = "ready";
    paceValue.classList.add("ready");
  }
}

async function refreshStatus() {
  if (!lastPlatform) return;
  try {
    const st = await callApi(
      `/api/extension/status?platform=${encodeURIComponent(lastPlatform)}`
    );
    renderStatus(st);
  } catch (err) {
    capValue.textContent = "— / —";
    if (err.message && err.message.indexOf("token") > -1) return;
  }
}

function startStatusPolling() {
  if (statusTimer) clearInterval(statusTimer);
  refreshStatus();
  statusTimer = setInterval(refreshStatus, 1000);
}

/* ------------------------------------------------------------- page access */

/** Runs in the page: best-effort, platform-aware, visible text only. */
function captureInPage() {
  const pick = (sel) => {
    const el = document.querySelector(sel);
    return el ? (el.innerText || el.textContent || "").trim() : "";
  };
  const host = location.hostname.toLowerCase();
  const out = { name: "", headline: "", company: "", post_text: "" };

  if (host.endsWith("linkedin.com")) {
    out.name = pick("h1.text-heading-xlarge") || pick(".pv-text-details__left-panel h1");
    out.headline =
      pick(".text-body-medium.break-words") ||
      pick(".pv-text-details__left-panel .text-body-medium");
    out.company =
      pick(".pv-experience-section__company-name") ||
      pick(".entity-result__primary-subtitle") ||
      pick("[data-testid='education-company']");
    out.post_text =
      pick(".update-components-text") ||
      pick(".feed-shared-text") ||
      pick("article") ||
      pick(".msg-form__contenteditable");
  } else if (host.endsWith("x.com") || host.endsWith("twitter.com")) {
    out.name = pick('[data-testid="User-Name"]');
    out.headline = pick('[data-testid="UserDescription"]');
    out.post_text = pick('[data-testid="tweetText"]') || pick("article");
  } else if (host.endsWith("wellfound.com")) {
    out.name = pick("h1");
    out.headline = pick("h1") || pick('[class*="job-title"]');
    out.company = pick('[class*="company-name"]') || pick('[data-testid="company-name"]');
    out.post_text = pick('[class*="job-description"]') || pick("main") || pick("article");
  }

  const selection = window.getSelection ? window.getSelection().toString().trim() : "";
  if (selection) out.post_text = selection;
  if (!out.post_text) out.post_text = (document.body && document.body.innerText || "").slice(0, 6000);
  if (!out.headline) out.headline = document.title || "";
  return out;
}

/** Runs in the page: insert text at the caret, never click Send. */
function fillInPage(text) {
  const editable = (el) =>
    !!el &&
    (el.tagName === "TEXTAREA" || el.tagName === "INPUT" || el.isContentEditable === true);

  let el = editable(document.activeElement) ? document.activeElement : null;
  if (!el) {
    const selectors = [
      ".msg-form__contenteditable",
      ".ql-editor[contenteditable='true']",
      "textarea[name='message']",
      "textarea[placeholder*='message' i]",
      "textarea",
      "[contenteditable='true']",
    ];
    for (const sel of selectors) {
      const node = document.querySelector(sel);
      if (node) {
        el = node;
        break;
      }
    }
  }
  if (!el) {
    return {
      ok: false,
      reason: "No message box found. Click into the message field first, then Fill again.",
    };
  }

  el.focus();
  if (el.isContentEditable) {
    // execCommand keeps the framework's own input handling in the loop.
    let handled = false;
    try {
      handled = document.execCommand("insertText", false, text);
    } catch {
      handled = false;
    }
    if (!handled) el.innerText = (el.innerText || "") + text;
  } else {
    const proto =
      el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    const next = (el.value ? `${el.value}\n` : "") + text;
    if (setter) setter.call(el, next);
    else el.value = next;
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  return { ok: true, chars: text.length };
}

/* ---------------------------------------------------------------- actions */

async function init() {
  if (!HAS_CHROME) {
    connHint.textContent =
      "Open this popup from the browser toolbar (extension APIs are unavailable on a plain tab).";
    return;
  }
  const cfg = await getConfig();
  apiUrlInput.value = cfg.apiUrl;
  tokenInput.value = cfg.token;
  if (cfg.token) await testConnection();
}

async function testConnection() {
  try {
    const res = await callApi("/api/extension/ping");
    connDot.className = "dot on";
    connHint.textContent = `Connected as ${res.user} (${res.app}).`;
    startStatusPolling();
    return true;
  } catch (err) {
    connDot.className = "dot off";
    connHint.textContent = `Not connected: ${err.message}`;
    return false;
  }
}

saveBtn.addEventListener("click", async () => {
  await chrome.storage.local.set({
    apiUrl: apiUrlInput.value.trim() || "http://localhost:8000",
    token: tokenInput.value.trim(),
  });
  await testConnection();
});

captureBtn.addEventListener("click", async () => {
  try {
    const tab = await getActiveTab();
    lastPlatform = detectPlatform(tab.url);
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: captureInPage,
    });
    const res = await callApi("/api/extension/capture", {
      method: "POST",
      body: {
        platform: lastPlatform,
        url: tab.url || "",
        name: result.name || "",
        headline: result.headline || "",
        company: result.company || "",
        post_text: result.post_text || "",
      },
    });
    log(
      res.ok
        ? `Saved (${res.outcome}) lead #${res.lead_id} from ${lastPlatform}.`
        : `Skipped: ${res.reason || "suppressed"}`
    );
    await refreshStatus();
  } catch (err) {
    log(`Error: ${err.message}`);
  }
});

fillBtn.addEventListener("click", async () => {
  try {
    const tab = await getActiveTab();
    lastPlatform = detectPlatform(tab.url);
    platformBadge.textContent = lastPlatform;

    const pending = await callApi(
      `/api/extension/pending?platform=${encodeURIComponent(lastPlatform)}&url=${encodeURIComponent(
        tab.url || ""
      )}`
    );
    if (!pending.ok || !pending.draft) {
      log("No approved draft found for this page. Approve one in the Review Queue first.");
      return;
    }

    // Human-pace gate: the server rejects before anything is written to the page.
    await callApi("/api/extension/fill-log", {
      method: "POST",
      body: { platform: lastPlatform, draft_id: pending.draft.id },
    });

    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      args: [pending.draft.body || ""],
      func: fillInPage,
    });
    if (!result || !result.ok) {
      log(`Not filled: ${result ? result.reason : "could not reach the page."}`);
      return;
    }

    lastDraft = pending.draft;
    confirmBtn.disabled = false;
    log(
      `Filled draft #${pending.draft.id} (${pending.draft.chars} chars) into ${lastPlatform}.\n` +
        "Read it over, press Send yourself, then click Confirm Sent."
    );
    await refreshStatus();
  } catch (err) {
    log(`Error: ${err.message}`);
    await refreshStatus();
  }
});

confirmBtn.addEventListener("click", async () => {
  if (!lastDraft) return;
  try {
    const res = await callApi("/api/extension/confirm", {
      method: "POST",
      body: {
        platform: lastPlatform,
        draft_id: lastDraft.id,
        lead_id: lastDraft.lead_id,
      },
    });
    confirmBtn.disabled = true;
    lastDraft = null;
    log(`Confirmed sent by you. ${res.used}/${res.cap} today on ${lastPlatform}.`);
    await refreshStatus();
  } catch (err) {
    log(`Error: ${err.message}`);
  }
});

warnBtn.addEventListener("click", async () => {
  try {
    const tab = await getActiveTab();
    const platform = detectPlatform(tab.url);
    const stop = window.confirm(
      `Pause ${platform} for 24 hours? Use this when you saw a captcha or a restriction notice.`
    );
    if (!stop) return;
    const res = await callApi("/api/extension/warning", {
      method: "POST",
      body: { platform, kind: "captcha" },
    });
    log(`${platform} paused until ${new Date(res.paused_until).toLocaleString()}.`);
    await refreshStatus();
  } catch (err) {
    log(`Error: ${err.message}`);
  }
});

init();
