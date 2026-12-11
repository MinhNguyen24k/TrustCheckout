"""Application settings (pydantic-settings).

Billing (SePay only, since 2026-12-03) and Google OAuth variables
are declared here as optional, blank-by-default fields.
"""

from __future__ import annotations

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "TrustCheckout API"
    env: str = Field(default="dev", pattern="^(dev|prod)$")
    log_level: str = "INFO"

    database_url: str = (
        "postgresql+psycopg_async://trustcheckout:trustcheckout@localhost:5432/trustcheckout"
    )
    # Batch 26.73: Redis is ONLY the RQ queue for the full Playwright
    # audit worker. Blank/absent REDIS_URL means that worker is not
    # enabled in this environment (the Render demo: no Redis, no
    # worker, no Chromium, full-audit UI hidden) — health reports it
    # as "disabled", never "down", and audit dispatch falls back
    # inline. Set it only where a real Redis exists: Docker Compose
    # sets redis://redis:6379/0 itself; a local Redis is
    # redis://localhost:6379/0 (see .env.example).
    redis_url: str = ""

    # Dev default is deliberately obvious. Production must set a real secret.
    secret_key: str = "dev-only-change-me-before-production"

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # Phase B (billing) — SePay only (VNPay and PayOS were removed
    # 2026-12-03; their settings are gone, not just blank).

    # SePay (third billing provider — bank transfer, no hosted
    # checkout). The webhook is verified with HMAC-SHA256 (the
    # recommended method): pick it when creating the webhook in the
    # SePay dashboard (my.sepay.vn, Test mode or Live) and paste the
    # Secret Key below. Blank secret or blank bank details =
    # /billing/orders with provider=sepay answers 503
    # sepay_not_configured. Get an account free at https://sepay.vn
    # (dashboard my.sepay.vn); Test mode simulates transfers with no
    # real money. The receiving bank details are the merchant's own
    # account (Alan's BIDV in Live, a test account in Test mode).
    sepay_webhook_secret: str = ""
    # VietQR bank id: the bank BIN (e.g. 970418) or NAPAS short name
    # (e.g. BIDV). Used only to build the VietQR image URL.
    sepay_bank_code: str = ""
    # Display name shown on the transfer instructions, e.g. "BIDV".
    sepay_bank_name: str = ""
    sepay_account_number: str = ""
    sepay_account_holder: str = ""
    # Documented only: the backend never sends this to SePay. The webhook destination is
    # set in the SePay dashboard (Test mode → Tích hợp Webhook).
    sepay_webhook_url: str = "http://localhost:8000/api/v1/billing/sepay/webhook"

    # Phase 2 (auth).
    google_client_id: str = ""
    google_client_secret: str = ""

    # Gemini (Google AI) — optional LLM layer for the chatbots
    # (``app/services/gemini_client.py`` + ``chat_service``). Blank
    # key = no network call is ever made and both bots answer with
    # the rule-based matcher only. The key is read from the
    # environment at runtime only; never commit a real key. Get one
    # at Google AI Studio (https://aistudio.google.com/).
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: int = Field(default=15, ge=5, le=60)
    # Platform superadmin bootstrap (2026-12-05, two-tier RBAC).
    # Comma-separated emails of already-verified users to promote
    # to platform superadmin on app startup. This is the deploy
    # bootstrap: the promote_admin.py CLI needs a server shell,
    # which PaaS deploys (Render free) do not reliably offer. The
    # CLI is kept for local use. Unknown, unverified or inactive
    # emails are skipped silently (see admin_service).
    platform_admin_emails: str = ""

    def platform_admin_email_list(self) -> list[str]:
        """Parsed ``PLATFORM_ADMIN_EMAILS``: lowercased, stripped,
        de-duplicated, blanks dropped."""
        seen: list[str] = []
        for raw in self.platform_admin_emails.split(","):
            email = raw.strip().lower()
            if email and email not in seen:
                seen.append(email)
        return seen

    jwt_algorithm: str = "HS256"
    jwt_access_token_expires_minutes: int = 15
    jwt_refresh_token_expires_days: int = 30
    # When True (dev only), the register response includes the verification
    # URL so the flow can be exercised without an email sender. Never True
    # in prod: the token is a credential until the email is verified.
    dev_expose_verification_token: bool = False

    # Email — three transports, one contract (see email_service).
    # Brevo HTTP API: Render free blocks outbound SMTP ports
    # 25/465/587, so Gmail SMTP can never work there. Brevo's
    # transactional API runs over HTTPS (port 443) and is not
    # blocked. When ``brevo_api_key`` is set it is used first.
    # Brevo needs phone verification to create an API key, and
    # that step failed for Alan on 2026-12-07 (no SMS/voice code
    # arrived), so Mailjet is the active provider below.
    # Free tier: 300 emails/day, no card (2026-12-07).
    email_enabled: bool = False
    brevo_api_key: str = ""
    brevo_sender_email: str = ""
    # Mailjet Send API v3.1 (active provider): also HTTPS (port
    # 443). Free tier: 6,000 emails/month, 200/day, no card.
    # Signup needs email verification only — no phone check. The
    # sender address must be validated in Mailjet (Account Settings
    # → Senders & Domains → add a sender address, confirm via the
    # link sent to its inbox); blank ``mailjet_sender_email``
    # falls back to ``smtp_from``. Auth is Basic with the API key
    # as username and the secret key as password.
    mailjet_api_key: str = ""
    mailjet_secret_key: str = ""
    mailjet_sender_email: str = ""
    # Email (SMTP) — real outgoing mail for local dev. Blank host (or
    # ``email_enabled=false``) means no mail is sent: register still
    # works, but the user never receives a verification email and the
    # dev hook above is the only way to verify (dev only). The
    # frontend link an email points at is
    # ``{frontend_base_url}/verify-email?token=...``.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    # STARTTLS on the plain connection (port 587). Port 465 always
    # uses implicit TLS (SMTP_SSL) regardless of this flag.
    smtp_use_tls: bool = True
    smtp_timeout_seconds: int = 10
    frontend_base_url: str = "http://localhost:5173"

    def email_configured(self) -> bool:
        """True when real mail can be sent: enabled + a sender +
        one working transport — a Brevo key, a Mailjet key pair,
        or an SMTP host. Transport priority lives in
        ``email_service.send_email`` (Brevo, then Mailjet, then
        SMTP)."""
        if not self.email_enabled:
            return False
        sender = self.brevo_sender_email or self.mailjet_sender_email or self.smtp_from
        has_transport = bool(
            self.brevo_api_key
            or (self.mailjet_api_key and self.mailjet_secret_key)
            or self.smtp_host
        )
        return bool(sender and has_transport)

    # Phase 4 (data management): CSV uploads are stored as files under
    # STORAGE_PATH. This is the local storage adapter from Phase 0 §5.3;
    # an S3-compatible adapter is a later phase and must not be assumed.
    storage_path: str = "storage/uploads"
    max_upload_size_mb: int = 10
    max_import_rows: int = 100_000

    # Phase 7 (customer journey): a new session starts when the gap
    # since the previous event in the same case exceeds this many
    # minutes. Overridable per request (1–1440).
    journey_session_timeout_minutes: int = Field(default=30, ge=1, le=1440)

    # Phase 5 (website audit): Playwright crawl bounds. The audit worker
    # only ever scans a website the caller proved ownership of (Phase 2
    # verification) and only pages on that website's own domain.
    audit_max_pages: int = 20
    audit_max_depth: int = 2
    audit_page_timeout_seconds: int = 30
    audit_max_html_bytes: int = 2 * 1024 * 1024
    audit_max_evidence_mb: int = 50
    audit_request_delay_seconds: float = 0.25
    # HTML snapshots are always captured as evidence. Screenshots are
    # off by default: one PNG per page is heavy and rarely needed for
    # the Phase 6 rule engine, which reads the DOM.
    audit_capture_screenshots: bool = False
    # RQ queue name for audit jobs (Phase 5 worker).
    audit_queue_name: str = "audits"
    # How long an RQ audit job may run before RQ kills it (seconds).
    audit_job_timeout_seconds: int = 1800

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Accept bare Postgres schemes.

        Managed hosts (Render, Heroku-style) hand out connection strings
        as ``postgres://`` (or ``postgresql://``) with no driver. The
        async engine — and Alembic, which reads the same setting — needs
        ``postgresql+psycopg_async://``. Rewrite those bare schemes here
        so a pasted Render connection string works verbatim. SQLite and
        already-qualified URLs pass through untouched.
        """
        if isinstance(value, str):
            for bare in ("postgres://", "postgresql://", "postgresql+psycopg://"):
                if value.startswith(bare):
                    return "postgresql+psycopg_async://" + value[len(bare) :]
        return value

    @field_validator("redis_url", mode="before")
    @classmethod
    def _strip_redis_url(cls, value: object) -> object:
        # A whitespace-only REDIS_URL is "not configured", like blank.
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _validate_production(self) -> Settings:
        if self.env == "prod":
            if not self.secret_key or self.secret_key.startswith("dev-only"):
                raise ValueError("SECRET_KEY must be set to a real value when ENV=prod")
            if "*" in self.cors_origins:
                raise ValueError("CORS_ORIGINS must not contain '*' when ENV=prod")
            if self.dev_expose_verification_token:
                raise ValueError(
                    "DEV_EXPOSE_VERIFICATION_TOKEN must be false when ENV=prod: "
                    "the verification token is a credential until the email is verified"
                )
        return self


def get_settings() -> Settings:
    return Settings()
