// TrustCheckout Browser Scan — popup logic.
//
// Auth: the access JWT lives in the HttpOnly `tc_access` cookie on
// the API origin. HttpOnly cookies are NOT visible to page
// JavaScript, but the extension's `cookies` API can read them, so
// the popup reads the cookie and sends it as a Bearer token. The
// token is kept in a plain variable (memory only, gone when the
// popup closes) — it is never written to storage, never logged,
// and never shown anywhere.
//
// If there is no cookie, the popup shows a login form: POST
// /auth/login with credentials included, so the Set-Cookie lands
// on the API origin, then the cookie is read the same way.
//
// Fetches from an extension page to a host listed in
// host_permissions are CORS-exempt, so no chrome-extension://
// origin has to be added to the backend's CORS list.

const DEFAULT_API_BASE = 'https://trustcheckout-api.onrender.com';
const DEFAULT_APP_BASE = 'https://trust-checkout.vercel.app';
// Batch 26.6: the localhost defaults used before 26.5. loadSettings()
// migrates a stored value that is exactly one of these to the deployed
// defaults above; any other stored value is the user's own choice.
const OLD_DEFAULT_API_BASE = 'http://localhost:8000';
const OLD_DEFAULT_APP_BASE = 'http://localhost:5173';
const MAX_HTML_BYTES = 5 * 1024 * 1024;
// Decoded PNG bytes; must match the backend cap
// (MAX_BROWSER_SCAN_SCREENSHOT_BYTES). Oversize captures are
// dropped client-side — the scan still runs, just without a
// screenshot — so the server never sees an oversize body.
const MAX_SCREENSHOT_BYTES = 2 * 1024 * 1024;
const SCREENSHOT_PREFIX = 'data:image/png;base64,';

const $ = (id) => document.getElementById(id);

const apiBaseInput = $('api-base');
const appBaseInput = $('app-base');
const tabUrlEl = $('tab-url');
const tabTitleEl = $('tab-title');
const loginBox = $('login-box');
const scanBox = $('scan-box');
const orgSelect = $('org-select');
const websiteSelect = $('website-select');
const scanBtn = $('scan-btn');
const loginBtn = $('login-btn');
const errorEl = $('error');
const resultEl = $('result');
const resultTitleEl = $('result-title');
const resultListEl = $('result-list');
const resultNoteEl = $('result-note');
const openAppBtn = $('open-app-btn');

// In-memory only: never stored, never logged.
let accessToken = null;
let lastScanWebsiteId = null;
// Org id -> websites of that org, loaded for ALL orgs when the
// popup opens (see loadOrgs). The popup must know every org's
// websites up front so it can auto-match the current tab to the
// right org + website instead of always picking the first org
// (which, since the backend sorts orgs by created_at desc, is
// the newest org — often one with no website yet).
let orgWebsitesCache = new Map();
let currentTabHost = null;

function hostOf(rawUrl) {
  // Compare hosts only: a registered website URL may carry a
  // path (e.g. https://www.cafetranquang.com/cua-hang) and the
  // tab URL has its own path, so only the host can match.
  // `www.` is stripped on both sides.
  try {
    return new URL(rawUrl).hostname.toLowerCase().replace(/^www\./, '');
  } catch (_e) {
    return null;
  }
}

function apiBase() {
  return apiBaseInput.value.trim().replace(/\/+$/, '') || DEFAULT_API_BASE;
}

function appBase() {
  return appBaseInput.value.trim().replace(/\/+$/, '') || DEFAULT_APP_BASE;
}

function showError(message) {
  errorEl.textContent = message;
  errorEl.style.display = 'block';
}

function clearError() {
  errorEl.textContent = '';
  errorEl.style.display = 'none';
}

function hideResult() {
  resultEl.style.display = 'none';
}

function normalizeBase(value) {
  return (value || '').trim().replace(/\/+$/, '');
}

async function loadSettings() {
  // Batch 26.6: one-time migration. Installs that saved the old localhost
  // defaults (26.5 changed the code defaults, but stored values win) get
  // moved to the deployed demo URLs automatically. A value the user typed
  // themselves — anything other than the old localhost defaults — is left
  // alone, so a deliberate local-dev setup is never overwritten.
  const stored = await chrome.storage.local.get(['apiBase', 'appBase']);
  let migrated = false;
  if (stored.apiBase && normalizeBase(stored.apiBase) === OLD_DEFAULT_API_BASE) {
    stored.apiBase = DEFAULT_API_BASE;
    migrated = true;
  }
  if (stored.appBase && normalizeBase(stored.appBase) === OLD_DEFAULT_APP_BASE) {
    stored.appBase = DEFAULT_APP_BASE;
    migrated = true;
  }
  if (stored.apiBase) apiBaseInput.value = stored.apiBase;
  if (stored.appBase) appBaseInput.value = stored.appBase;
  if (migrated) await saveSettings();
}

async function saveSettings() {
  await chrome.storage.local.set({
    apiBase: normalizeBase(apiBaseInput.value) || DEFAULT_API_BASE,
    appBase: normalizeBase(appBaseInput.value) || DEFAULT_APP_BASE,
  });
}

async function readTokenFromCookie() {
  // chrome.cookies.get can read HttpOnly cookies on a host the
  // extension has host permission for.
  const cookie = await chrome.cookies.get({ url: apiBase(), name: 'tc_access' });
  return cookie ? cookie.value : null;
}

async function apiFetch(path, { method = 'GET', body = null, token = null } = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(`${apiBase()}/api/v1${path}`, {
    method,
    headers,
    body: body === null ? null : JSON.stringify(body),
  });
  let data = null;
  try {
    data = await response.json();
  } catch (_e) {
    // Non-JSON error body (e.g. a proxy page): keep data null and
    // fall back to the HTTP status below.
  }
  if (!response.ok) {
    const detail = data && (data.detail || (data.error && data.error.message));
    const message =
      typeof detail === 'string' ? detail : `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return data;
}

async function loadOrgs({ preserve = null } = {}) {
  accessToken = await readTokenFromCookie();
  if (!accessToken) {
    loginBox.hidden = false;
    scanBox.hidden = true;
    return false;
  }
  loginBox.hidden = true;
  // Fresh tab host on every load: the tab may have changed since
  // the popup was last opened (or since login / base-URL change).
  const tab = await getCurrentTab();
  currentTabHost = tab && tab.url ? hostOf(tab.url) : null;
  const page = await apiFetch('/organizations', { token: accessToken });
  const orgs = page.items || [];
  orgSelect.innerHTML = '';
  for (const org of orgs) {
    const option = document.createElement('option');
    option.value = org.id;
    option.textContent = org.name;
    orgSelect.appendChild(option);
  }
  if (orgs.length === 0) {
    throw new Error('No organization yet — create one in the app first.');
  }
  scanBox.hidden = false;
  // Load websites for ALL orgs in parallel, so selection can be
  // decided from the full picture. One org failing must not
  // block the others.
  orgWebsitesCache = new Map();
  await Promise.all(
    orgs.map(async (org) => {
      try {
        const sites = await apiFetch(`/organizations/${org.id}/websites`, {
          token: accessToken,
        });
        orgWebsitesCache.set(org.id, sites.items || []);
      } catch (_e) {
        orgWebsitesCache.set(org.id, []);
      }
    }),
  );
  selectOrgAndWebsite(orgs, preserve);
  return true;
}

// Pick the org + website to show. Priority:
// 1. The caller's preserved selection (refresh button), if that
//    org and website still exist.
// 2. The org whose website's host matches the current tab.
// 3. The first org that has any website, and its first website.
// 4. No org has a website: keep the first org selected and say
//    so — naming the org, so the message cannot be mistaken for
//    "the account has no website at all".
function selectOrgAndWebsite(orgs, preserve) {
  clearError();
  if (preserve) {
    const sites = orgWebsitesCache.get(preserve.orgId) || [];
    if (orgs.some((o) => o.id === preserve.orgId) && sites.some((s) => s.id === preserve.websiteId)) {
      orgSelect.value = preserve.orgId;
      fillWebsiteSelect(preserve.orgId, preserve.websiteId);
      return;
    }
  }
  if (currentTabHost) {
    for (const org of orgs) {
      const sites = orgWebsitesCache.get(org.id) || [];
      const match = sites.find((site) => hostOf(site.url) === currentTabHost);
      if (match) {
        orgSelect.value = org.id;
        fillWebsiteSelect(org.id, match.id);
        return;
      }
    }
  }
  for (const org of orgs) {
    const sites = orgWebsitesCache.get(org.id) || [];
    if (sites.length > 0) {
      orgSelect.value = org.id;
      fillWebsiteSelect(org.id, sites[0].id);
      return;
    }
  }
  // No org has any website.
  orgSelect.value = orgs[0].id;
  fillWebsiteSelect(orgs[0].id, null);
  showError(
    `Organization "${orgs[0].name}" has no website yet — register one in the app first.`,
  );
}

function fillWebsiteSelect(orgId, selectedWebsiteId) {
  const websites = orgWebsitesCache.get(orgId) || [];
  websiteSelect.innerHTML = '';
  for (const site of websites) {
    const option = document.createElement('option');
    option.value = site.id;
    option.textContent = `${site.name} — ${site.url}`;
    websiteSelect.appendChild(option);
  }
  if (selectedWebsiteId && websites.some((s) => s.id === selectedWebsiteId)) {
    websiteSelect.value = selectedWebsiteId;
  }
  scanBtn.disabled = websites.length === 0;
}

async function loadWebsites() {
  const orgId = orgSelect.value;
  if (!orgId) return;
  // Prefer the cache loaded by loadOrgs; fall back to a direct
  // fetch if this org was never cached (e.g. created elsewhere
  // after the popup opened and picked up by a refresh that
  // failed midway — loadOrgs itself always refills the cache).
  if (!orgWebsitesCache.has(orgId)) {
    const page = await apiFetch(`/organizations/${orgId}/websites`, { token: accessToken });
    orgWebsitesCache.set(orgId, page.items || []);
  }
  fillWebsiteSelect(orgId, null);
  const websites = orgWebsitesCache.get(orgId) || [];
  if (websites.length === 0) {
    const orgName = orgSelect.options[orgSelect.selectedIndex]?.textContent || '';
    showError(
      `Organization "${orgName}" has no website yet — register one in the app first.`,
    );
  }
}

async function refreshData() {
  // Reload orgs + websites without closing the popup. Keep the
  // previous selection when it is still valid; otherwise the
  // auto-match / first-org-with-websites logic in
  // selectOrgAndWebsite decides again.
  const refreshBtn = $('refresh-btn');
  refreshBtn.disabled = true;
  clearError();
  hideResult();
  try {
    await loadOrgs({
      preserve:
        orgSelect.value && websiteSelect.value
          ? { orgId: orgSelect.value, websiteId: websiteSelect.value }
          : null,
    });
  } catch (err) {
    showError(err instanceof Error ? err.message : String(err));
  } finally {
    refreshBtn.disabled = false;
  }
}

async function getCurrentTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function getTabHtml(tab) {
  // The content script is declared in the manifest, but a tab that
  // was already open when the extension was loaded has no listener
  // yet — inject it on demand and retry once.
  try {
    return await chrome.tabs.sendMessage(tab.id, { type: 'TC_GET_HTML' });
  } catch (_first) {
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['content.js'] });
    return chrome.tabs.sendMessage(tab.id, { type: 'TC_GET_HTML' });
  }
}

async function captureScreenshot(tab) {
  // Best-effort: a failed capture must never block the scan.
  // chrome.tabs.captureVisibleTab needs the activeTab permission
  // (already declared in the manifest) or host permission
  // (already declared); the call runs from the popup on the Scan
  // click — a user gesture, so the grant is live. It captures
  // the VISIBLE viewport only, never the full page. The window
  // id is passed explicitly so the capture targets the tab the
  // HTML was just read from, not the popup's own window.
  try {
    const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: 'png' });
    if (typeof dataUrl !== 'string' || !dataUrl.startsWith(SCREENSHOT_PREFIX)) {
      return null;
    }
    const approxBytes = Math.floor((dataUrl.length - SCREENSHOT_PREFIX.length) * 3 / 4);
    if (approxBytes > MAX_SCREENSHOT_BYTES) return null;
    return dataUrl;
  } catch (_e) {
    return null;
  }
}

async function doLogin() {
  clearError();
  hideResult();
  const email = $('email').value.trim();
  const password = $('password').value;
  if (!email || !password) {
    showError('Enter your email and password.');
    return;
  }
  loginBtn.disabled = true;
  try {
    await saveSettings();
    // credentials: 'include' so the Set-Cookie from the response
    // lands on the API origin. The extension fetch itself is
    // CORS-exempt (host_permissions), so no backend change is
    // needed for this call.
    const response = await fetch(`${apiBase()}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ email, password }),
    });
    if (!response.ok) {
      let message = `Login failed (${response.status})`;
      try {
        const data = await response.json();
        const detail = data.detail || (data.error && data.error.message);
        if (typeof detail === 'string') message = detail;
      } catch (_e) {
        // Keep the status-based message.
      }
      throw new Error(message);
    }
    await loadOrgs();
  } catch (err) {
    showError(err instanceof Error ? err.message : String(err));
  } finally {
    loginBtn.disabled = false;
  }
}

async function doScan() {
  clearError();
  hideResult();
  scanBtn.disabled = true;
  scanBtn.textContent = 'Scanning…';
  try {
    await saveSettings();
    const tab = await getCurrentTab();
    if (!tab || !tab.url || !tab.url.startsWith('http')) {
      throw new Error('This tab cannot be scanned — open a normal web page (http/https) first.');
    }
    const { html, title, url } = await getTabHtml(tab);
    if (!html || new Blob([html]).size > MAX_HTML_BYTES) {
      throw new Error('This page is too large to scan (limit 5 MB of HTML).');
    }
    // Screenshot is evidence, not the scan: capture failure or an
    // oversize capture leaves `screenshot` null and the scan runs
    // exactly as before.
    const screenshot = await captureScreenshot(tab);
    const orgId = orgSelect.value;
    const websiteId = websiteSelect.value;
    if (!orgId || !websiteId) {
      throw new Error('Pick an organization and a website first.');
    }
    lastScanWebsiteId = websiteId;
    const body = await apiFetch(
      `/organizations/${orgId}/websites/${websiteId}/browser-scans`,
      {
        method: 'POST',
        body: { url, html, title: title || undefined, screenshot: screenshot || undefined },
        token: accessToken,
      },
    );
    const findings = body.findings || [];
    resultTitleEl.textContent =
      findings.length === 0
        ? 'No dark pattern found on this page.'
        : `${findings.length} dark-pattern finding${findings.length > 1 ? 's' : ''} on this page:`;
    resultListEl.innerHTML = '';
    for (const finding of findings) {
      const li = document.createElement('li');
      const rule = document.createElement('span');
      rule.className = 'rule';
      rule.textContent = `${finding.rule_id} · ${finding.severity} · ${finding.confidence}%`;
      li.textContent = `${finding.title || finding.rule_id} — `;
      li.appendChild(rule);
      resultListEl.appendChild(li);
    }
    resultNoteEl.textContent =
      'Source: Browser — this scan used no audit quota. Findings are also listed on the Findings page in the app.';
    resultEl.style.display = 'block';
  } catch (err) {
    if (err && err.status === 401) {
      // Session expired: show the login form again.
      accessToken = null;
      loginBox.hidden = false;
      scanBox.hidden = true;
      showError('Your session expired — please log in again.');
    } else {
      showError(err instanceof Error ? err.message : String(err));
    }
  } finally {
    scanBtn.disabled = false;
    scanBtn.textContent = 'Scan this page';
  }
}

async function init() {
  await loadSettings();
  const tab = await getCurrentTab();
  if (tab && tab.url) {
    tabUrlEl.textContent = tab.url;
    tabTitleEl.textContent = tab.title || '';
  } else {
    tabUrlEl.textContent = 'No active tab.';
  }
  try {
    await loadOrgs();
  } catch (err) {
    // Unreachable API or expired session: keep the popup usable
    // and show the reason instead of a blank box.
    if (err instanceof TypeError) {
      showError(`Cannot reach the API at ${apiBase()} — is the backend running?`);
    } else if (err && err.status === 401) {
      loginBox.hidden = false;
      scanBox.hidden = true;
    } else {
      showError(err instanceof Error ? err.message : String(err));
    }
  }
}

apiBaseInput.addEventListener('change', async () => {
  await saveSettings();
  clearError();
  hideResult();
  try {
    await loadOrgs();
  } catch (err) {
    showError(err instanceof Error ? err.message : String(err));
  }
});
appBaseInput.addEventListener('change', () => void saveSettings());
orgSelect.addEventListener('change', async () => {
  clearError();
  try {
    await loadWebsites();
  } catch (err) {
    showError(err instanceof Error ? err.message : String(err));
  }
});
loginBtn.addEventListener('click', () => void doLogin());
scanBtn.addEventListener('click', () => void doScan());
$('refresh-btn').addEventListener('click', () => void refreshData());
$('password').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') void doLogin();
});
openAppBtn.addEventListener('click', () => {
  void chrome.tabs.create({ url: `${appBase()}/app/findings` });
});

void init();
