import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'
import type {
  ActivityLogEntry,
  AdminActionLogEntry,
  AdminCustomerDetail,
  AdminHealth,
  AdminOrganization,
  AdminOverview,
  AdminPaymentOrder,
  AdminPlan,
  AdminSubscription,
  AdminUser,
  AuditJob,
  AuditReport,
  BrowserScanListItem,
  BrowserScanReport,
  BrowserScanResult,
  ChatReply,
  ProcessComparisonResult,
  Dataset,
  DetectionRun,
  Entitlements,
  EventRow,
  Finding,
  FunnelResponse,
  ImportJob,
  Member,
  ModuleStatus,
  NotificationList,
  OrgSettings,
  Organization,
  Overview,
  Page,
  PaymentOrder,
  PaymentProvider,
  Plan,
  ProcessAlertsEvaluateResult,
  ProcessPremiumOverview,
  ProcessRemediationResult,
  ProcessStepConfig,
  PublicTopic,
  Recommendation,
  RecommendationCleanupResult,
  RecommendationDeleteResult,
  Report,
  RiskAssessment,
  SessionRow,
  Subscription,
  TrackingKeyCreated,
  User,
  Website,
} from './types'

export const API_URL =
  import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

/** Absolute URL for a relative API path (e.g. a screenshot URL
 * returned as `/api/v1/...`). Plain <img>/<a> navigation: the
 * auth cookies are HttpOnly (SameSite=None; Secure in prod, Lax
 * in dev — batch #26.2), so a top-level navigation carries them,
 * same pattern as `evidenceFileUrl` (batch #8). */
export const apiUrl = (path: string) => `${API_URL}${path}`

/** Single axios instance for the whole app (cookies = JWT HttpOnly).
 * 15s timeout: without one, a hung request hangs forever on the
 * skeleton (React Query only retries after a failure, and a request
 * that never settles never fails) — seen 2026-12-05 as pages that
 * stayed blank until a manual reload. */
export const api = axios.create({
  baseURL: `${API_URL}/api/v1`,
  withCredentials: true,
  timeout: 15_000,
  headers: { 'Content-Type': 'application/json' },
})

/** Silent token refresh (batch #8, 2026-12-06). The access JWT
 * (HttpOnly cookie `tc_access`) lasts 15 minutes; the backend
 * already rotates a 30-day refresh token via POST /auth/refresh,
 * but nothing ever called it — every session silently died after
 * 15 minutes with 401 "Authentication required" and the only
 * recovery was a manual re-login. This interceptor fixes that:
 * on a 401 it refreshes once and retries the original request
 * once, invisibly to the user.
 *
 * Rules: concurrent 401s share one in-flight refresh (no refresh
 * storm); the auth endpoints themselves are never intercepted
 * (a failing login/refresh must stay a plain 401, never loop);
 * exactly one retry per request; a failed refresh rejects, so
 * the app treats the user as logged out exactly as before. */
const AUTH_ENDPOINTS = [
  '/auth/login',
  '/auth/register',
  '/auth/refresh',
  '/auth/google',
  '/auth/verify-email',
]

function isAuthEndpoint(url: string | undefined): boolean {
  if (!url) return false
  const path = url.split('?')[0]
  return AUTH_ENDPOINTS.some((p) => path === p || path.endsWith(p))
}

type RetryableConfig = InternalAxiosRequestConfig & {
  _retried?: boolean
  _skipAuthRefresh?: boolean
}

/* Batch 26.84 — Render's free instance can take far longer than
 * the normal 15s request timeout to wake up. Auth calls therefore
 * wait up to 60s, and a refresh that fails only because the
 * server is waking / unreachable (no response, timeout, or a
 * gateway 502/503/504) is retried with backoff instead of
 * treating the user as logged out. A real 401 from the refresh
 * endpoint (invalid/expired/revoked token) is never retried. */
export const AUTH_TIMEOUT_MS = 60_000
const AUTH_REFRESHED_AT_KEY = 'tc-auth-refreshed-at'

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export function isTransientApiError(err: unknown): boolean {
  if (err instanceof ApiError) {
    return err.status === 0 || [502, 503, 504].includes(err.status)
  }
  if (err instanceof AxiosError) {
    return !err.response || [502, 503, 504].includes(err.response.status)
  }
  return false
}

export function apiErrorStatus(err: unknown): number {
  if (err instanceof ApiError) return err.status
  if (err instanceof AxiosError) return err.response?.status ?? 0
  return 0
}

function markAuthRefreshed() {
  try {
    localStorage.setItem(AUTH_REFRESHED_AT_KEY, String(Date.now()))
  } catch {
    /* storage unavailable — refresh still works per tab */
  }
}

function lastAuthRefreshAt(): number {
  try {
    return Number(localStorage.getItem(AUTH_REFRESHED_AT_KEY) ?? 0) || 0
  } catch {
    return 0
  }
}

async function postRefreshWithRetry(): Promise<void> {
  let lastError: unknown
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      await api.post('/auth/refresh', undefined, { timeout: AUTH_TIMEOUT_MS })
      markAuthRefreshed()
      return
    } catch (err) {
      lastError = err
      if (!isTransientApiError(err) || attempt === 2) throw err
      await delay(attempt === 0 ? 1_000 : 3_000)
    }
  }
  throw lastError
}

async function refreshUnderLock(mode: 'recover' | 'proactive'): Promise<void> {
  const run = async () => {
    if (mode === 'proactive' && Date.now() - lastAuthRefreshAt() < 10 * 60_000) {
      return
    }
    if (mode === 'recover') {
      /* Another tab may have rotated the refresh token while this
       * tab waited for the lock; the shared cookie is then already
       * fresh, so rotating again would needlessly revoke it. If
       * /auth/me succeeds, there is nothing left to refresh. The
       * skip flag prevents this probe from recursing into the
       * interceptor that is waiting on this very refresh. */
      const probeMe = async () => {
        await api.get('/auth/me', {
          timeout: AUTH_TIMEOUT_MS,
          _skipAuthRefresh: true,
        } as RetryableConfig)
      }
      try {
        await probeMe()
        return
      } catch {
        /* access token really is expired/invalid — refresh below */
      }
      try {
        await postRefreshWithRetry()
      } catch (err) {
        /* Batch 26.86: another tab may have rotated while our
         * refresh was in flight, so the cookie jar now holds a
         * fresh access token even though our refresh was rejected.
         * Probe once more before giving up. */
        if (apiErrorStatus(err) === 401) {
          await probeMe()
          return
        }
        throw err
      }
      return
    }
    await postRefreshWithRetry()
  }
  /* Serialize refresh across tabs: refresh tokens rotate and the
   * old one is revoked, so two tabs refreshing at once used to
   * make one of them fail with 401 and bounce to the login page. */
  if (typeof navigator !== 'undefined' && 'locks' in navigator) {
    await navigator.locks.request('trustcheckout-auth-refresh', run)
  } else {
    await run()
  }
}

let refreshPromise: Promise<void> | null = null

function refreshAccessToken(mode: 'recover' | 'proactive' = 'recover'): Promise<void> {
  if (!refreshPromise) {
    const attempt = refreshUnderLock(mode)
    refreshPromise = attempt
    // Clear the shared promise once it settles, so the next 401
    // starts a fresh refresh instead of reusing a stale one. The
    // derived promise always resolves (clear returns undefined),
    // so a failed refresh leaves no unhandled rejection behind.
    const clear = () => {
      if (refreshPromise === attempt) refreshPromise = null
    }
    void attempt.then(clear, clear)
  }
  return refreshPromise
}

/** Proactive session renewal (batch 26.84): called on a timer
 * while the user is signed in, before the 15-minute access token
 * expires, so an idle tab never discovers an expired session on
 * its next click. Skips when another tab refreshed recently. */
export function refreshSessionProactively(): Promise<void> {
  return refreshAccessToken('proactive')
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as RetryableConfig | undefined
    if (
      !config ||
      config._retried ||
      config._skipAuthRefresh ||
      error.response?.status !== 401 ||
      isAuthEndpoint(config.url)
    ) {
      return Promise.reject(error)
    }
    config._retried = true
    try {
      await refreshAccessToken()
    } catch (refreshError) {
      /* If the refresh itself failed transiently (server waking
       * up), surface that failure — not the original 401 — so
       * callers retry the request instead of logging the user
       * out over a cold start. */
      if (isTransientApiError(refreshError)) return Promise.reject(refreshError)
      /* Batch 26.86: the session is really gone. Tell the auth
       * provider so the app returns to the login page instead of
       * leaving every page on an "Authentication required" card. */
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new Event('tc-auth-expired'))
      }
      return Promise.reject(error)
    }
    return api.request(config)
  },
)

export class ApiError extends Error {
  status: number
  code?: string
  constructor(message: string, status: number, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export function toApiError(err: unknown): ApiError {
  if (err instanceof AxiosError) {
    if (err.code === 'ECONNABORTED') {
      const lang =
        typeof localStorage !== 'undefined' ? localStorage.getItem('tc-lang') : null
      return new ApiError(
        lang === 'en'
          ? 'The server is taking a long time to respond. Please try again in a moment.'
          : 'Máy chủ phản hồi chậm. Bạn thử lại sau ít phút nhé.',
        0,
        'timeout',
      )
    }
    const data = err.response?.data as
      | {
          detail?: string | { message?: string; code?: string }
          error?: { message?: string; code?: string }
        }
      | undefined
    const detail = data?.detail
    const error = data?.error
    let message =
      typeof detail === 'string'
        ? detail
        : detail?.message ?? error?.message ?? err.message
    /* Batch 26.86: never show raw English auth errors in the
     * Vietnamese UI. */
    if (
      message === 'Authentication required' ||
      message === 'Invalid or expired refresh token' ||
      message === 'No refresh token provided'
    ) {
      const lang =
        typeof localStorage !== 'undefined' ? localStorage.getItem('tc-lang') : null
      message =
        lang === 'en'
          ? 'Your session has expired. Please sign in again.'
          : 'Phiên đăng nhập đã hết hạn. Bạn đăng nhập lại nhé.'
    }
    const code =
      typeof detail === 'object' ? detail.code : error?.code
    return new ApiError(message, err.response?.status ?? 0, code)
  }
  if (err instanceof Error) return new ApiError(err.message, 0)
  return new ApiError('Unknown error', 0)
}

async function req<T>(fn: () => Promise<{ data: T }>): Promise<T> {
  try {
    const res = await fn()
    return res.data
  } catch (err) {
    throw toApiError(err)
  }
}

/* ---------------- Auth ---------------- */

export const authApi = {
  register: (body: { name: string; email: string; password: string }) =>
    req<{ user: User; dev_verification_url?: string | null; message?: string }>(
      () => api.post('/auth/register', body),
    ),
  verifyEmail: (token: string) =>
    req<{ user: User }>(() => api.post('/auth/verify-email', { token })),
  resendVerification: (email: string) =>
    req<{ detail: string }>(() => api.post('/auth/resend-verification', { email })),
  forgotPassword: (email: string) =>
    req<{ detail: string }>(() => api.post('/auth/forgot-password', { email })),
  resetPassword: (token: string, password: string) =>
    req<{ user: User }>(() => api.post('/auth/reset-password', { token, password })),
  login: (body: { email: string; password: string }) =>
    req<{ user: User }>(async () => {
      const res = await api.post('/auth/login', body, { timeout: AUTH_TIMEOUT_MS })
      markAuthRefreshed()
      return res
    }),
  loginGoogle: (idToken: string) =>
    req<{ user: User }>(async () => {
      const res = await api.post(
        '/auth/google',
        { id_token: idToken },
        { timeout: AUTH_TIMEOUT_MS },
      )
      markAuthRefreshed()
      return res
    }),
  logout: () => req(() => api.post('/auth/logout')),
  logoutAll: () => req(() => api.post('/auth/logout-all')),
  me: () => req<User>(() => api.get('/auth/me', { timeout: AUTH_TIMEOUT_MS })),
}

/* ---------------- Organizations ---------------- */

export const orgApi = {
  list: () => req<Page<Organization>>(() => api.get('/organizations')),
  create: (name: string) =>
    req<Organization>(() => api.post('/organizations', { name })),
  get: (orgId: string) =>
    req<Organization>(() => api.get(`/organizations/${orgId}`)),
  members: (orgId: string) =>
    req<Page<Member>>(() => api.get(`/organizations/${orgId}/members`)),
  addMember: (orgId: string, email: string, role: string) =>
    req<Member>(() =>
      api.post(`/organizations/${orgId}/members`, { email, role }),
    ),
  changeRole: (orgId: string, userId: string, role: string) =>
    req<Member>(() =>
      api.patch(`/organizations/${orgId}/members/${userId}`, { role }),
    ),
  removeMember: (orgId: string, userId: string) =>
    req(() => api.delete(`/organizations/${orgId}/members/${userId}`)),
  overview: (orgId: string) =>
    req<Overview>(() => api.get(`/organizations/${orgId}/overview`)),
}

/* ---------------- Websites ---------------- */

export const websiteApi = {
  list: (orgId: string) =>
    req<Page<Website>>(() =>
      api.get(`/organizations/${orgId}/websites`),
    ),
  create: (
    orgId: string,
    body: { name: string; url: string; category?: string; description?: string },
  ) =>
    req<{ website: Website; verification: Record<string, unknown> }>(() =>
      api.post(`/organizations/${orgId}/websites`, body),
    ),
  get: (orgId: string, websiteId: string) =>
    req<Website>(() =>
      api.get(`/organizations/${orgId}/websites/${websiteId}`),
    ),
  update: (orgId: string, websiteId: string, body: Partial<Website>) =>
    req<Website>(() =>
      api.patch(`/organizations/${orgId}/websites/${websiteId}`, body),
    ),
  archive: (orgId: string, websiteId: string) =>
    req<Website>(() =>
      api.post(`/organizations/${orgId}/websites/${websiteId}/archive`),
    ),
  suspend: (orgId: string, websiteId: string) =>
    req<Website>(() =>
      api.post(`/organizations/${orgId}/websites/${websiteId}/suspend`),
    ),
  verification: (orgId: string, websiteId: string, method?: string) =>
    req<Record<string, unknown>>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/verification`,
        { method: method ?? 'meta_tag' },
      ),
    ),
  verify: (orgId: string, websiteId: string, method?: string) =>
    req<Record<string, unknown>>(() =>
      api.post(`/organizations/${orgId}/websites/${websiteId}/verify`, {
        method,
      }),
    ),
}

/* ---------------- Audits + findings ---------------- */

export const auditApi = {
  create: (
    orgId: string,
    websiteId: string,
    body: { max_pages?: number; max_depth?: number; capture_screenshots?: boolean },
  ) =>
    req<{ job: AuditJob; execution_mode?: string }>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/audits`,
        body,
      ),
    ),
  list: (orgId: string, websiteId: string) =>
    req<Page<AuditJob>>(() =>
      api.get(`/organizations/${orgId}/websites/${websiteId}/audits`),
    ),
  get: (orgId: string, websiteId: string, auditId: string) =>
    req<AuditJob>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/audits/${auditId}`,
      ),
    ),
  report: (orgId: string, websiteId: string, auditId: string) =>
    req<AuditReport>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/audits/${auditId}/report`,
      ),
    ),
  // Full URL for one evidence file (screenshot PNG or HTML
  // snapshot). Plain <img>/<a> navigation: the auth cookies are
  // HttpOnly SameSite=Lax, path "/", so a same-site request from
  // localhost:5173 to localhost:8000 carries them — no fetch+blob
  // workaround is needed (batch #8, 2026-12-06).
  evidenceFileUrl: (orgId: string, websiteId: string, auditId: string, evidenceId: string) =>
    `${API_URL}/api/v1/organizations/${orgId}/websites/${websiteId}/audits/${auditId}/evidence/${evidenceId}`,
  cancel: (orgId: string, websiteId: string, auditId: string) =>
    req<AuditJob>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/audits/${auditId}/cancel`,
      ),
    ),
  detect: (orgId: string, websiteId: string, auditId: string) =>
    req<Record<string, unknown>>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/audits/${auditId}/detect`,
      ),
    ),
  // Browser scan (batch #13): scan HTML the user supplies — pasted
  // in the app or captured by the Chrome extension — instead of a
  // server-side crawl. No AuditJob, no quota consumed. The
  // extension may also attach a screenshot data URL (batch #20).
  browserScan: (
    orgId: string,
    websiteId: string,
    body: { url: string; html: string; title?: string; screenshot?: string },
  ) =>
    req<BrowserScanResult>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/browser-scans`,
        body,
      ),
    ),
  // Browser-scan history + per-scan report (batch #23). The list
  // is most recent first; the report is the browser equivalent of
  // the audit report — run + URL + time + screenshot + the run's
  // real findings grouped by category/severity/status + the stored
  // HTML path. Both are read-only; a scan with no findings reports
  // zero, never an invented number. Built against the endpoint
  // shape specified for batch #23 (the backend adds these two
  // GETs alongside the existing POST /browser-scans).
  browserScans: (orgId: string, websiteId: string) =>
    req<Page<BrowserScanListItem>>(() =>
      api.get(`/organizations/${orgId}/websites/${websiteId}/browser-scans`),
    ),
  browserScanReport: (orgId: string, websiteId: string, runId: string) =>
    req<BrowserScanReport>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/browser-scans/${runId}`,
      ),
    ),
  detectionRuns: (orgId: string, websiteId: string, auditId: string) =>
    req<Page<DetectionRun>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/audits/${auditId}/detection-runs`,
      ),
    ),
  auditFindings: (orgId: string, websiteId: string, auditId: string) =>
    req<Page<Finding>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/audits/${auditId}/findings`,
      ),
    ),
  orgFindings: (orgId: string, params?: Record<string, string>) =>
    req<Page<Finding>>(() =>
      api.get(`/organizations/${orgId}/findings`, { params }),
    ),
  getFinding: (orgId: string, findingId: string, lang?: string) =>
    req<Finding>(() =>
      api.get(`/organizations/${orgId}/findings/${findingId}`, {
        params: lang ? { lang } : undefined,
      }),
    ),
  reviewFinding: (
    orgId: string,
    findingId: string,
    body: { status: string; note?: string },
  ) =>
    req<Finding>(() =>
      api.post(`/organizations/${orgId}/findings/${findingId}/review`, body),
    ),
}

/* ---------------- Data management ---------------- */

export const dataApi = {
  uploadImport: (orgId: string, websiteId: string, file: File, name?: string) => {
    const form = new FormData()
    form.append('file', file)
    form.append('website_id', websiteId)
    if (name) form.append('name', name)
    return req<Record<string, unknown>>(() =>
      api.post(`/organizations/${orgId}/imports`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      }),
    )
  },
  listImports: (orgId: string) =>
    req<Page<ImportJob>>(() => api.get(`/organizations/${orgId}/imports`)),
  getImport: (orgId: string, importId: string) =>
    req<ImportJob>(() =>
      api.get(`/organizations/${orgId}/imports/${importId}`),
    ),
  importErrors: (orgId: string, importId: string) =>
    req<Page<Record<string, unknown>>>(() =>
      api.get(`/organizations/${orgId}/imports/${importId}/errors`),
    ),
  previewImport: (orgId: string, importId: string, mapping: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.post(`/organizations/${orgId}/imports/${importId}/preview`, {
        mapping,
      }),
    ),
  confirmImport: (orgId: string, importId: string) =>
    req<{ import_job: ImportJob; dataset: Dataset }>(() =>
      api.post(`/organizations/${orgId}/imports/${importId}/confirm`, {}),
    ),
  listDatasets: (orgId: string) =>
    req<Page<Dataset>>(() => api.get(`/organizations/${orgId}/datasets`)),
  getDataset: (orgId: string, datasetId: string) =>
    req<Dataset>(() =>
      api.get(`/organizations/${orgId}/datasets/${datasetId}`),
    ),
  listEvents: (orgId: string, datasetId: string, params?: Record<string, string>) =>
    req<Page<EventRow>>(() =>
      api.get(`/organizations/${orgId}/datasets/${datasetId}/events`, {
        params,
      }),
    ),
  deleteDataset: (orgId: string, datasetId: string) =>
    req(() => api.delete(`/organizations/${orgId}/datasets/${datasetId}`)),
}

/* ---------------- Journey + process mining ---------------- */

export const journeyApi = {
  funnel: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<FunnelResponse>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/journey/funnel`,
        { params },
      ),
    ),
  sessions: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Page<SessionRow> & { funnel?: FunnelResponse }>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/journey/sessions`,
        { params },
      ),
    ),
}

export const processMiningApi = {
  summary: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/summary`,
        { params },
      ),
    ),
  dfg: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/dfg`,
        { params },
      ),
    ),
  variants: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/variants`,
        { params },
      ),
    ),
  bottlenecks: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/bottlenecks`,
        { params },
      ),
    ),
  conformance: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/conformance`,
        { params },
      ),
    ),
  caseTimes: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/case-times`,
        { params },
      ),
    ),
  insights: (orgId: string, websiteId: string, params?: Record<string, string>) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/insights`,
        { params },
      ),
    ),
  compare: (
    orgId: string,
    websiteId: string,
    datasetAId: string,
    datasetBId: string,
    params?: Record<string, string>,
  ) =>
    req<Record<string, unknown>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/compare`,
        { params: { dataset_a_id: datasetAId, dataset_b_id: datasetBId, ...params } },
      ),
    ),

  /* Premium features (batch 26.45): NEW features gated by the
   * plan's premium switch; calls while it is off return 403, so
   * the UI must only call these when the overview says premium is
   * activated. The overview itself is available on every plan. */
  premiumOverview: async (
    orgId: string,
    websiteId: string,
  ): Promise<ProcessPremiumOverview> => {
    const lockedOverview = (): ProcessPremiumOverview => ({
      organization_id: orgId,
      website_id: websiteId,
      premium_enabled: false,
      features: {
        tracking: false,
        alerts: false,
        journey_segments: false,
        step_config: false,
        simulation: false,
        remediation: false,
        dark_pattern_impact: false,
      },
      website_verified: false,
      tracking_key: {
        connection_status: 'premium_inactive',
        key_prefix: null,
        key_created_at: null,
        last_received_at: null,
        last_used_at: null,
        last_event_at: null,
      },
      recent_alerts: [],
      step_configs: [],
    })
    try {
      const data = await req<
        ProcessPremiumOverview & { level?: number }
      >(() =>
        api.get(
          `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/overview`,
        ),
      )
      // Backend cũ (trước batch 26.45) trả `level` thay vì
      // `premium_enabled` trong lúc deploy lệch phiên bản.
      const premiumEnabled =
        data.premium_enabled ?? (typeof data.level === 'number' ? data.level > 1 : false)
      const trackingKey = {
        ...lockedOverview().tracking_key,
        ...(data.tracking_key ?? {}),
      }
      // Backend cũ chưa trả connection_status trong lúc deploy
      // lệch phiên bản: suy ra từ bằng chứng đã có, không coi
      // việc mới tạo khóa là website đã kết nối.
      trackingKey.connection_status =
        data.tracking_key?.connection_status ??
        (!premiumEnabled
          ? 'premium_inactive'
          : !trackingKey.key_prefix
            ? 'no_key'
            : trackingKey.last_received_at || trackingKey.last_used_at
              ? 'connected'
              : 'awaiting_connection')
      trackingKey.last_received_at =
        trackingKey.last_received_at ?? trackingKey.last_used_at
      return {
        ...lockedOverview(),
        ...data,
        premium_enabled: premiumEnabled,
        features: data.features ?? lockedOverview().features,
        tracking_key: trackingKey,
      }
    } catch (err) {
      // Gói chưa kích hoạt không phải lỗi tải dữ liệu: hiện màn
      // hình chưa kích hoạt/nâng cấp. Lỗi thật khác vẫn báo rõ.
      if (err instanceof ApiError && err.status === 403) return lockedOverview()
      throw err
    }
  },
  createTrackingKey: (orgId: string, websiteId: string) =>
    req<TrackingKeyCreated>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/tracking-key`,
        {},
      ),
    ),
  revokeTrackingKey: (orgId: string, websiteId: string) =>
    req<{ revoked: boolean }>(() =>
      api.delete(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/tracking-key`,
      ),
    ),
  evaluateAlerts: (orgId: string, websiteId: string) =>
    req<ProcessAlertsEvaluateResult>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/alerts/evaluate`,
        {},
      ),
    ),
  updateStepConfigs: (
    orgId: string,
    websiteId: string,
    stepConfigs: {
      activity: string
      sla_minutes?: number | null
      cost_per_case?: number | null
      owner_user_id?: string | null
      sort_order?: number
      is_standard?: boolean
    }[],
  ) =>
    req<{ step_configs: ProcessStepConfig[] }>(() =>
      api.put(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/step-configs`,
        { step_configs: stepConfigs },
      ),
    ),
  remediation: (orgId: string, websiteId: string, dueInDays: number) =>
    req<ProcessRemediationResult>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/remediation`,
        { due_in_days: dueInDays },
      ),
    ),
  processComparison: (orgId: string, websiteId: string) =>
    req<ProcessComparisonResult>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/process-mining/premium/process-comparison`,
      ),
    ),
}

/* ---------------- Risk + recommendations ---------------- */

export const riskApi = {
  compute: (orgId: string, websiteId: string, body: Record<string, unknown> = {}) =>
    req<RiskAssessment>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/risk/compute`,
        body,
      ),
    ),
  list: (orgId: string, websiteId: string) =>
    req<Page<RiskAssessment>>(() =>
      api.get(`/organizations/${orgId}/websites/${websiteId}/risk`),
    ),
  latest: (orgId: string, websiteId: string) =>
    req<RiskAssessment>(() =>
      api.get(`/organizations/${orgId}/websites/${websiteId}/risk/latest`),
    ),
}

export const recommendationApi = {
  generate: (orgId: string, websiteId: string, lang: string) =>
    req<Record<string, unknown>>(() =>
      api.post(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/generate?lang=${lang}`,
      ),
    ),
  list: (orgId: string, websiteId: string, lang: string, params?: Record<string, string>) =>
    req<Page<Recommendation>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/recommendations`,
        { params: { lang, ...params } },
      ),
    ),
  get: (orgId: string, websiteId: string, id: string, lang: string) =>
    req<Recommendation>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/${id}?lang=${lang}`,
      ),
    ),
  history: (orgId: string, websiteId: string, id: string) =>
    req<Page<Record<string, unknown>>>(() =>
      api.get(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/${id}/history`,
      ),
    ),
  changeStatus: (
    orgId: string,
    websiteId: string,
    id: string,
    body: { status: string; note?: string },
  ) =>
    req<Recommendation>(() =>
      api.patch(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/${id}/status`,
        body,
      ),
    ),
  update: (
    orgId: string,
    websiteId: string,
    id: string,
    body: Record<string, unknown>,
  ) =>
    req<Recommendation>(() =>
      api.patch(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/${id}`,
        body,
      ),
    ),
  /** Batch 26.76 — Owner/Admin only; 409 outside Draft/Cancelled/Rejected. */
  remove: (orgId: string, websiteId: string, id: string) =>
    req<RecommendationDeleteResult>(() =>
      api.delete(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/${id}`,
      ),
    ),
  /** Batch 26.76 — delete every Cancelled + Rejected row of this website. */
  cleanupOld: (orgId: string, websiteId: string) =>
    req<RecommendationCleanupResult>(() =>
      api.delete(
        `/organizations/${orgId}/websites/${websiteId}/recommendations/old`,
      ),
    ),
}

/* ---------------- Reports + settings ---------------- */

export const reportApi = {
  create: (
    orgId: string,
    body: { report_type: string; website_id?: string; audience?: string },
  ) => req<Report>(() => api.post(`/organizations/${orgId}/reports`, body)),
  list: (orgId: string) =>
    req<Page<Report>>(() => api.get(`/organizations/${orgId}/reports`)),
  get: (orgId: string, reportId: string) =>
    req<Report>(() => api.get(`/organizations/${orgId}/reports/${reportId}`)),
  /** Batch 26.87 — permanently delete one stored report. */
  delete: (orgId: string, reportId: string) =>
    req<void>(() => api.delete(`/organizations/${orgId}/reports/${reportId}`)),
  exportUrl: (orgId: string, reportId: string, format: string, audience?: string) =>
    `${API_URL}/api/v1/organizations/${orgId}/reports/${reportId}/export?format=${format}${audience ? `&audience=${audience}` : ''}`,
}

export const settingsApi = {
  get: (orgId: string) =>
    req<OrgSettings>(() => api.get(`/organizations/${orgId}/settings`)),
  update: (orgId: string, body: Partial<OrgSettings>) =>
    req<OrgSettings>(() => api.patch(`/organizations/${orgId}/settings`, body)),
  roles: (orgId: string) =>
    req<Record<string, unknown>>(() =>
      api.get(`/organizations/${orgId}/roles`),
    ),
  activityLog: (orgId: string, params?: Record<string, string>) =>
    req<Page<ActivityLogEntry>>(() =>
      api.get(`/organizations/${orgId}/activity-log`, { params }),
    ),
}

/* ---------------- Billing ---------------- */

export const billingApi = {
  plans: () => req<Plan[]>(() => api.get('/billing/plans')),
  publicPlans: () => req<Plan[]>(() => api.get('/billing/public/plans')),
  providers: () => req<PaymentProvider[]>(() => api.get('/billing/providers')),
  createOrder: (
    orgId: string,
    body: {
      plan_code: string
      provider?: string
      billing_period?: string
      return_url?: string
      confirm_plan_change?: boolean
    },
  ) =>
    req<PaymentOrder>(() =>
      api.post(`/organizations/${orgId}/billing/orders`, body),
    ),
  listOrders: (orgId: string) =>
    req<Page<PaymentOrder>>(() =>
      api.get(`/organizations/${orgId}/billing/orders`),
    ),
  getOrder: (orgId: string, orderId: string) =>
    req<PaymentOrder>(() =>
      api.get(`/organizations/${orgId}/billing/orders/${orderId}`),
    ),
  subscription: (orgId: string) =>
    req<Subscription | null>(() =>
      api.get(`/organizations/${orgId}/billing/subscription`),
    ),
  cancelSubscription: (orgId: string) =>
    req<Subscription>(() =>
      api.post(`/organizations/${orgId}/billing/subscription/cancel`),
    ),
  entitlements: (orgId: string) =>
    req<Entitlements>(() =>
      api.get(`/organizations/${orgId}/billing/entitlements`),
    ),
}

/* ---------------- Platform admin ---------------- */

export const adminApi = {
  overview: () => req<AdminOverview>(() => api.get('/admin/overview')),
  users: (params?: Record<string, string>) =>
    req<Page<AdminUser>>(() => api.get('/admin/users', { params })),
  user: (userId: string) =>
    req<AdminUser>(() => api.get(`/admin/users/${userId}`)),
  organizations: (params?: Record<string, string>) =>
    req<Page<AdminOrganization>>(() =>
      api.get('/admin/organizations', { params }),
    ),
  organization: (orgId: string) =>
    req<AdminOrganization>(() => api.get(`/admin/organizations/${orgId}`)),
  subscriptions: (params?: Record<string, string>) =>
    req<Page<AdminSubscription>>(() =>
      api.get('/admin/subscriptions', { params }),
    ),
  paymentOrders: (params?: Record<string, string>) =>
    req<Page<AdminPaymentOrder>>(() =>
      api.get('/admin/payment-orders', { params }),
    ),
  plans: () => req<AdminPlan[]>(() => api.get('/admin/plans')),
  createPlan: (body: Record<string, unknown>) =>
    req<AdminPlan>(() => api.post('/admin/plans', body)),
  updatePlan: (planId: string, body: Record<string, unknown>) =>
    req<AdminPlan>(() => api.patch(`/admin/plans/${planId}`, body)),
  deletePlan: (planId: string) =>
    req<{ id: string; code: string; name: string }>(() =>
      api.delete(`/admin/plans/${planId}`),
    ),
  // Hide / unhide a plan (batch 26.68): a hidden plan leaves
  // every customer-facing plan list and cannot be bought or
  // assigned, while existing subscriptions keep working.
  hidePlan: (planId: string) =>
    req<AdminPlan>(() => api.post(`/admin/plans/${planId}/hide`, {})),
  unhidePlan: (planId: string) =>
    req<AdminPlan>(() => api.post(`/admin/plans/${planId}/unhide`, {})),
  assignSubscription: (
    orgId: string,
    body: { plan_code: string; billing_period: string; end_at?: string },
  ) =>
    req<AdminSubscription>(() =>
      api.post(`/admin/organizations/${orgId}/subscriptions`, body),
    ),
  updateSubscription: (
    subscriptionId: string,
    body: Record<string, unknown>,
  ) =>
    req<AdminSubscription>(() =>
      api.patch(`/admin/subscriptions/${subscriptionId}`, body),
    ),
  cancelSubscription: (subscriptionId: string) =>
    req<AdminSubscription>(() =>
      api.delete(`/admin/subscriptions/${subscriptionId}`),
    ),
  customerDetail: (userId: string) =>
    req<AdminCustomerDetail>(() =>
      api.get(`/admin/users/${userId}/customer-detail`),
    ),
  createUser: (body: { name: string; email: string; password: string }) =>
    req<AdminUser>(() => api.post('/admin/users', body)),
  updateUser: (userId: string, body: Record<string, unknown>) =>
    req<AdminUser>(() => api.patch(`/admin/users/${userId}`, body)),
  deleteUser: (userId: string) =>
    req<{ id: string; email: string }>(() =>
      api.delete(`/admin/users/${userId}`),
    ),
  grantOrganizationOwner: (orgId: string, email: string) =>
    req<{
      organization_id: string
      organization_name: string
      user_id: string
      name: string
      email: string
      role: string
      previous_role: string | null
      changed: boolean
    }>(() => api.post(`/admin/organizations/${orgId}/owner`, { email })),
  transferOrganizationCreator: (orgId: string, email: string) =>
    req<{
      organization_id: string
      organization_name: string
      user_id: string
      name: string
      email: string
      changed: boolean
    }>(() => api.post(`/admin/organizations/${orgId}/creator`, { email })),
  deleteOrganization: (orgId: string) =>
    req<{ id: string; name: string }>(() =>
      api.delete(`/admin/organizations/${orgId}`),
    ),
  setUserLocked: (userId: string, isActive: boolean) =>
    req<AdminUser>(() =>
      api.patch(`/admin/users/${userId}/lock`, { is_active: isActive }),
    ),
  setUserPlatformAdmin: (userId: string, isPlatformAdmin: boolean) =>
    req<AdminUser>(() =>
      api.patch(`/admin/users/${userId}/platform-admin`, {
        is_platform_admin: isPlatformAdmin,
      }),
    ),
  health: () => req<AdminHealth>(() => api.get('/admin/health')),
  activity: (params?: Record<string, string>) =>
    req<Page<AdminActionLogEntry>>(() =>
      api.get('/admin/activity', { params }),
    ),
}

/* ---------------- Chatbots ---------------- */

export const chatApi = {
  publicTopics: (language: string) =>
    req<PublicTopic[]>(() =>
      api.get('/chat/public/topics', { params: { language } }),
    ),
  publicChat: (message: string, language: string) =>
    req<ChatReply>(() =>
      api.post('/chat/public', { message, language }),
    ),
  assistantChat: (
    orgId: string,
    message: string,
    language: string,
    websiteId?: string,
  ) =>
    req<ChatReply>(() =>
      api.post(`/organizations/${orgId}/chat/assistant`, {
        message,
        language,
        website_id: websiteId ?? null,
      }),
    ),
}

/* ---------------- Notifications (batch 26.41) ---------------- */

export const notificationApi = {
  list: () => req<NotificationList>(() => api.get('/notifications')),
  markRead: (id: string) =>
    req<{ marked_read: number }>(() => api.post(`/notifications/${id}/read`)),
  markAllRead: () =>
    req<{ marked_read: number }>(() => api.post('/notifications/read-all')),
}

export type { ModuleStatus }
