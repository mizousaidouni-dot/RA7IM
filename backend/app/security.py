import random
import smtplib
import time
from email.message import EmailMessage
from typing import Dict, Any
import bcrypt
from jose import jwt, JWTError
from .config import settings

# In-memory store for demo/single-node; swap with Redis in multi-worker production
OTP_STORE: Dict[str, Dict[str, Any]] = {}
AUDIT_LOGS: list[Dict[str, Any]] = []

def record_audit(event: str, actor: str, detail: str) -> None:
    AUDIT_LOGS.append({
        "timestamp": int(time.time()),
        "event": event,
        "actor": actor,
        "detail": detail,
    })
    if len(AUDIT_LOGS) > 500:
        AUDIT_LOGS.pop(0)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    secret = plain_password.encode("utf-8")[:72]
    return bcrypt.checkpw(secret, hashed_password.encode("utf-8"))

def get_password_hash(password: str) -> str:
    secret = password.encode("utf-8")[:72]
    hashed = bcrypt.hashpw(secret, bcrypt.gensalt())
    return hashed.decode("utf-8")

def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    to_encode["exp"] = int(time.time()) + (settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    return jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None

def issue_otp(challenge_id: str, email: str, username: str, role: str) -> str:
    code = f"{random.randint(100000, 999999)}"
    OTP_STORE[challenge_id] = {
        "code": code,
        "email": email,
        "username": username,
        "role": role,
        "expires_at": int(time.time()) + 300,  # 5 minutes
        "attempts": 0,
    }
    sent = send_gmail_otp(email, code, username)
    record_audit("OTP_ISSUED", username, f"Sent to {email} (smtp_sent={sent})")
    return code if not sent else ""

def send_gmail_otp(to_email: str, code: str, username: str) -> bool:
    if not settings.SMTP_USER or not settings.SMTP_APP_PASSWORD or not to_email:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"RAHIM AI Verification Code: {code}"
    msg["From"] = settings.SMTP_USER
    msg["To"] = to_email
    msg.set_content(
        f"Hello {username},\n\n"
        f"Your 6-digit verification code for RAHIM AI is: {code}\n"
        f"This code expires in 5 minutes. Do not share it with anyone."
    )
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_APP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception:
        return False

def verify_otp(challenge_id: str, code: str) -> dict | None:
    entry = OTP_STORE.get(challenge_id)
    if not entry:
        return None
    if int(time.time()) > entry["expires_at"]:
        OTP_STORE.pop(challenge_id, None)
        return None
    entry["attempts"] += 1
    if entry["attempts"] > 5:
        OTP_STORE.pop(challenge_id, None)
        return None
    if entry["code"] != code.strip():
        return None
    OTP_STORE.pop(challenge_id, None)
    return entry
