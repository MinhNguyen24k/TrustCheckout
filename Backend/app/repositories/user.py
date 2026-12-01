"""User / session / email-verification repositories (Phase 2).

Repositories own database access only — no HTTP, no business rules
beyond the query itself. Tenant scoping does not apply to users
(they exist before any organization); it is enforced by the
organization/website repositories and services.
"""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import EmailVerificationToken, User
from app.models.user import Session as UserSession


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(User.email == email.lower()))

    def create(self, *, email: str, password_hash: str, full_name: str) -> User:
        user = User(email=email.lower(), password_hash=password_hash, full_name=full_name)
        self.db.add(user)
        self.db.flush()
        return user

    def mark_email_verified(self, user: User) -> User:
        user.is_email_verified = True
        self.db.flush()
        return user


class SessionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, user_id: uuid.UUID, refresh_token_hash: str, expires_at: datetime,
        user_agent: str | None = None,
    ) -> UserSession:
        session = UserSession(
            user_id=user_id,
            refresh_token_hash=refresh_token_hash,
            expires_at=expires_at,
            user_agent=user_agent,
        )
        self.db.add(session)
        self.db.flush()
        return session

    def get_by_refresh_hash(self, refresh_token_hash: str) -> UserSession | None:
        return self.db.scalar(
            select(UserSession).where(UserSession.refresh_token_hash == refresh_token_hash)
        )

    def revoke(self, session: UserSession, revoked_at: datetime) -> None:
        session.revoked_at = revoked_at
        self.db.flush()

    def revoke_all_for_user(self, user_id: uuid.UUID, revoked_at: datetime) -> None:
        for session in self.db.scalars(
            select(UserSession).where(
                UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
            )
        ):
            session.revoked_at = revoked_at
        self.db.flush()


class EmailVerificationTokenRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(self, *, user_id: uuid.UUID, token_hash: str, expires_at: datetime) -> EmailVerificationToken:
        token = EmailVerificationToken(
            user_id=user_id, token_hash=token_hash, expires_at=expires_at
        )
        self.db.add(token)
        self.db.flush()
        return token

    def get_by_hash(self, token_hash: str) -> EmailVerificationToken | None:
        return self.db.scalar(
            select(EmailVerificationToken).where(
                EmailVerificationToken.token_hash == token_hash
            )
        )

    def mark_used(self, token: EmailVerificationToken, used_at: datetime) -> None:
        token.used_at = used_at
        self.db.flush()

    def delete_unused_for_user(self, user_id: uuid.UUID) -> None:
        for token in self.db.scalars(
            select(EmailVerificationToken).where(
                EmailVerificationToken.user_id == user_id,
                EmailVerificationToken.used_at.is_(None),
            )
        ):
            self.db.delete(token)
        self.db.flush()
