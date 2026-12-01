"""Auth routes (Phase 2). Thin handlers: all business logic lives in
app/services/auth_service.py. Cookies (``tc_access`` / ``tc_refresh``)
are set here because they are an HTTP concern.
"""

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.v1.deps import (
    REFRESH_COOKIE,
    clear_auth_cookies,
    get_current_user,
    get_db,
    set_auth_cookies,
)
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutResponse,
    RefreshRequest,
    RefreshResponse,
    RegisterRequest,
    RegisterResponse,
    ResendVerificationRequest,
    ResendVerificationResponse,
    UserOut,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> RegisterResponse:
    user, verification_url = auth_service.register_user(
        db, email=payload.email, password=payload.password, full_name=payload.full_name
    )
    return RegisterResponse(user=UserOut.model_validate(user), verification_url=verification_url)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest, request: Request, response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    user, access_token, refresh_token = auth_service.login_user(
        db, email=payload.email, password=payload.password,
        user_agent=request.headers.get("user-agent"),
    )
    set_auth_cookies(response, access_token=access_token, refresh_token=refresh_token)
    return AuthResponse(access_token=access_token, user=UserOut.model_validate(user))


@router.post("/refresh", response_model=RefreshResponse)
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: Session = Depends(get_db),
) -> RefreshResponse:
    # Refresh token comes from the HttpOnly cookie; the JSON body is a
    # fallback for non-browser clients.
    token = request.cookies.get(REFRESH_COOKIE)
    if not token and payload is not None:
        token = payload.refresh_token
    if not token:
        from app.core.exceptions import unauthorized

        raise unauthorized("Refresh token required")
    _user, access_token, new_refresh = auth_service.refresh_session(db, refresh_token=token)
    set_auth_cookies(response, access_token=access_token, refresh_token=new_refresh)
    return RefreshResponse(access_token=access_token)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request, response: Response, db: Session = Depends(get_db),
) -> LogoutResponse:
    auth_service.logout_session(db, refresh_token=request.cookies.get(REFRESH_COOKIE))
    clear_auth_cookies(response)
    return LogoutResponse(ok=True)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.get("/verify-email", response_model=VerifyEmailResponse)
def verify_email_get(token: str, db: Session = Depends(get_db)) -> VerifyEmailResponse:
    user = auth_service.verify_email(db, token=token)
    return VerifyEmailResponse(ok=True, email=user.email)


@router.post("/verify-email", response_model=VerifyEmailResponse)
def verify_email_post(payload: VerifyEmailRequest, db: Session = Depends(get_db)) -> VerifyEmailResponse:
    user = auth_service.verify_email(db, token=payload.token)
    return VerifyEmailResponse(ok=True, email=user.email)


@router.post("/resend-verification", response_model=ResendVerificationResponse)
def resend_verification(
    payload: ResendVerificationRequest, db: Session = Depends(get_db),
) -> ResendVerificationResponse:
    # Always ok:true — never reveal whether the email exists.
    verification_url = auth_service.resend_verification(db, email=payload.email)
    return ResendVerificationResponse(ok=True, verification_url=verification_url)
