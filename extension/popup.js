const apiUrlInput = document.getElementById("apiUrl");
const tokenInput = document.getElementById("token");
const statusEl = document.getElementById("status");
const saveBtn = document.getElementById("saveBtn");
const captureBtn = document.getElementById("captureBtn");
const fillBtn = document.getElementById("fillBtn");
const confirmBtn = document.getElementById("confirmBtn");

let lastDraft = null;
let lastPlatform = "other";

function setStatus(msg) {
  statusEl.textContent = msg;
}

function detectPlatform(url) {
  const u = (url || "").toLowerCase();
  if (u.includes("linkedin.com")) return "linkedin";
  if (u.includes("x.com") || u.includes("twitter.com")) return "x";
  if (u.includes("wellfound.com")) return "wellfound";
  return "other";
}

async function getConfig() {
  const data = await chrome.storage.local.get(["apiUrl", "token"]);
  return {
    apiUrl: (data.apiUrl || "http://localhost:8001").replace(/\/$/, ""),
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
  if (!res.ok) {
    throw new Error(data.detail || res.statusText || "Request failed");
  }
  return data;
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id) throw new Error("No active tab found.");
  return tab;
}

(async () => {
  const cfg = await getConfig();
  apiUrlInput.value = cfg.apiUrl;
  tokenInput.value = cfg.token;
})();

saveBtn.addEventListener("click", async () => {
  try {
    await chrome.storage.local.set({
      apiUrl: apiUrlInput.value.trim() || "http://localhost:8000",
      token: tokenInput.value.trim(),
    });
    const res = await callApi("/api/extension/ping");
    setStatus(`Connected as ${res.user} (${res.app})`);
  } catch (err) {
    setStatus(`Error: ${err.message}`);
  }
});

captureBtn.addEventListener("click", async () => {
  try {
    const tab = await getActiveTab();
    const platform = detectPlatform(tab.url);
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        const selection = window.getSelection()?.toString().trim() || "";
        const h1 = document.querySelector("h1")?.innerText?.trim() || "";
        const bodyText = (document.body?.innerText || "").slice(0, 6000);
        return {
          title: document.title || "",
          h1,
          text: selection || bodyText,
        };
      },
    });
    const res = await callApi("/api/extension/capture", {
      method: "POST",
      body: {
        platform,
        url: tab.url || "",
        headline: result.h1 || result.title,
        post_text: result.text,
      },
    });
    setStatus(
      res.ok
        ? `Saved (${res.outcome}) lead #${res.lead_id}`
        : `Skipped: ${res.reason || "suppressed"}`
    );
  } catch (err) {
    setStatus(`Error: ${err.message}`);
  }
});

fillBtn.addEventListener("click", async () => {
  try {
    const tab = await getActiveTab();
    const platform = detectPlatform(tab.url);
    lastPlatform = platform;
    const pending = await callApi(
      `/api/extension/pending?platform=${encodeURIComponent(platform)}&url=${encodeURIComponent(tab.url || "")}`
    );
    if (!pending.ok || !pending.draft) {
      setStatus("No approved draft found for this page.");
      return;
    }
    await callApi("/api/extension/fill-log", {
      method: "POST",
      body: { platform, draft_id: pending.draft.id },
    });
    const text = pending.draft.body || "";
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      args: [text],
      func: (draftText) => {
        const el =
          document.activeElement &&
          (document.activeElement.tagName === "TEXTAREA" ||
            document.activeElement.tagName === "INPUT" ||
            document.activeElement.isContentEditable)
            ? document.activeElement
            : document.querySelector('textarea, [contenteditable="true"]');
        if (!el) return false;
        if (el.isContentEditable) {
          el.innerText = draftText;
        } else {
          el.value = draftText;
        }
        el.dispatchEvent(new Event("input", { bubbles: true }));
        return true;
      },
    });
    lastDraft = pending.draft;
    confirmBtn.disabled = false;
    setStatus(
      `Filled draft #${pending.draft.id} (${pending.draft.chars} chars).\nRead it, press Send yourself, then click Confirm Sent.`
    );
  } catch (err) {
    setStatus(`Error: ${err.message}`);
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
    setStatus(`Confirmed sent! (${res.used}/${res.cap} today on ${lastPlatform})`);
  } catch (err) {
    setStatus(`Error: ${err.message}`);
  }
});
