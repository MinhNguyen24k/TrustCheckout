import axios from "axios";

/** Centralised API layer (Phase 1 skeleton).
 *
 * Every Backend call in TrustCheckout must go through this module —
 * never `fetch()` directly from a component, and never a hardcoded
 * URL. In Phase 1 the only call is the health check. Auth headers,
 * error handling and organisation scoping are added in Phase 2.
 */

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "http://localhost:8000",
  timeout: 10_000,
  headers: { "Content-Type": "application/json" },
});

export interface HealthResponse {
  status: string;
  service: string;
}

/** GET /api/v1/health — the only implemented Backend endpoint in Phase 1. */
export async function getHealth(): Promise<HealthResponse> {
  const response = await api.get<HealthResponse>("/api/v1/health");
  return response.data;
}
