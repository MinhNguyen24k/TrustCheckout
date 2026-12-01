"""Website-audit repositories (Phase 5).

Queries are tenant-scoped by ``organization_id`` / ``website_id``
where they list; single-object lookups deliberately do NOT check
membership — services load the row, then check membership of its
organisation and raise 404 for non-members (Phase 2 pattern).
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditFinding, AuditJob, AuditPage, Evidence


class AuditJobRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, website_id: uuid.UUID, organization_id: uuid.UUID,
        config: dict, created_by: uuid.UUID | None,
    ) -> AuditJob:
        job = AuditJob(
            website_id=website_id, organization_id=organization_id,
            config=dict(config), created_by=created_by,
        )
        self.db.add(job)
        self.db.flush()
        return job

    def get_by_id(self, job_id: uuid.UUID) -> AuditJob | None:
        return self.db.get(AuditJob, job_id)

    def list_for_website(
        self, website_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[AuditJob], int]:
        total = self.db.scalar(
            select(func.count()).select_from(AuditJob)
            .where(AuditJob.website_id == website_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(AuditJob).where(AuditJob.website_id == website_id)
                .order_by(AuditJob.created_at.desc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def update(self, job: AuditJob, **fields: object) -> AuditJob:
        for key, value in fields.items():
            setattr(job, key, value)
        self.db.flush()
        return job


class AuditPageRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, audit_id: uuid.UUID, website_id: uuid.UUID, url: str,
    ) -> AuditPage:
        page = AuditPage(audit_id=audit_id, website_id=website_id, url=url)
        self.db.add(page)
        self.db.flush()
        return page

    def get_by_id(self, page_id: uuid.UUID) -> AuditPage | None:
        return self.db.get(AuditPage, page_id)

    def list_for_audit(
        self, audit_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[AuditPage], int]:
        total = self.db.scalar(
            select(func.count()).select_from(AuditPage)
            .where(AuditPage.audit_id == audit_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(AuditPage).where(AuditPage.audit_id == audit_id)
                .order_by(AuditPage.collected_at.asc().nulls_first(), AuditPage.id.asc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def count_for_audit(self, audit_id: uuid.UUID) -> int:
        return self.db.scalar(
            select(func.count()).select_from(AuditPage)
            .where(AuditPage.audit_id == audit_id)
        ) or 0

    def update(self, page: AuditPage, **fields: object) -> AuditPage:
        for key, value in fields.items():
            setattr(page, key, value)
        self.db.flush()
        return page


class EvidenceRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, audit_id: uuid.UUID, page_id: uuid.UUID | None,
        kind: str, stored_path: str, selector: str | None = None,
        excerpt_text: str | None = None, finding_id: uuid.UUID | None = None,
    ) -> Evidence:
        evidence = Evidence(
            audit_id=audit_id, page_id=page_id, kind=kind,
            stored_path=stored_path, selector=selector,
            excerpt_text=excerpt_text, finding_id=finding_id,
        )
        self.db.add(evidence)
        self.db.flush()
        return evidence

    def get_by_id(self, evidence_id: uuid.UUID) -> Evidence | None:
        return self.db.get(Evidence, evidence_id)

    def list_for_audit(
        self, audit_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[Evidence], int]:
        total = self.db.scalar(
            select(func.count()).select_from(Evidence)
            .where(Evidence.audit_id == audit_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(Evidence).where(Evidence.audit_id == audit_id)
                .order_by(Evidence.captured_at.asc(), Evidence.id.asc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def count_for_audit(self, audit_id: uuid.UUID) -> int:
        return self.db.scalar(
            select(func.count()).select_from(Evidence)
            .where(Evidence.audit_id == audit_id)
        ) or 0

    def update(self, evidence: Evidence, **fields: object) -> Evidence:
        for key, value in fields.items():
            setattr(evidence, key, value)
        self.db.flush()
        return evidence


class AuditFindingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, audit_id: uuid.UUID, page_id: uuid.UUID, check_code: str,
        message: str, evidence_id: uuid.UUID | None = None,
    ) -> AuditFinding:
        finding = AuditFinding(
            audit_id=audit_id, page_id=page_id, check_code=check_code,
            message=message, evidence_id=evidence_id,
        )
        self.db.add(finding)
        self.db.flush()
        return finding

    def list_for_audit(
        self, audit_id: uuid.UUID, *, skip: int = 0, limit: int = 20,
    ) -> tuple[list[AuditFinding], int]:
        total = self.db.scalar(
            select(func.count()).select_from(AuditFinding)
            .where(AuditFinding.audit_id == audit_id)
        ) or 0
        items = list(
            self.db.scalars(
                select(AuditFinding).where(AuditFinding.audit_id == audit_id)
                .order_by(AuditFinding.created_at.asc(), AuditFinding.id.asc())
                .offset(skip).limit(limit)
            )
        )
        return items, total

    def count_for_audit(self, audit_id: uuid.UUID) -> int:
        return self.db.scalar(
            select(func.count()).select_from(AuditFinding)
            .where(AuditFinding.audit_id == audit_id)
        ) or 0

    def update(self, finding: AuditFinding, **fields: object) -> AuditFinding:
        for key, value in fields.items():
            setattr(finding, key, value)
        self.db.flush()
        return finding
