from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import AuthResponse, LoginRequest, UserOut
from app.security import (
    create_access_token,
    get_current_user,
    record_audit_event,
    verify_password,
)


router = APIRouter(prefix="/api/auth", tags=["auth"])


def serialize_user(user: User) -> UserOut:
    role = user.role
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role_name=role.name if role else "employee",
        permissions={
            "can_manage_settings": bool(role.can_manage_settings) if role else False,
            "can_approve_products": bool(role.can_approve_products) if role else False,
            "can_submit_shopify": bool(role.can_submit_shopify) if role else False,
            "can_resolve_duplicates": bool(role.can_resolve_duplicates) if role else False,
            "can_edit_products": bool(role.can_edit_products) if role else True,
        },
        is_demo_seeded=user.is_demo_seeded,
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    user = (
        db.query(User)
        .options(joinedload(User.role))
        .filter(User.email == payload.email.strip().lower(), User.is_active.is_(True))
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user.last_login_at = datetime.now(timezone.utc)
    role_name = user.role.name if user.role else "employee"
    access_token, csrf_token = create_access_token(user.id, user.email, role_name)

    response.set_cookie(
        key="lf_session",
        value=access_token,
        httponly=True,
        samesite="lax",
        secure=(settings.app_env == "production"),
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )

    record_audit_event(
        db,
        user=user,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        summary=f"Signed in as {user.email} ({role_name})",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    notice = (
        "Demo Mode active: seeded local accounts enabled for evaluation. Replace SECRET_KEY and seeded accounts before production deployment."
        if settings.demo_mode
        else "Authenticated session active."
    )
    return AuthResponse(
        access_token=access_token,
        csrf_token=csrf_token,
        demo_auth_notice=notice,
        user=serialize_user(user),
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    response.delete_cookie("lf_session", path="/")
    record_audit_event(
        db,
        user=current_user,
        action="auth.logout",
        entity_type="user",
        entity_id=current_user.id,
        summary=f"Signed out ({current_user.email})",
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return serialize_user(current_user)


@router.get("/demo-accounts")
def list_demo_accounts(db: Session = Depends(get_db)) -> dict:
    if not settings.demo_mode:
        return {"demo_mode": False, "accounts": []}
    accounts: List[dict] = [
        {
            "email": "admin@collectiblesvault.local",
            "role": "admin",
            "label": "Maya Lin — Administrator (Full Access)",
            "demo_password_hint": "AdminDemo!2026",
        },
        {
            "email": "reviewer@collectiblesvault.local",
            "role": "reviewer",
            "label": "Devon Brooks — QA Reviewer (Approve & Publish)",
            "demo_password_hint": "ReviewDemo!2026",
        },
        {
            "email": "staff@collectiblesvault.local",
            "role": "employee",
            "label": "Jordan Vance — Intake Associate (Intake & Edit Only)",
            "demo_password_hint": "StaffDemo!2026",
        },
    ]
    return {"demo_mode": True, "accounts": accounts}
