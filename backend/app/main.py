from pathlib import Path
import uuid
import asyncio
from typing import Dict, Any
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr
from .config import settings
from .security import (
    get_password_hash,
    verify_password,
    create_access_token,
    decode_access_token,
    issue_otp,
    verify_otp,
    record_audit,
    AUDIT_LOGS,
)
from .services import generate_self_hosted_reply

app = FastAPI(title=settings.APP_NAME, version="2.0.0")

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Seed owner account (RAHIMOO / rahimcsc456) and sample user store
USERS_DB: Dict[str, Dict[str, Any]] = {
    settings.OWNER_USERNAME: {
        "username": settings.OWNER_USERNAME,
        "email": settings.OWNER_GMAIL,
        "password_hash": get_password_hash(settings.OWNER_PASSWORD),
        "tier": "ultra",
        "role": "owner",
        "is_active": True,
    }
}

class RegisterRequest(BaseModel):
    username: str
    email: EmailStr
    password: str

class LoginRequest(BaseModel):
    identifier: str  # username or email
    password: str

class OtpVerifyRequest(BaseModel):
    challenge_id: str
    code: str

class ChatRequest(BaseModel):
    prompt: str
    tier: str = "pro"
    web_search: bool = True
    deep_reasoning: bool = False

class OwnerUpdateUserRequest(BaseModel):
    username: str
    tier: str | None = None
    is_active: bool | None = None

def get_current_user(authorization: str | None = Header(default=None)) -> Dict[str, Any]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing authentication token")
    token = authorization.split(" ", 1)[1].strip()
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    username = payload.get("sub")
    user = USERS_DB.get(username)
    if not user or not user.get("is_active", True):
        raise HTTPException(status_code=403, detail="Account inactive or not found")
    return user

def require_owner(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if user.get("role") != "owner" or user.get("username") != settings.OWNER_USERNAME:
        raise HTTPException(status_code=403, detail="Forbidden")
    return user

def _serve_html_file(filename: str) -> HTMLResponse:
    file_path = STATIC_DIR / filename
    if file_path.exists():
        return HTMLResponse(content=file_path.read_text(encoding="utf-8"))
    return HTMLResponse(
        status_code=404,
        content=f"<h2>Ø§ÙÙÙÙ {filename} ØºÙØ± ÙÙØ¬ÙØ¯ Ø¯Ø§Ø®Ù backend/app/static/</h2>",
    )

@app.get("/", response_class=HTMLResponse)
def root_page():
    return _serve_html_file("index.html")

@app.get("/index.html", response_class=HTMLResponse)
def index_html_page():
    return _serve_html_file("index.html")

@app.get("/chat", response_class=HTMLResponse)
@app.get("/chat.html", response_class=HTMLResponse)
def chat_page():
    return _serve_html_file("chat.html")

@app.get("/auth", response_class=HTMLResponse)
@app.get("/auth.html", response_class=HTMLResponse)
def auth_page():
    return _serve_html_file("auth.html")

@app.get("/system", response_class=HTMLResponse)
@app.get("/system.html", response_class=HTMLResponse)
def system_page():
    return _serve_html_file("system.html")

@app.get("/styles.css")
def styles_css_route():
    css_file = STATIC_DIR / "styles.css"
    if css_file.exists():
        return FileResponse(css_file, media_type="text/css; charset=utf-8")
    raise HTTPException(status_code=404, detail="styles.css not found")

@app.get("/app.js")
def app_js_route():
    js_file = STATIC_DIR / "app.js"
    if js_file.exists():
        return FileResponse(js_file, media_type="application/javascript; charset=utf-8")
    raise HTTPException(status_code=404, detail="app.js not found")

@app.get("/health")
def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "version": "2.0.0"}

@app.post("/auth/register")
async def register_user(req: RegisterRequest):
    uname = req.username.strip()
    if not uname:
        raise HTTPException(status_code=400, detail="Username is required")
    if uname in USERS_DB:
        raise HTTPException(status_code=400, detail="Username already exists")
    for existing in USERS_DB.values():
        if existing["email"].lower() == str(req.email).lower():
            raise HTTPException(status_code=400, detail="Email already registered")

    USERS_DB[uname] = {
        "username": uname,
        "email": str(req.email),
        "password_hash": get_password_hash(req.password),
        "tier": "lite",
        "role": "user",
        "is_active": True,
    }
    challenge_id = str(uuid.uuid4())
    dev_otp = await asyncio.to_thread(issue_otp, challenge_id, str(req.email), uname, "user")
    return {
        "status": "otp_required",
        "challenge_id": challenge_id,
        "masked_email": str(req.email),
        "dev_otp_preview": dev_otp,
    }

@app.post("/auth/login")
async def login_user(req: LoginRequest):
    ident = req.identifier.strip()
    matched_user = None
    for u in USERS_DB.values():
        if u["username"] == ident or u["email"].lower() == ident.lower():
            matched_user = u
            break

    if not matched_user or not verify_password(req.password, matched_user["password_hash"]):
        record_audit("LOGIN_FAILED", ident, "Invalid credentials")
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if not matched_user.get("is_active", True):
        record_audit("LOGIN_BLOCKED", matched_user["username"], "Account suspended")
        raise HTTPException(status_code=403, detail="Account suspended")

    challenge_id = str(uuid.uuid4())
    dev_otp = await asyncio.to_thread(
        issue_otp,
        challenge_id,
        matched_user["email"],
        matched_user["username"],
        matched_user["role"],
    )
    return {
        "status": "otp_required",
        "challenge_id": challenge_id,
        "message": "6-digit verification code sent to Gmail",
        "dev_otp_preview": dev_otp,
    }

@app.post("/auth/verify-otp")
def verify_login_otp(req: OtpVerifyRequest):
    verified = verify_otp(req.challenge_id, req.code)
    if not verified:
        record_audit("OTP_FAILED", "unknown", f"Challenge {req.challenge_id}")
        raise HTTPException(status_code=400, detail="Invalid or expired 6-digit OTP")

    uname = verified["username"]
    user = USERS_DB.get(uname)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    token = create_access_token({"sub": uname, "role": user["role"], "tier": user["tier"]})
    record_audit("LOGIN_SUCCESS", uname, f"Verified via 6-digit OTP (role={user['role']})")

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "username": user["username"],
            "email": user["email"],
            "tier": user["tier"],
            "is_owner": user["role"] == "owner",
        },
    }

@app.post("/chat/completions")
async def chat_completions(req: ChatRequest, user: Dict[str, Any] = Depends(get_current_user)):
    effective_tier = req.tier if user.get("role") == "owner" else user.get("tier", "lite")
    result = await generate_self_hosted_reply(
        prompt=req.prompt,
        tier=effective_tier,
        web_search=req.web_search,
        deep_reasoning=req.deep_reasoning,
    )
    return result

@app.get("/owner/overview")
def owner_overview(_: Dict[str, Any] = Depends(require_owner)):
    safe_users = [
        {
            "username": u["username"],
            "email": u["email"],
            "tier": u["tier"],
            "role": u["role"],
            "is_active": u["is_active"],
        }
        for u in USERS_DB.values()
    ]
    return {
        "users": safe_users,
        "audit_logs": list(reversed(AUDIT_LOGS[-50:])),
    }

@app.post("/owner/users/update")
def owner_update_user(req: OwnerUpdateUserRequest, owner: Dict[str, Any] = Depends(require_owner)):
    target = USERS_DB.get(req.username)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if req.tier in ("lite", "pro", "ultra"):
        target["tier"] = req.tier
    if req.is_active is not None and target["username"] != settings.OWNER_USERNAME:
        target["is_active"] = req.is_active
    record_audit("OWNER_UPDATE_USER", owner["username"], f"Updated {req.username}: {req.model_dump()}")
    return {"status": "updated", "user": target["username"], "tier": target["tier"], "is_active": target["is_active"]}
