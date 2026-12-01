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

/* ------------------------------------------------------------------ */
/* Data Management (Phase 4)                                           */
/*                                                                     */
/* Mirrors Backend/app/schemas/data.py (verified against the real    */
/* backend schemas in this working copy, including the `validated`   */
/* job status and the `quality_report` / `events_sample` field      */
/* names — see docs/phase4-frontend-notes.md).                        */
/* ------------------------------------------------------------------ */

/** Canonical event fields a CSV column can map to. */
export type CanonicalField =
  | "event_id"
  | "case_id"
  | "activity"
  | "timestamp"
  | "page_url"
  | "resource"
  | "attributes";

/** Required canonical fields: every mapping must provide all three. */
export const REQUIRED_CANONICAL_FIELDS: CanonicalField[] = [
  "case_id",
  "activity",
  "timestamp",
];

/** All canonical fields, in the order shown in the mapping UI. */
export const ALL_CANONICAL_FIELDS: CanonicalField[] = [
  "event_id",
  "case_id",
  "activity",
  "timestamp",
  "page_url",
  "resource",
  "attributes",
];

export type ImportJobStatus =
  | "uploaded"
  | "mapping"
  | "validating"
  | "validated"
  | "running"
  | "completed"
  | "failed";

export type DatasetStatus = "draft" | "ready" | "archived";

/** Quality report produced by validating an import job. */
export interface ImportQuality {
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  /** Invalid-row counts keyed by canonical field name. */
  missing_by_field: Record<string, number>;
  duplicate_event_ids: number;
  out_of_order_events: number;
}

/**
 * POST /websites/{id}/imports -> 201, and GET /imports/{job_id}.
 * `dataset_id` is set once the job completes and creates a dataset
 * (null until then). The quality report is attached as
 * `quality_report` (null until validation has run); the backend's
 * job lifecycle also includes a `validated` status between
 * `validating` and `running` — confirm requires `validated`.
 */
export interface ImportJob {
  id: string;
  website_id: string;
  filename: string;
  status: ImportJobStatus;
  /** 0-100 while running/validating. */
  progress?: number | null;
  /** Detected header names from the uploaded CSV. */
  columns?: string[] | null;
  quality_report?: ImportQuality | null;
  error_message?: string | null;
  dataset_id?: string | null;
  created_at: string;
  updated_at?: string;
}

/** POST /imports/{job_id}/mapping -> {job, quality_report}. */
export interface MappingResponse {
  job: ImportJob;
  quality_report: ImportQuality;
}

/** One row of GET /imports/{job_id}/validation-errors. */
export interface ValidationError {
  row_number: number;
  /** Canonical field name, or null for row-level errors. */
  field: string | null;
  code: string;
  message: string;
}

/** A saved column mapping, reusable across imports. */
export interface FieldMapping {
  id: string;
  name: string;
  /** csv_column -> canonical field. */
  mapping: Record<string, CanonicalField>;
  created_at: string;
}

/** GET /websites/{id}/datasets list item. */
export interface Dataset {
  id: string;
  website_id?: string;
  name: string;
  status: DatasetStatus;
  /** Null when the backend does not know the source filename. */
  source_filename: string | null;
  row_count: number;
  valid_rows: number;
  invalid_rows: number;
  created_at: string;
}

/** GET /datasets/{id} detail: quality summary + sample events. */
export interface DatasetDetail extends Dataset {
  quality_report?: ImportQuality | null;
  /** First 20 events by timestamp, when the backend includes them. */
  events_sample?: DatasetEvent[];
}

/** One canonical event row of a dataset. */
export interface DatasetEvent {
  event_id?: string | null;
  case_id: string;
  activity: string;
  timestamp: string;
  page_url?: string | null;
  resource?: string | null;
  /** Free-form per-event attributes, keyed by name. */
  attributes?: Record<string, unknown> | null;
}

/* ------------------------------------------------------------------ */
/* Website Audit (Phase 5)                                             */
/*                                                                     */
/* Mirrors the agreed Phase 5 API contract (see the task handoff —   */
/* API_CONTRACT_PHASE5.md did not exist when the frontend was       */
/* written, so the endpoints below follow the contract agreed with  */
/* the Backend agent). Field optionality is intentionally tolerant:  */
/* the Backend is being built in parallel, and the frontend must    */
/* not crash on a missing optional field.                            */
/* ------------------------------------------------------------------ */

/** Audit lifecycle statuses (queued/running are non-terminal). */
export type AuditStatus =
  | "queued"
  | "running"
  | "completed"
  | "partially_succeeded"
  | "failed"
  | "cancelled";

/** Terminal statuses: polling stops once the audit reaches one. */
export const TERMINAL_AUDIT_STATUSES: AuditStatus[] = [
  "completed",
  "partially_succeeded",
  "failed",
  "cancelled",
];

/** Crawl configuration stored on the audit (frozen snapshot from
 * the backend — key names match API_CONTRACT_PHASE5.md). */
export interface AuditConfig {
  start_url?: string | null;
  max_pages: number;
  max_depth: number;
  /** Phase 5 collects HTML pages only. */
  allowed_page_types?: string[] | null;
  per_page_timeout_seconds?: number | null;
}

/**
 * GET /audits/{audit_id} (and list items). `progress` is 0–100
 * while queued/running. `pages_collected` / `pages_failed` are
 * the counts shown in the list; `error_message` is set when the
 * audit itself fails.
 */
export interface Audit {
  id: string;
  website_id: string;
  status: AuditStatus;
  progress?: number | null;
  pages_collected?: number | null;
  pages_failed?: number | null;
  pages_total?: number | null;
  config?: AuditConfig | null;
  error_message?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at: string;
  updated_at?: string | null;
}

/** POST /websites/{website_id}/audits -> 202. The returned id is
 * the audit id (named `job_id` by the endpoint). */
export interface StartAuditResponse {
  job_id: string;
  /** Present when the backend also returns the audit id. */
  audit_id?: string | null;
  status: AuditStatus;
}

/** Body for POST /websites/{website_id}/audits. */
export interface StartAuditRequest {
  start_url?: string;
  max_pages: number;
  max_depth: number;
  /** Phase 5 collects HTML pages only — sent so the frozen config
   * snapshot records the restriction the UI promises. */
  allowed_page_types?: string[];
}

/** Collection status of one crawled page. */
export type AuditPageStatus = "collected" | "failed" | "pending";

/** One row of GET /audits/{audit_id}/pages. Field names match
 * API_CONTRACT_PHASE5.md (`status_code`, `load_ms`, `error`). */
export interface AuditPage {
  id: string;
  audit_id: string;
  website_id: string;
  url: string;
  title?: string | null;
  status_code?: number | null;
  status: AuditPageStatus;
  /** Failure reason for failed pages (null when collected). */
  error?: string | null;
  /** Page load time in milliseconds. */
  load_ms?: number | null;
  has_meta_description: boolean;
  forms_count: number;
  buttons_count: number;
  collected_at?: string | null;
}

/** One row of GET /audits/{audit_id}/findings. Findings are the
 * raw crawl observations of Phase 5; Dark Pattern findings are
 * Phase 6 and do not exist yet. Phase 5 findings have no severity
 * — the check code and message are the whole finding. The page
 * URL is resolved client-side from the pages list via `page_id`. */
export interface AuditFinding {
  id: string;
  audit_id: string;
  check_code: string;
  message: string;
  page_id?: string | null;
  evidence_id?: string | null;
  created_at?: string | null;
}

/** Evidence kinds collected by an audit (Phase 5). Field names
 * match API_CONTRACT_PHASE5.md (`kind`, `excerpt_text`,
 * `stored_path`, `captured_at`). The page URL is resolved
 * client-side from the pages list via `page_id`. */
export type AuditEvidenceType = "screenshot" | "html_snapshot";

/** One row of GET /audits/{audit_id}/evidence. */
export interface AuditEvidence {
  id: string;
  audit_id: string;
  page_id?: string | null;
  finding_id?: string | null;
  kind: AuditEvidenceType | string;
  stored_path: string;
  selector?: string | null;
  excerpt_text?: string | null;
  captured_at?: string | null;
}
