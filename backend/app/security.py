import os
import smtplib
import ssl
from email.message import EmailMessage
import secrets
import time
from typing import Dict, Any
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import base64

try:
    from .config import settings
except Exception:
    try:
        from config import settings
    except Exception:
        settings = None

OTP_STORE: Dict[str, Dict[str, Any]] = {}
AUDIT_LOGS: list[Dict[str, Any]] = []

def record_audit(event: str, actor: str, detail: str) -> None:
    AUDIT_LOGS.append({
        "ts": int(time.time()),
        "event": event,
        "actor": actor,
        "detail": detail,
    })

def get_password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return f"{salt}${digest}"

def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        salt, digest = password_hash.split("$", 1)
        check = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
        return hmac.compare_digest(check, digest)
    except Exception:
        return False

def _jwt_secret() -> str:
    env_secret = os.getenv("JWT_SECRET", os.getenv("SECRET_KEY", "")).strip()
    if env_secret:
        return env_secret
    if settings is not None and getattr(settings, "JWT_SECRET", ""):
        return str(settings.JWT_SECRET).strip()
    return "rahim-secret-key-change-in-prod"

def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")

def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)

def create_access_token(payload: Dict[str, Any], expires_hours: int = 24) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    exp = int((datetime.now(timezone.utc) + timedelta(hours=expires_hours)).timestamp())
    body_dict = {**payload, "exp": exp}
    body = _b64url(json.dumps(body_dict).encode("utf-8"))
    signing_input = f"{header}.{body}".encode("utf-8")
    sig = _b64url(hmac.new(_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest())
    return f"{header}.{body}.{sig}"

def decode_access_token(token: str) -> Dict[str, Any] | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header, body, sig = parts
        signing_input = f"{header}.{body}".encode("utf-8")
        expected = _b64url(hmac.new(_jwt_secret().encode("utf-8"), signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None

def _send_gmail_otp(to_email: str, code: str) -> bool:
    smtp_host = (
        os.getenv("SMTP_HOST")
        or (getattr(settings, "SMTP_HOST", "") if settings is not None else "")
        or "smtp.gmail.com"
    ).strip()

    raw_port = (
        os.getenv("SMTP_PORT")
        or (str(getattr(settings, "SMTP_PORT", "")) if settings is not None else "")
        or "587"
    ).strip()
    smtp_port = int(raw_port)

    smtp_user = (
        os.getenv("SMTP_USER")
        or (getattr(settings, "SMTP_USER", "") if settings is not None else "")
        or ""
    ).strip()

    smtp_password = (
        os.getenv("SMTP_PASSWORD")
        or os.getenv("SMTP_APP_PASSWORD")
        or (getattr(settings, "SMTP_APP_PASSWORD", "") if settings is not None else "")
        or (getattr(settings, "SMTP_PASSWORD", "") if settings is not None else "")
        or ""
    ).strip()

    smtp_from = (
        os.getenv("SMTP_FROM")
        or smtp_user
    ).strip()

    if not smtp_user or not smtp_password:
        raise ValueError("Missing SMTP_USER or SMTP_APP_PASSWORD")

    msg = EmailMessage()
    msg["Subject"] = "رمز التحقق الخاص بك - RAHIM AI"
    msg["From"] = smtp_from
    msg["To"] = to_email
    msg.set_content(f"رمز التحقق المكوّن من 6 أرقام هو: {code}\nصالح لمدة 5 دقائق.")

    context = ssl.create_default_context()
    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15, context=context) as server:
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.starttls(context=context)
            server.login(smtp_user, smtp_password)
            server.send_message(msg)
    return True

def issue_otp(challenge_id: str, email: str, username: str, role: str) -> str:
    code = f"{secrets.randbelow(1000000):06d}"
    OTP_STORE[challenge_id] = {
        "code": code,
        "email": email,
        "username": username,
        "role": role,
        "expires_at": time.time() + 300,
    }
    sent = False
    try:
        sent = _send_gmail_otp(email, code)
    except Exception as exc:
        record_audit("OTP_SMTP_ERROR", username, str(exc))
    return "" if sent else code

def verify_otp(challenge_id: str, code: str) -> Dict[str, Any] | None:
    entry = OTP_STORE.get(challenge_id)
    if not entry:
        return None
    if time.time() > entry["expires_at"]:
        OTP_STORE.pop(challenge_id, None)
        return None
    if entry["code"] != code.strip():
        return None
    OTP_STORE.pop(challenge_id, None)
    return entry