/** Phase 2 shared types — mirror API_CONTRACT_PHASE2.md.
 *
 * Field optionality is intentionally tolerant where the contract does
 * not pin the exact response shape (e.g. `domain`, verification
 * record fields): the Backend is being built in parallel, and the
 * frontend must not crash on a missing optional field.
 */

export type Role = "Owner" | "Admin" | "Analyst" | "Viewer";

export interface User {
  id: string;
  email: string;
  full_name: string;
  is_email_verified: boolean;
  created_at: string;
}

export interface Organization {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface Member {
  user_id: string;
  email: string;
  full_name: string;
  role: Role;
  joined_at: string;
}

export type WebsiteStatus =
  | "pending_verification"
  | "verified"
  | "archived"
  | "verification_failed";

export interface Website {
  id: string;
  organization_id: string;
  name: string;
  url: string;
  /** Normalised domain; present when the backend returns it. */
  domain?: string;
  business_category?: string | null;
  description?: string | null;
  status: WebsiteStatus;
  created_at: string;
  updated_at: string;
}

export type VerificationMethod = "meta_tag" | "well_known_file";

export type VerificationStatus =
  | "pending_verification"
  | "verified"
  | "verification_failed";

export interface VerificationStart {
  method: VerificationMethod;
  token: string;
  instructions: {
    meta_tag: string;
    well_known_url: string;
  };
  expires_at: string;
}

export interface VerificationCheck {
  status: VerificationStatus;
  verified_at?: string | null;
  attempts: number;
  last_error?: string | null;
}

export interface VerificationRecord {
  website_id: string;
  method: VerificationMethod;
  status: VerificationStatus;
  attempts: number;
  last_error: string | null;
  verified_at: string | null;
  /** Present on the start response; may be absent on the record. */
  token?: string;
  expires_at?: string | null;
  created_at?: string;
  updated_at?: string;
}

/** Contract pagination: { items, total, skip, limit }. */
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  skip: number;
  limit: number;
}

/* ------------------------------------------------------------------ */
/* Business Overview (Phase 3)                                         */
/* ------------------------------------------------------------------ */

/** One row of the organisation's ActivityLog, as returned by the
 * overview endpoints. `actor_email` is null when the actor's
 * account no longer exists. */
export interface ActivityItem {
  id: string;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  user_id: string | null;
  actor_email: string | null;
  created_at: string;
}

/** Current verification record for a website (no token). Null
 * when verification has never been started. */
export interface VerificationSummary {
  method: VerificationMethod;
  status: VerificationStatus;
  attempts: number;
  last_error: string | null;
  verified_at: string | null;
  expires_at: string | null;
}

/** Future modules, reported by the API as "not yet available" —
 * never as zero-valued metrics. */
export type NotAvailableModule =
  | "audits"
  | "dark_patterns"
  | "journeys"
  | "datasets"
  | "billing";

/** GET /api/v1/websites/{id}/overview */
export interface WebsiteOverview {
  website: Website;
  verification: VerificationSummary | null;
  pages_count: number;
  recent_activity: ActivityItem[];
  not_available: NotAvailableModule[];
}

/** GET /api/v1/organizations/{id}/overview */
export interface OrganizationOverview {
  organization_id: string;
  organization_name: string;
  websites: {
    total: number;
    pending_verification: number;
    verified: number;
    verification_failed: number;
    suspended: number;
    archived: number;
  };
  members_total: number;
  members_by_role: {
    owner: number;
    admin: number;
    analyst: number;
    viewer: number;
  };
  recent_activity: ActivityItem[];
  not_available: NotAvailableModule[];
}
