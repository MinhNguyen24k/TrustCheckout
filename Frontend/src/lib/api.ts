import axios, {
  type AxiosError,
  type AxiosInstance,
  type InternalAxiosRequestConfig,
} from "axios";
import i18n from "./i18n";
import type {
  Member,
  Organization,
  OrganizationOverview,
  PaginatedResponse,
  Role,
  User,
  VerificationCheck,
  VerificationRecord,
  VerificationStart,
  Website,
  WebsiteOverview,
  WebsiteStatus,
} from "../types";

/** Centralised API layer (Phase 2).
 *
 * Every Backend call in TrustCheckout must go through this module —
 * never `fetch()` directly from a component, and never a hardcoded
 * URL. Auth uses HttpOnly cookies (`tc_access`, `tc_refresh`), so
 * `withCredentials: true` is required. The access token is ALSO kept
 * in memory (see `setAccessToken`) and sent as a Bearer header when
 * present; it is never written to localStorage.
 *
 * 401 handling: a failed request is retried once after a silent
 * refresh. If the refresh fails, the user is sent to /login (except
 * when already on an auth page). Auth endpoints never trigger the
 * refresh/retry loop.
 */

export const api: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "http://localhost:8000",
  // Verification checks fetch a homepage server-side with a 10 s
  // timeout, so the client timeout must be comfortably larger.
  timeout: 30_000,
  headers: { "Content-Type": "application/json" },
  withCredentials: true,
});

/* ------------------------------------------------------------------ */
/* Access token (in-memory only)                                       */
/* ------------------------------------------------------------------ */

let accessToken: string | null = null;

/** Called by the auth store on login/logout/refresh. Never persist. */
export function setAccessToken(token: string | null): void {
  accessToken = token;
}

api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessToken) {
    config.headers.set("Authorization", `Bearer ${accessToken}`);
  }
  return config;
});

/* ------------------------------------------------------------------ */
/* Error shape: {"error": {"code": "string", "message": "string"}}     */
/* ------------------------------------------------------------------ */

export interface ApiErrorBody {
  error: { code: string; message: string };
}

/** Human-readable message from any thrown API error. */
export function apiErrorMessage(error: unknown): string {
  if (axios.isAxiosError<ApiErrorBody>(error)) {
    const message = error.response?.data?.error?.message;
    if (message) return message;
    if (error.message) return error.message;
  }
  if (error instanceof Error) return error.message;
  return i18n.t("common.unknownError");
}

/** Machine-readable error code (validation_error, unauthorized, …). */
export function apiErrorCode(error: unknown): string | undefined {
  if (axios.isAxiosError<ApiErrorBody>(error)) {
    return error.response?.data?.error?.code;
  }
  return undefined;
}

/* ------------------------------------------------------------------ */
/* 401 -> refresh once -> redirect to /login                           */
/* ------------------------------------------------------------------ */

const AUTH_PATHS = ["/login", "/register", "/verify-email"];
const AUTH_ENDPOINTS = [
  "/auth/login",
  "/auth/register",
  "/auth/refresh",
  "/auth/verify-email",
  "/auth/resend-verification",
];

function redirectToLogin(): void {
  if (
    typeof window !== "undefined" &&
    !AUTH_PATHS.includes(window.location.pathname)
  ) {
    window.location.href = "/login";
  }
}

let refreshPromise: Promise<string> | null = null;

function doRefresh(): Promise<string> {
  if (!refreshPromise) {
    refreshPromise = api
      .post<RefreshResponse>("/api/v1/auth/refresh")
      .then((response) => {
        setAccessToken(response.data.access_token);
        return response.data.access_token;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as RetryableConfig | undefined;
    if (error.response?.status !== 401 || !config) throw error;
    const url = config.url ?? "";
    // Auth endpoints manage their own failures; never loop on them.
    if (AUTH_ENDPOINTS.some((path) => url.includes(path))) throw error;
    // Already retried once: session is gone.
    if (config._retry) {
      redirectToLogin();
      throw error;
    }
    config._retry = true;
    try {
      await doRefresh();
      return api(config);
    } catch {
      setAccessToken(null);
      redirectToLogin();
      throw error;
    }
  },
);

/* ------------------------------------------------------------------ */
/* Shared request types                                                */
/* ------------------------------------------------------------------ */

export interface ListParams {
  skip?: number;
  limit?: number;
}

function paginationParams(params: ListParams): Record<string, number> {
  return { skip: params.skip ?? 0, limit: params.limit ?? 20 };
}

/* ------------------------------------------------------------------ */
/* Health (Phase 1, kept)                                              */
/* ------------------------------------------------------------------ */

export interface HealthResponse {
  status: string;
  service: string;
}

/** GET /api/v1/health */
export async function getHealth(): Promise<HealthResponse> {
  const response = await api.get<HealthResponse>("/api/v1/health");
  return response.data;
}

/* ------------------------------------------------------------------ */
/* Auth                                                                */
/* ------------------------------------------------------------------ */

export interface RegisterRequest {
  email: string;
  password: string;
  full_name: string;
}

export interface RegisterResponse {
  user: User;
  /** Dev-only: present only while no SMTP is configured. */
  verification_url?: string;
}

/** POST /api/v1/auth/register -> 201 */
export async function register(
  payload: RegisterRequest,
): Promise<RegisterResponse> {
  const response = await api.post<RegisterResponse>(
    "/api/v1/auth/register",
    payload,
  );
  return response.data;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

/** POST /api/v1/auth/login -> 200 + Set-Cookie tc_access, tc_refresh */
export async function login(payload: LoginRequest): Promise<LoginResponse> {
  const response = await api.post<LoginResponse>("/api/v1/auth/login", payload);
  return response.data;
}

export interface RefreshResponse {
  access_token: string;
  token_type: string;
}

/** POST /api/v1/auth/refresh -> 200 (rotates the refresh token) */
export async function refresh(): Promise<RefreshResponse> {
  const response = await api.post<RefreshResponse>("/api/v1/auth/refresh");
  return response.data;
}

/** POST /api/v1/auth/logout -> 200 {ok:true}, revokes session */
export async function logout(): Promise<{ ok: boolean }> {
  const response = await api.post<{ ok: boolean }>("/api/v1/auth/logout");
  return response.data;
}

/** GET /api/v1/auth/me -> 200 user (requires auth) */
export async function getMe(): Promise<User> {
  const response = await api.get<User>("/api/v1/auth/me");
  return response.data;
}

export interface VerifyEmailResponse {
  ok: boolean;
  email: string;
}

/** GET /api/v1/auth/verify-email?token=... -> 200 */
export async function verifyEmail(token: string): Promise<VerifyEmailResponse> {
  const response = await api.get<VerifyEmailResponse>(
    "/api/v1/auth/verify-email",
    { params: { token } },
  );
  return response.data;
}

/** POST /api/v1/auth/verify-email {token} -> 200 (accepted by contract) */
export async function verifyEmailPost(
  token: string,
): Promise<VerifyEmailResponse> {
  const response = await api.post<VerifyEmailResponse>(
    "/api/v1/auth/verify-email",
    { token },
  );
  return response.data;
}

export interface ResendVerificationResponse {
  ok: boolean;
  /** Dev-only: present only while no SMTP is configured. */
  verification_url?: string;
}

/** POST /api/v1/auth/resend-verification {email} -> 200 (always ok:true) */
export async function resendVerification(
  email: string,
): Promise<ResendVerificationResponse> {
  const response = await api.post<ResendVerificationResponse>(
    "/api/v1/auth/resend-verification",
    { email },
  );
  return response.data;
}

/* ------------------------------------------------------------------ */
/* Organizations                                                       */
/* ------------------------------------------------------------------ */

export interface CreateOrganizationRequest {
  name: string;
}

/** POST /api/v1/organizations {name} -> 201, creator becomes Owner */
export async function createOrganization(
  payload: CreateOrganizationRequest,
): Promise<Organization> {
  const response = await api.post<Organization>(
    "/api/v1/organizations",
    payload,
  );
  return response.data;
}

/** GET /api/v1/organizations -> list my orgs (paginated) */
export async function listOrganizations(
  params: ListParams = {},
): Promise<PaginatedResponse<Organization>> {
  const response = await api.get<PaginatedResponse<Organization>>(
    "/api/v1/organizations",
    { params: paginationParams(params) },
  );
  return response.data;
}

/** GET /api/v1/organizations/{org_id} -> org detail (member only) */
export async function getOrganization(orgId: string): Promise<Organization> {
  const response = await api.get<Organization>(`/api/v1/organizations/${orgId}`);
  return response.data;
}

/**
 * GET /api/v1/organizations/{org_id}/members -> list members.
 * The contract shows the member objects without pinning a wrapper;
 * accept both a bare array and a paginated {items} response.
 */
export async function listMembers(orgId: string): Promise<Member[]> {
  const response = await api.get<
    Member[] | PaginatedResponse<Member>
  >(`/api/v1/organizations/${orgId}/members`);
  const data = response.data;
  return Array.isArray(data) ? data : data.items;
}

export interface UpdateMemberRequest {
  role: Role;
}

/**
 * PATCH /api/v1/organizations/{org_id}/members/{user_id} {role}.
 * Owner/Admin only; cannot change Owner, cannot demote last Owner
 * (enforced by the backend).
 */
export async function updateMember(
  orgId: string,
  userId: string,
  payload: UpdateMemberRequest,
): Promise<Member> {
  const response = await api.patch<Member>(
    `/api/v1/organizations/${orgId}/members/${userId}`,
    payload,
  );
  return response.data;
}

/**
 * DELETE /api/v1/organizations/{org_id}/members/{user_id}.
 * Owner/Admin only; cannot remove last Owner (enforced by backend).
 */
export async function removeMember(orgId: string, userId: string): Promise<void> {
  await api.delete(`/api/v1/organizations/${orgId}/members/${userId}`);
}

/* ------------------------------------------------------------------ */
/* Websites                                                            */
/* ------------------------------------------------------------------ */

export interface CreateWebsiteRequest {
  name: string;
  url: string;
  business_category?: string;
  description?: string;
}

export interface UpdateWebsiteRequest {
  name?: string;
  business_category?: string;
  description?: string;
}

/** POST /api/v1/organizations/{org_id}/websites -> 201, status pending_verification */
export async function createWebsite(
  orgId: string,
  payload: CreateWebsiteRequest,
): Promise<Website> {
  const response = await api.post<Website>(
    `/api/v1/organizations/${orgId}/websites`,
    payload,
  );
  return response.data;
}

export interface ListWebsitesParams extends ListParams {
  status?: WebsiteStatus;
}

/** GET /api/v1/organizations/{org_id}/websites -> list, filter ?status= */
export async function listWebsites(
  orgId: string,
  params: ListWebsitesParams = {},
): Promise<PaginatedResponse<Website>> {
  const response = await api.get<PaginatedResponse<Website>>(
    `/api/v1/organizations/${orgId}/websites`,
    {
      params: {
        ...paginationParams(params),
        ...(params.status ? { status: params.status } : {}),
      },
    },
  );
  return response.data;
}

/** GET /api/v1/websites/{website_id} -> detail (member of its org only) */
export async function getWebsite(websiteId: string): Promise<Website> {
  const response = await api.get<Website>(`/api/v1/websites/${websiteId}`);
  return response.data;
}

/**
 * PATCH /api/v1/websites/{website_id} {name?, business_category?, description?}.
 * Analyst+. URL cannot be changed in Phase 2.
 */
export async function updateWebsite(
  websiteId: string,
  payload: UpdateWebsiteRequest,
): Promise<Website> {
  const response = await api.patch<Website>(
    `/api/v1/websites/${websiteId}`,
    payload,
  );
  return response.data;
}

/** POST /api/v1/websites/{website_id}/archive -> Analyst+, status archived */
export async function archiveWebsite(websiteId: string): Promise<Website> {
  const response = await api.post<Website>(
    `/api/v1/websites/${websiteId}/archive`,
  );
  return response.data;
}

/**
 * POST /api/v1/websites/{website_id}/restore -> Analyst+.
 * Restored websites go back to pending_verification and must re-verify.
 */
export async function restoreWebsite(websiteId: string): Promise<Website> {
  const response = await api.post<Website>(
    `/api/v1/websites/${websiteId}/restore`,
  );
  return response.data;
}

/**
 * POST /api/v1/websites/{website_id}/verification/start -> 201/200
 * {method, token, instructions:{meta_tag, well_known_url}, expires_at}.
 * Analyst+; website must not be archived.
 */
export async function startVerification(
  websiteId: string,
): Promise<VerificationStart> {
  const response = await api.post<VerificationStart>(
    `/api/v1/websites/${websiteId}/verification/start`,
  );
  return response.data;
}

/**
 * POST /api/v1/websites/{website_id}/verification/check -> 200
 * {status, verified_at?, attempts, last_error?}.
 * Analyst+. On success status=verified; on failure it stays
 * pending_verification (or verification_failed after 5 failures).
 */
export async function checkVerification(
  websiteId: string,
): Promise<VerificationCheck> {
  const response = await api.post<VerificationCheck>(
    `/api/v1/websites/${websiteId}/verification/check`,
  );
  return response.data;
}

/** GET /api/v1/websites/{website_id}/verification -> current record */
export async function getVerification(
  websiteId: string,
): Promise<VerificationRecord> {
  const response = await api.get<VerificationRecord>(
    `/api/v1/websites/${websiteId}/verification`,
  );
  return response.data;
}

/* ------------------------------------------------------------------ */
/* Business Overview (Phase 3)                                         */
/*                                                                     */
/* Both endpoints return ONLY real data: website/verification state,  */
/* member counts and ActivityLog rows. Future modules (audits, dark   */
/* patterns, journeys, datasets, billing) come back as                */
/* `not_available` — never as invented numbers.                        */
/* ------------------------------------------------------------------ */

/** GET /api/v1/websites/{website_id}/overview -> website overview */
export async function getWebsiteOverview(
  websiteId: string,
): Promise<WebsiteOverview> {
  const response = await api.get<WebsiteOverview>(
    `/api/v1/websites/${websiteId}/overview`,
  );
  return response.data;
}

/** GET /api/v1/organizations/{org_id}/overview -> org overview */
export async function getOrganizationOverview(
  orgId: string,
): Promise<OrganizationOverview> {
  const response = await api.get<OrganizationOverview>(
    `/api/v1/organizations/${orgId}/overview`,
  );
  return response.data;
}
