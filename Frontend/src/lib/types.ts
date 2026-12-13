/** Shared API types. Field names follow the FastAPI /api/v1 schemas. */

export interface User {
  id: string
  name: string
  email: string
  email_verified: boolean
  provider: string
  /** Platform superadmin — manages the whole platform via /admin. */
  is_platform_admin: boolean
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface Organization {
  id: string
  name: string
  slug?: string
  created_at?: string
}

export interface Member {
  user_id: string
  email: string
  name?: string
  role: string
  joined_at?: string
}

export type WebsiteStatus =
  | 'pending_verification'
  | 'verified'
  | 'verification_failed'
  | 'suspended'
  | 'archived'

export interface Website {
  id: string
  organization_id: string
  name: string
  url: string
  domain?: string
  category?: string | null
  description?: string | null
  status: WebsiteStatus
  verified_at?: string | null
  created_at?: string
}

export interface ModuleStatus {
  status: string
  phase?: number | null
  label?: string | null
  count?: number | null
}

export interface Overview {
  organization: { id: string; name: string }
  generated_at: string
  websites: {
    total: number
    by_status: Record<string, number>
    verified_percentage: number | null
  }
  members: { total: number; by_role: Record<string, number> }
  recent_websites: Website[]
  verification: Record<string, unknown>
  modules: Record<string, ModuleStatus>
}

export interface AuditJob {
  id: string
  organization_id?: string
  website_id: string
  created_by_id?: string | null
  start_url?: string
  config?: Record<string, unknown>
  status: string
  progress: number
  execution_mode?: string | null
  failure_reason?: string | null
  pages_collected?: number
  pages_failed?: number
  started_at?: string | null
  finished_at?: string | null
  created_at?: string
}

export interface AuditPage {
  id: string
  url: string
  title?: string | null
  status_code?: number | null
  load_time_ms?: number | null
  error?: string | null
}

export interface AuditEvidence {
  id: string
  audit_page_id?: string | null
  kind: string
  stored_filename: string
  content_type: string
  size_bytes: number
}

export interface AuditReport {
  job: AuditJob
  summary: Record<string, unknown>
  pages: AuditPage[]
  evidences?: AuditEvidence[]
}

export interface Finding {
  id: string
  organization_id?: string
  detection_run_id?: string
  audit_job_id?: string
  audit_page_id?: string
  evidence_id?: string | null
  evidence_filename?: string | null
  // API path of the run's screenshot (batch #20), or null when
  // the scan carried no screenshot (paste-HTML scans).
  screenshot_url?: string | null
  rule_id: string
  rule_name?: string
  title?: string
  category: string
  severity: string
  confidence: number
  status: string
  // IMT maxims violated (quality / quantity / relevance / clarity),
  // batch #25: the API does not return this field yet, so it stays
  // optional — the UI only renders it when present, never invents it.
  maxims?: string[] | null
  page_url: string
  matched_text?: string | null
  selector?: string | null
  explanation?: string | null
  audit_id?: string
  website_id?: string
  source?: string
  reviewed_by_id?: string | null
  reviewed_by?: string | null
  reviewed_at?: string | null
  review_note?: string | null
  created_at?: string
}

export interface DetectionRun {
  id: string
  // The backend returns audit_job_id, never audit_id; browser
  // runs have no audit job at all (batch #13).
  audit_id?: string
  audit_job_id?: string | null
  source?: string
  html_path?: string | null
  // API path of the run's screenshot (batch #20), or null when
  // the scan carried no screenshot.
  screenshot_url?: string | null
  rules_version: string
  pages_scanned: number
  findings_created: number
  status: string
  started_at?: string | null
  finished_at?: string | null
  created_at?: string
}

/** One browser scan in the history list (batch #23): a DetectionRun
 * (source=browser) plus the scanned page URL — the run itself
 * stores no URL; it lives on the findings' page_url. */
export interface BrowserScanListItem extends DetectionRun {
  url: string | null
}

/** One browser scan's report (batch #23), from
 * GET .../websites/{website_id}/browser-scans/{run_id}: the run,
 * the scanned URL and time, the screenshot URL, pages_scanned (=1),
 * findings_created, the run's real findings, the same findings
 * grouped by category/severity/status, and the stored HTML path.
 * Counts are always derived from that run's real findings — a
 * scan with no findings reports zero, never an invented number. */
export interface BrowserScanReport {
  run: DetectionRun
  url: string | null
  screenshot_url: string | null
  html_path: string | null
  pages_scanned: number
  findings_created: number
  findings: Finding[]
  findings_by_category?: Record<string, number> | null
  findings_by_severity?: Record<string, number> | null
  findings_by_status?: Record<string, number> | null
}

/** What a browser scan returns: the run plus the findings it created. */
export interface BrowserScanResult {
  run: DetectionRun
  findings: Finding[]
}

export interface ImportJob {
  id: string
  website_id: string
  name?: string | null
  status: string
  dataset_id?: string | null
  quality_report?: Record<string, unknown> | null
  created_at?: string
}

export interface Dataset {
  id: string
  organization_id?: string
  website_id: string
  import_job_id?: string | null
  name?: string | null
  source_filename?: string
  total_events: number
  created_at?: string
}

export interface EventRow {
  event_id: string
  case_id: string
  activity: string
  timestamp: string
  page_url?: string | null
  resource?: string | null
  attributes?: Record<string, unknown> | null
}

export interface FunnelStep {
  step?: number
  activity: string
  sessions_reached: number
  conversion_from_previous?: number | null
  overall_conversion?: number | null
  dropoff_sessions?: number | null
  drop_off_count?: number
  dropoff_rate?: number | null
  drop_off_rate?: number | null
}

export interface FunnelResponse {
  organization_id?: string
  website_id: string
  dataset_id?: string | null
  scope?: Record<string, unknown>
  funnel_definition?: Record<string, unknown>
  totals?: {
    total_events: number
    total_cases: number
    total_sessions: number
    completed_sessions: number
  }
  total_sessions?: number
  funnel: FunnelStep[]
  steps?: FunnelStep[]
  time_between_steps?: {
    from_activity: string
    to_activity: string
    median_seconds?: number | null
    mean_seconds?: number | null
  }[]
  median_step_seconds?: (number | null)[]
  abandonment?: {
    top_abandonment_step?: string | null
    steps?: Record<string, unknown>[]
  }
  top_abandonment_step?: string | null
  durations?: {
    median_session_duration_seconds?: number | null
    measured_sessions?: number
    single_event_sessions?: number
    median_checkout_duration_seconds?: number | null
  }
  median_session_seconds?: number | null
  median_checkout_seconds?: number | null
  overall_conversion?: number | null
  activity_counts?: Record<string, { sessions: number; events: number } | number>
  computed_at?: string
}

export interface SessionRow {
  case_id: string
  session_index?: number
  started_at: string
  start?: string
  ended_at: string
  end?: string
  duration_seconds?: number | null
  event_count: number
  activities: string[]
  funnel_steps_reached: number
  completed: boolean
}

export interface RiskComponents {
  severity: number | null
  visibility: number | null
  user_control: number | null
  evidence_confidence: number | null
  weights_used?: Record<string, number>
}

export interface RiskAssessment {
  id: string
  organization_id?: string
  website_id: string
  dataset_id?: string | null
  audit_job_id?: string | null
  score: number | null
  band: string | null
  status: string
  formula_version: string
  formula?: string
  components: RiskComponents
  weights_used?: Record<string, number>
  inputs?: Record<string, unknown>
  // Batch #25: IMT profile (most_violated, dominant_category, ...),
  // None for assessments computed before batch #25.
  imt?: Record<string, unknown> | null
  premium_supplementary?: Record<string, unknown> | null
  scope?: Record<string, unknown>
  computed_at?: string
  computed_by_id?: string | null
  computed_by_name?: string | null
  computed_by_email?: string | null
  created_at?: string | null
}

export type RecommendationStatus =
  | 'draft'
  | 'pending_review'
  | 'approved'
  | 'in_progress'
  | 'completed'
  | 'rejected'
  | 'cancelled'

export interface Recommendation {
  id: string
  organization_id?: string
  website_id: string
  risk_assessment_id?: string | null
  source_type: string
  source_key?: string
  title: string
  problem?: string | null
  problem_description?: string
  action?: string
  suggested_action?: string
  expected_outcome?: string | null
  bps_score: number | null
  priority: string | null
  formula_version: string
  formula?: string
  components?: Record<string, number | null>
  evidence?: Record<string, unknown>
  status: RecommendationStatus
  assignee_id?: string | null
  due_date?: string | null
  completed_at?: string | null
  created_at?: string
}

/** Batch 26.76: deleting one Draft / Cancelled / Rejected recommendation. */
export interface RecommendationDeleteResult {
  deleted: number
  status: RecommendationStatus
}

/** Batch 26.76: the bulk cleanup of Cancelled + Rejected rows. */
export interface RecommendationCleanupResult {
  deleted: number
  cancelled: number
  rejected: number
}

export interface Report {
  id: string
  organization_id: string
  website_id?: string | null
  report_type: string
  audience?: string
  status: string
  content?: Record<string, unknown> | null
  generated_at?: string
  generated_by_id?: string | null
  generated_by_name?: string | null
  generated_by_email?: string | null
}

export interface Plan {
  code: string
  name: string
  price_monthly_vnd: number
  /** Stored yearly price: 10 monthly payments (2 months free). */
  price_yearly_vnd: number
  currency: string
  // Batch 26.28: no max_websites / max_audits_per_month — every
  // organization registers at most 1 website regardless of plan
  // and audits have no monthly limit. Plan limits are only the
  // two fields below.
  /** Max browser scans per month (batch #23); null = unlimited.
   *  Confirmed quotas: Free 5, Starter 20, Growth 100. */
  max_browser_scans_per_month: number | null
  /** Max organizations one user may own (batch #22); null = unlimited. */
  max_organizations: number | null
  description: string
  features: string[]
  is_sample: boolean
  /** "Best value" badge (batch 26.29); exactly one plan. */
  is_featured: boolean
  /** Hidden (archived) plan (batch 26.68): hidden plans never
   *  appear in customer-facing plan lists and cannot be bought
   *  or assigned; the admin list still shows them. */
  is_hidden: boolean
  /** Premium switch for the NEW Process Mining features
   * (batch 26.45); existing analyses are on every plan. */
  process_mining_premium_enabled: boolean
}

export interface Subscription {
  id: string
  organization_id: string
  plan: Plan
  status: string
  /** "monthly" (1 month) or "yearly" (12 months). */
  billing_period: string
  start_at: string | null
  end_at: string | null
  cancel_at_period_end: boolean
  created_at?: string | null
}

export interface PaymentOrder {
  id: string
  organization_id: string
  plan_code: string
  plan_name: string
  amount_vnd: number
  currency: string
  /** "monthly" (1 month) or "yearly" (12 months). */
  billing_period: string
  /** Which gateway took the payment ("sepay" only). */
  provider: string
  txn_ref: string
  status: string
  payment_url: string
  order_info: string
  /** SePay: the payment code, the SePay transaction id, and
   *  the bank transfer instructions. */
  sepay_payment_code: string | null
  sepay_transaction_id: number | null
  sepay_bank_name: string | null
  sepay_bank_code: string | null
  sepay_account_number: string | null
  sepay_account_holder: string | null
  sepay_transfer_content: string | null
  sepay_qr_url: string | null
  subscription_id: string | null
  subscription_status: string | null
  paid_at: string | null
  created_at: string | null
}

/** A payment method the billing API offers, with whether the server
 *  has its credentials configured. */
export interface PaymentProvider {
  code: string
  name: string
  configured: boolean
}

export interface Entitlements {
  plan: Plan
  subscription: Subscription | null
  websites_used: number
  /** Always 1 (batch 26.28: one website per organization). */
  websites_limit: number
  /** Browser scans used this month vs the plan limit; null = unlimited. */
  browser_scans_used_this_month: number
  browser_scans_limit: number | null
  /** Premium switch of the current plan (batch 26.45). */
  process_mining_premium_enabled: boolean
  /** Organizations the requesting user owns vs their cap (batch #22). */
  organizations_used: number | null
  organizations_limit: number | null
}

export interface OrgSettings {
  timezone: string
  session_timeout_minutes: number
  default_language: string
  notifications: Record<string, unknown>
  notification_preferences?: Record<string, unknown>
  notifications_sent_by_email?: Record<string, boolean>
}

export interface ActivityLogEntry {
  id: string
  organization_id: string
  actor_id?: string | null
  actor_name?: string | null
  actor_email?: string | null
  object_label?: string | null
  summary?: Record<string, string> | null
  action: string
  entity_type?: string | null
  entity_id?: string | null
  detail?: Record<string, unknown>
  created_at?: string
}

/* ---------------- Platform admin (/api/v1/admin) ---------------- */

export interface AdminOverview {
  users: number
  verified_users: number
  platform_admins: number
  organizations: number
  organizations_on_free: number
  websites: number
  active_subscriptions_by_plan: Record<string, number>
  payment_orders_by_status: Record<string, number>
  audit_jobs: number
  completed_dark_pattern_scans: number
  findings: number
}

export interface AdminUser {
  id: string
  name: string
  email: string
  email_verified: boolean
  provider: string
  is_active: boolean
  is_platform_admin: boolean
  created_at?: string | null
  organizations?: {
    organization_id: string
    organization_name: string
    role: string
    plan_code: string
    subscription_id?: string | null
    subscription_status?: string | null
    subscription_billing_period?: string | null
    subscription_end_at?: string | null
  }[]
}

export interface AdminOrganization {
  id: string
  name: string
  slug: string
  members: number
  websites: number
  plan_code: string
  subscription_id?: string | null
  subscription_status?: string | null
  subscription_billing_period?: string | null
  subscription_end_at?: string | null
  created_at?: string | null
  created_by?: { id: string | null; name: string; email: string; account_deleted?: boolean } | null
  description?: string | null
  member_list?: {
    user_id: string
    name: string
    email: string
    role: string
  }[]
  website_list?: {
    id: string
    name: string
    url: string
    status: string
    created_at?: string | null
  }[]
  entitlements?: {
    plan: Plan
    subscription: Subscription | null
    websites_used: number
    websites_limit: number
    browser_scans_used_this_month: number
    browser_scans_limit: number | null
  }
}

export interface AdminSubscription extends Subscription {
  organization_name: string
}

export interface AdminPaymentOrder extends PaymentOrder {
  organization_name: string
}

export interface AdminPlan extends Plan {
  id: string
}

/** Read-only customer detail (batch #23): what the customer did
 *  and the results, per organization. All counts are real. */
export interface AdminOrgActivity {
  websites: {
    count: number
    items: { id: string; name: string; url: string; status: string }[]
  }
  audits: {
    count: number
    latest: { id: string; status: string; start_url: string; created_at?: string | null }[]
  }
  findings: {
    total: number
    by_category: Record<string, number>
    by_severity: Record<string, number>
    by_status: Record<string, number>
    latest: {
      id: string
      category: string
      severity: string
      status: string
      rule_name: string
      title: string
      page_url?: string | null
      created_at?: string | null
    }[]
  }
  journey: { sessions: number }
  process_mining: { traces: number }
  risk_assessments: { count: number }
  latest_trs: {
    id: string
    score: number | null
    band: string | null
    computed_at?: string | null
  } | null
  recommendations: {
    count: number
    latest: {
      id: string
      title: string
      priority?: string | null
      bps_score?: number | null
      status: string
      created_at?: string | null
    }[]
  }
  reports: {
    count: number
    latest: {
      id: string
      title: string
      report_type: string
      status: string
      generated_at?: string | null
    }[]
  }
}

export interface AdminCustomerDetail extends AdminUser {
  organizations: (NonNullable<AdminUser['organizations']>[number] & {
    activity: AdminOrgActivity
  })[]
}

export interface AdminHealth {
  status: string
  api: { status: string; detail: string }
  database: { status: string; detail: string }
  redis: { status: string; detail: string }
  alembic_head?: string | null
  checked_at: string
}

export interface AdminActionLogEntry {
  id: string
  actor_id?: string | null
  actor_email?: string | null
  organization_id?: string | null
  action: string
  entity_type: string
  entity_id?: string | null
  entity_label?: string | null
  entity_sublabel?: string | null
  detail?: Record<string, unknown>
  created_at?: string
}

export interface ChatReply {
  answer: string
  language: string
  topic?: string | null
  intent?: string | null
  matched: boolean
  sources: string[]
  source?: 'gemini' | 'rule_based'
}

export interface PublicTopic {
  id: string
  topic: string
  sample_question: string
}

export interface UserNotification {
  id: string
  organization_id?: string | null
  type: string
  title: string
  body?: string | null
  link?: string | null
  entity_type?: string | null
  entity_id?: string | null
  read_at?: string | null
  created_at: string
}

export interface NotificationList {
  items: UserNotification[]
  unread_count: number
}

/* ---------------- Process Mining premium (batch 26.45) ----------------
 * NEW features gated by the plans.process_mining_premium_enabled
 * switch; the existing mining views stay available on every plan. */

export interface ProcessPremiumFeatures {
  tracking: boolean
  alerts: boolean
  journey_segments: boolean
  step_config: boolean
  simulation: boolean
  remediation: boolean
  dark_pattern_impact: boolean
}

export interface ProcessStepConfig {
  id: string
  activity: string
  sla_minutes: number | null
  cost_per_case: number | null
  owner_user_id: string | null
  sort_order: number
  is_standard: boolean
}

export interface ProcessAlert {
  id: string
  type: string
  severity: string
  title: string
  detail: Record<string, unknown>
  status: string
  created_at: string | null
}

export interface ProcessPremiumOverview {
  organization_id: string
  website_id: string
  premium_enabled: boolean
  features: ProcessPremiumFeatures
  website_verified: boolean
  data_status?: {
    event_count: number
    case_count: number
    latest_event_at: string | null
  }
  tracking_key: {
    connection_status:
      | 'premium_inactive'
      | 'no_key'
      | 'awaiting_connection'
      | 'connected'
    key_prefix: string | null
    key_created_at: string | null
    last_received_at: string | null
    last_used_at: string | null
    last_event_at: string | null
  }
  recent_alerts: ProcessAlert[]
  step_configs: ProcessStepConfig[]
}

export interface TrackingKeyCreated {
  tracking_key: string
  key_prefix: string
  snippet: string
  endpoint: string
}

export interface ProcessAlertsResult {
  alerts: ProcessAlert[]
  thresholds: Record<string, unknown>
}

export interface ProcessAlertsEvaluateResult extends ProcessAlertsResult {
  created: ProcessAlert[]
}

export interface ProcessRemediationResult {
  created: boolean
  recommendation_id: string
  title: string
  status: string
  assignee_id: string | null
  due_date: string | null
  source_key: string
}

/* ---- Process comparison: standard vs actual (batch 26.59) ---- */

export interface ProcessComparisonStandardStep {
  activity: string
  sort_order: number
  sla_minutes: number | null
  cost_per_case: number | null
  owner_user_id: string | null
  is_standard: boolean
}

export interface ProcessComparisonActualStep {
  activity: string
  event_count: number
  case_count: number
  cases_reached: number
  cases_dropped_after: number
  drop_rate_after: number | null
  median_wait_into_seconds: number | null
  total_wait_into_seconds: number
  is_standard: boolean
  standard_order: number | null
}

export interface ProcessComparisonTransition {
  from_activity: string
  to_activity: string
  count: number
  median_wait_seconds: number | null
  total_wait_seconds: number
  share_of_total_wait: number | null
  is_standard_transition: boolean
  is_backward: boolean
  is_repeat: boolean
}

export interface ProcessComparisonIssue {
  id: string
  type: string
  activity: string | null
  from_activity: string | null
  to_activity: string | null
  severity: string
  priority_score: number
  priority_label: string
  evidence: Record<string, number | null>
  possible_causes: string[]
  recommended_actions: string[]
  predicted_impact: {
    scenario_reduction_rate: number
    estimated_saved_seconds: number | null
    estimated_cost_saved: number | null
    estimated_recovered_cases: number | null
    estimated_recovered_revenue: number | null
    assumption_code: string
  }
  owner_user_id: string | null
  finding_count: number
  preliminary_finding_count: number
  confirmed_finding_count: number
}

export interface ProcessComparisonResult {
  organization_id: string
  website_id: string
  has_standard_process: boolean
  has_event_data: boolean
  case_count: number
  event_count: number
  average_order_value: number | null
  completed_cases_with_revenue: number
  standard_steps: ProcessComparisonStandardStep[]
  actual_steps: ProcessComparisonActualStep[]
  transitions: ProcessComparisonTransition[]
  summary: {
    standard_step_count: number
    actual_step_count: number
    skipped_standard_cases: number
    skipped_standard_rate: number | null
    unexpected_step_count: number
    backward_transition_count: number
    repeat_transition_count: number
    sla_breach_step_count: number
    issue_count: number
    highest_priority_issue_type: string | null
  }
  issues: ProcessComparisonIssue[]
  note: string
}
