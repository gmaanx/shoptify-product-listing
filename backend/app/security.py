import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import socket
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Deque, Dict, Iterable, List, Optional
from urllib.parse import urlparse

import jwt
from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.models import AuditEvent, User


PBKDF2_ITERATIONS = 310_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iter_str))
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def create_access_token(user_id: int, email: str, role_name: str) -> tuple[str, str]:
    csrf_token = secrets.token_urlsafe(24)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role_name,
        "csrf": csrf_token,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm="HS256")
    return token, csrf_token


def decode_access_token(token: str) -> Dict:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication credentials.")


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    authorization: Optional[str] = Header(default=None),
    lf_session: Optional[str] = Cookie(default=None),
    x_csrf_token: Optional[str] = Header(default=None),
) -> User:
    token: Optional[str] = None
    using_cookie = False
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    elif lf_session:
        token = lf_session
        using_cookie = True

    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

    payload = decode_access_token(token)
    if using_cookie and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected_csrf = payload.get("csrf")
        if expected_csrf and x_csrf_token != expected_csrf:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token missing or invalid.")

    user_id = int(payload["sub"])
    user = db.query(User).options(joinedload(User.role)).filter(User.id == user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account inactive or not found.")
    return user


def require_roles(allowed_roles: Iterable[str]):
    allowed = set(allowed_roles)

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        role_name = current_user.role.name if current_user.role else "employee"
        if role_name not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role_name}' does not have permission for this action. Required: {', '.join(sorted(allowed))}.",
            )
        return current_user

    return _checker


# --- Safe Filename & Upload Sanitization ---
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "image.png")
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = "product_image.png"
    return cleaned[:120]


# --- HTML Sanitizer for AI-generated product descriptions ---
_ALLOWED_TAGS = {"p", "ul", "ol", "li", "strong", "em", "b", "i", "br", "h3", "h4", "span"}


class _SafeHTMLSanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in {"script", "style", "iframe", "object", "embed", "svg"}:
            self._skip_depth += 1
            return
        if self._skip_depth == 0 and t in _ALLOWED_TAGS:
            self.parts.append(f"<{t}>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "iframe", "object", "embed", "svg"} and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth == 0 and t in _ALLOWED_TAGS and t != "br":
            self.parts.append(f"</{t}>")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            escaped = (
                data.replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            self.parts.append(escaped)


def sanitize_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    parser = _SafeHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    return "".join(parser.parts).strip()


# --- SSRF Protection for Remote Research / Webhook / Shopify URLs ---
def validate_outbound_url(url: str, require_https: bool = True) -> str:
    parsed = urlparse(url.strip())
    if require_https and parsed.scheme != "https":
        raise ValueError("Outbound requests must use HTTPS.")
    if parsed.scheme not in {"https", "http"}:
        raise ValueError("Unsupported URL scheme.")
    hostname = (parsed.hostname or "").lower()
    if not hostname or hostname in {"localhost", "0.0.0.0"} or hostname.endswith(".local") or hostname.endswith(".internal"):
        raise ValueError("Blocked local/internal hostname (SSRF protection).")

    try:
        ip_obj = ipaddress.ip_address(hostname)
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved or ip_obj.is_multicast:
            raise ValueError("Blocked private/loopback IP address (SSRF protection).")
    except ValueError as exc:
        if "SSRF protection" in str(exc):
            raise
        try:
            infos = socket.getaddrinfo(hostname, None)
            for info in infos:
                addr = info[4][0]
                ip_resolved = ipaddress.ip_address(addr)
                if (
                    ip_resolved.is_private
                    or ip_resolved.is_loopback
                    or ip_resolved.is_link_local
                    or ip_resolved.is_reserved
                ):
                    raise ValueError("Resolved hostname points to private/internal IP (SSRF protection).")
        except socket.gaierror:
            pass
    return url.strip()


def mask_secret(value: Optional[str]) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••••••"
    return f"{value[:4]}••••••••{value[-4:]}"


# --- Lightweight In-Memory Sliding Window Rate Limiter ---
class SlidingWindowRateLimiter:
    def __init__(self, limit_per_minute: int = 240) -> None:
        self.limit = limit_per_minute
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, client_key: str) -> None:
        now = time.monotonic()
        q = self._hits[client_key]
        while q and now - q[0] > 60.0:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please retry in a few seconds.",
            )
        q.append(now)


rate_limiter = SlidingWindowRateLimiter(settings.rate_limit_requests_per_minute)


def record_audit_event(
    db: Session,
    *,
    user: Optional[User],
    action: str,
    entity_type: str,
    entity_id: Optional[str | int],
    summary: str,
    details: Optional[Dict] = None,
    ip_address: Optional[str] = None,
) -> AuditEvent:
    evt = AuditEvent(
        actor_user_id=user.id if user else None,
        actor_email=user.email if user else "system",
        actor_role=(user.role.name if user and user.role else "system"),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        summary=summary[:300],
        details_json=details or {},
        ip_address=ip_address,
    )
    db.add(evt)
    db.flush()
    return evt
