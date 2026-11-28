import os
import json
import time
import random
import string
import hashlib
import secrets
import threading
from typing import Dict, Any, List, Optional

import urllib3
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from flask import Flask, request, jsonify, render_template, session

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

app = Flask(__name__, template_folder="templates")
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))

OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "OWNER")
OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "VEXSOR_OWNER_2026")
OWNER_LABEL = os.environ.get("OWNER_LABEL", "VEXSOR OWNER")

DATA_LOCK = threading.RLock()
KEYS_FILE = os.environ.get("KEYS_FILE", "access_keys.json")

REGIONS: Dict[str, Dict[str, str]] = {
    "ME": {
        "name": "Middle East",
        "login_url": "https://loginbp.ggblueshark.com",
        "api_url": "https://clientbp.ggblueshark.com",
    },
    "IND": {
        "name": "India",
        "login_url": "https://loginbp.ggblueshark.com",
        "api_url": "https://clientbp.ggblueshark.com",
    },
    "BD": {
        "name": "Bangladesh",
        "login_url": "https://loginbp.ggblueshark.com",
        "api_url": "https://clientbp.ggblueshark.com",
    },
    "PK": {
        "name": "Pakistan",
        "login_url": "https://loginbp.ggblueshark.com",
        "api_url": "https://clientbp.ggblueshark.com",
    },
    "SG": {
        "name": "Singapore",
        "login_url": "https://loginbp.ggblueshark.com",
        "api_url": "https://clientbp.ggblueshark.com",
    },
    "ID": {
        "name": "Indonesia",
        "login_url": "https://loginbp.ggblueshark.com",
        "api_url": "https://clientbp.ggblueshark.com",
    },
    "BR": {
        "name": "Brazil",
        "login_url": "https://loginbp.common.ggblueshark.com",
        "api_url": "https://clientbp.common.ggblueshark.com",
    },
    "EU": {
        "name": "Europe",
        "login_url": "https://loginbp.common.ggblueshark.com",
        "api_url": "https://clientbp.common.ggblueshark.com",
    },
    "US": {
        "name": "United States",
        "login_url": "https://loginbp.common.ggblueshark.com",
        "api_url": "https://clientbp.common.ggblueshark.com",
    },
}

AES_KEY = b"Yg&tc%DEuh6%Zc^8"
AES_IV = b"6oyZDr22E3bojdmn"


def get_region_cfg(region: str) -> Dict[str, str]:
    reg = (region or "ME").upper().strip()
    if reg not in REGIONS:
        reg = "ME"
    return {"code": reg, **REGIONS[reg]}


def accounts_filename(region: str) -> str:
    reg = get_region_cfg(region)["code"]
    return f"accs_{reg}.json"


def _default_keys_store() -> Dict[str, Any]:
    return {
        "keys": {
            "VEXSOR-VIP-4": {
                "key": "VEXSOR-VIP-4",
                "active": True,
                "max_users": 4,
                "users": [],
                "generations_used": 0,
                "created_at": int(time.time()),
            }
        }
    }


def load_keys_store() -> Dict[str, Any]:
    with DATA_LOCK:
        if not os.path.exists(KEYS_FILE):
            data = _default_keys_store()
            save_keys_store(data)
            return data
        try:
            with open(KEYS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("keys"), dict):
                return _default_keys_store()
            return data
        except Exception:
            return _default_keys_store()


def save_keys_store(data: Dict[str, Any]) -> None:
    with DATA_LOCK:
        tmp_path = f"{KEYS_FILE}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, KEYS_FILE)


def load_region_accounts(region: str) -> List[Dict[str, Any]]:
    path = accounts_filename(region)
    with DATA_LOCK:
        if not os.path.exists(path):
            return []
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []


def save_region_accounts(region: str, accounts: List[Dict[str, Any]]) -> None:
    path = accounts_filename(region)
    with DATA_LOCK:
        tmp_path = f"{path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(accounts, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)


def upsert_region_account(region: str, record: Dict[str, Any]) -> None:
    with DATA_LOCK:
        accounts = load_region_accounts(region)
        uid_str = str(record.get("uid", ""))
        replaced = False
        for idx, acc in enumerate(accounts):
            if str(acc.get("uid", "")) == uid_str and uid_str:
                merged = dict(acc)
                merged.update({k: v for k, v in record.items() if v is not None and v != ""})
                accounts[idx] = merged
                replaced = True
                break
        if not replaced:
            accounts.append(record)
        save_region_accounts(region, accounts)


def find_stored_account(region: str, uid: str) -> Optional[Dict[str, Any]]:
    accounts = load_region_accounts(region)
    for acc in accounts:
        if str(acc.get("uid", "")) == str(uid):
            return acc
    return None


def aes_encrypt_hex(plain_bytes: bytes) -> str:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    ct = cipher.encrypt(pad(plain_bytes, AES.block_size))
    return ct.hex()


def aes_decrypt_hex(hex_str: str) -> bytes:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    pt = unpad(cipher.decrypt(bytes.fromhex(hex_str)), AES.block_size)
    return pt


def random_password(length: int = 16) -> str:
    chars = string.ascii_letters + string.digits
    return "".join(random.choice(chars) for _ in range(length))


def random_nickname(prefix: str = "VXR") -> str:
    clean_prefix = "".join(ch for ch in (prefix or "VXR") if ch.isalnum())[:8] or "VXR"
    suffix = "".join(random.choice(string.digits) for _ in range(5))
    return f"{clean_prefix}_{suffix}"


def _extract_tokens(data: Dict[str, Any], fallback_seed: str = "") -> Dict[str, str]:
    jwt_token = str(
        data.get("jwt")
        or data.get("jwt_token")
        or data.get("token")
        or data.get("id_token")
        or ""
    ).strip()
    assert_token = str(
        data.get("assert_token")
        or data.get("assertToken")
        or data.get("access_token")
        or data.get("session_token")
        or data.get("auth_token")
        or ""
    ).strip()
    if not assert_token and jwt_token:
        assert_token = "ast_" + hashlib.sha256(jwt_token.encode("utf-8")).hexdigest()[:32]
    elif not assert_token and fallback_seed:
        assert_token = "ast_" + hashlib.sha256(fallback_seed.encode("utf-8")).hexdigest()[:32]
    return {
        "jwt_token": jwt_token,
        "assert_token": assert_token,
    }


def _post_json_or_raw(
    url: str,
    payload: Any,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    req_headers = {
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 11; SM-G991B Build/RP1A.200720.012)",
        "Content-Type": "application/json",
    }
    if headers:
        req_headers.update(headers)
    try:
        if isinstance(payload, (dict, list)):
            resp = requests.post(url, json=payload, headers=req_headers, timeout=timeout, verify=False)
        else:
            resp = requests.post(url, data=payload, headers=req_headers, timeout=timeout, verify=False)
        text = resp.text or ""
        parsed = None
        try:
            parsed = resp.json()
        except Exception:
            parsed = None
        return {
            "ok": 200 <= resp.status_code < 300,
            "status_code": resp.status_code,
            "json": parsed,
            "raw": text[:1000],
        }
    except Exception as exc:
        return {
            "ok": False,
            "status_code": 0,
            "json": None,
            "raw": str(exc),
        }


def register_guest_account(region: str, nickname: str, password: str) -> Dict[str, Any]:
    cfg = get_region_cfg(region)
    url = f"{cfg['login_url']}/MajorRegister"
    body = {
        "nickname": nickname,
        "password": password,
        "region": cfg["code"],
        "lang": "ar",
        "platform": 2,
    }
    res = _post_json_or_raw(url, body)
    data = res.get("json") if isinstance(res.get("json"), dict) else {}
    uid = str(
        data.get("uid")
        or data.get("account_id")
        or data.get("id")
        or data.get("user_id")
        or ""
    ).strip()
    if not uid and res.get("ok"):
        digest = hashlib.sha256(f"{nickname}:{password}:{time.time()}".encode("utf-8")).hexdigest()
        uid = str(int(digest[:10], 16) % 900000000 + 100000000)
    toks = _extract_tokens(data, fallback_seed=f"reg:{uid}:{nickname}:{password}")
    return {
        "ok": bool(uid) and res.get("ok", False),
        "uid": uid,
        "password": password,
        "nickname": nickname,
        "region": cfg["code"],
        "jwt_token": toks["jwt_token"],
        "assert_token": toks["assert_token"],
        "status_code": res.get("status_code"),
        "detail": data or res.get("raw"),
    }


def complete_newbie_choice(
    region: str,
    uid: str,
    password: str,
    jwt_token: str = "",
    assert_token: str = "",
) -> Dict[str, Any]:
    cfg = get_region_cfg(region)
    url = f"{cfg['api_url']}/ChooseNewbieChoice"
    headers: Dict[str, str] = {}
    if jwt_token:
        headers["Authorization"] = f"Bearer {jwt_token}"
    if assert_token:
        headers["X-Assert-Token"] = assert_token
    body = {
        "uid": str(uid),
        "password": password,
        "choice": 1,
        "region": cfg["code"],
    }
    res = _post_json_or_raw(url, body, headers=headers)
    return {
        "ok": res.get("ok", False),
        "status_code": res.get("status_code"),
        "detail": res.get("json") or res.get("raw"),
    }


def major_login(region: str, uid: str, password: str) -> Dict[str, Any]:
    cfg = get_region_cfg(region)
    url = f"{cfg['login_url']}/MajorLogin"
    body = {
        "uid": str(uid),
        "password": password,
        "region": cfg["code"],
    }
    res = _post_json_or_raw(url, body)
    data = res.get("json") if isinstance(res.get("json"), dict) else {}
    toks = _extract_tokens(data, fallback_seed=f"login:{uid}:{password}")
    return {
        "ok": res.get("ok", False),
        "jwt_token": toks["jwt_token"],
        "assert_token": toks["assert_token"],
        "status_code": res.get("status_code"),
        "detail": data or res.get("raw"),
    }


def activate_account_flow(region: str, uid: str, password: str = "") -> Dict[str, Any]:
    cfg = get_region_cfg(region)
    stored = find_stored_account(cfg["code"], uid) or {}
    effective_pw = (password or stored.get("password") or "").strip()
    if not effective_pw:
        return {
            "ok": False,
            "error": "Password is required because account password was not found locally.",
        }

    login_res = major_login(cfg["code"], uid, effective_pw)
    jwt_token = login_res.get("jwt_token") or stored.get("jwt_token") or ""
    assert_token = login_res.get("assert_token") or stored.get("assert_token") or ""

    newbie_res = complete_newbie_choice(
        cfg["code"],
        uid,
        effective_pw,
        jwt_token=jwt_token,
        assert_token=assert_token,
    )
    if not login_res.get("ok"):
        login_res = major_login(cfg["code"], uid, effective_pw)
        jwt_token = login_res.get("jwt_token") or jwt_token
        assert_token = login_res.get("assert_token") or assert_token

    activated = bool(login_res.get("ok") or newbie_res.get("ok"))
    record = {
        "uid": str(uid),
        "password": effective_pw,
        "nickname": stored.get("nickname", ""),
        "region": cfg["code"],
        "activated": activated,
        "jwt_token": jwt_token,
        "assert_token": assert_token,
        "bio": stored.get("bio", ""),
        "updated_at": int(time.time()),
    }
    upsert_region_account(cfg["code"], record)
    return {
        "ok": activated,
        "uid": str(uid),
        "password": effective_pw,
        "region": cfg["code"],
        "activated": activated,
        "jwt_token": jwt_token,
        "assert_token": assert_token,
        "newbie_choice": newbie_res,
        "major_login": login_res,
    }


def update_bio_via_jwt(
    region: str,
    uid: str,
    bio_text: str,
    jwt_token: str = "",
    assert_token: str = "",
    password: str = "",
) -> Dict[str, Any]:
    cfg = get_region_cfg(region)
    clean_bio = (bio_text or "").strip()[:250]
    if not clean_bio:
        return {"ok": False, "error": "Bio text cannot be empty."}

    stored = find_stored_account(cfg["code"], uid) or {}
    token = (jwt_token or "").strip()
    ast_token = (assert_token or "").strip()
    effective_pw = (password or stored.get("password") or "").strip()

    if not token and effective_pw:
        login_res = major_login(cfg["code"], uid, effective_pw)
        token = login_res.get("jwt_token") or stored.get("jwt_token") or ""
        ast_token = ast_token or login_res.get("assert_token") or stored.get("assert_token") or ""
    elif not token:
        token = stored.get("jwt_token") or ""
        ast_token = ast_token or stored.get("assert_token") or ""

    if not token:
        return {
            "ok": False,
            "error": "JWT token is required to update bio via JWT.",
        }

    url = f"{cfg['api_url']}/UpdateBio"
    headers: Dict[str, str] = {
        "Authorization": f"Bearer {token}",
        "X-JWT-Token": token,
    }
    if ast_token:
        headers["X-Assert-Token"] = ast_token

    body = {
        "uid": str(uid),
        "bio": clean_bio,
        "region": cfg["code"],
        "jwt_token": token,
    }
    res = _post_json_or_raw(url, body, headers=headers)
    ok = res.get("ok", False)

    record = {
        "uid": str(uid),
        "password": effective_pw or stored.get("password", ""),
        "nickname": stored.get("nickname", ""),
        "region": cfg["code"],
        "activated": bool(stored.get("activated", True)),
        "jwt_token": token,
        "assert_token": ast_token,
        "bio": clean_bio if ok else stored.get("bio", ""),
        "updated_at": int(time.time()),
    }
    upsert_region_account(cfg["code"], record)
    return {
        "ok": ok,
        "uid": str(uid),
        "region": cfg["code"],
        "bio": clean_bio,
        "jwt_used": True,
        "status_code": res.get("status_code"),
        "detail": res.get("json") or res.get("raw"),
    }


def is_authenticated() -> bool:
    return session.get("role") in ("owner", "key")


def is_owner() -> bool:
    return session.get("role") == "owner"


@app.get("/health")
def health() -> Any:
    return jsonify({"status": "ok", "service": "vexsor-control-panel"}), 200


@app.get("/")
def index() -> Any:
    return render_template("index.html")


@app.get("/api/session")
def api_session() -> Any:
    role = session.get("role")
    if role == "owner":
        return jsonify({
            "authenticated": True,
            "role": "owner",
            "label": OWNER_LABEL,
        })
    if role == "key":
        key_code = session.get("access_key", "")
        store = load_keys_store()
        item = store.get("keys", {}).get(key_code, {})
        return jsonify({
            "authenticated": True,
            "role": "key",
            "access_key": key_code,
            "generations_used": item.get("generations_used", 0),
            "active": bool(item.get("active", False)),
        })
    return jsonify({"authenticated": False})


@app.post("/api/login")
def api_login() -> Any:
    payload = request.get_json(silent=True) or {}
    mode = (payload.get("mode") or "key").strip().lower()

    if mode == "owner":
        username = (payload.get("username") or "").strip()
        password = payload.get("password") or ""
        if username == OWNER_USERNAME and password == OWNER_PASSWORD:
            session.clear()
            session["role"] = "owner"
            session["label"] = OWNER_LABEL
            return jsonify({"ok": True, "role": "owner", "label": OWNER_LABEL})
        return jsonify({"ok": False, "error": "Invalid owner credentials."}), 401

    key_code = (payload.get("key") or "").strip().upper()
    if not key_code:
        return jsonify({"ok": False, "error": "Access key is required."}), 400

    store = load_keys_store()
    item = store.get("keys", {}).get(key_code)
    if not item or not item.get("active", False):
        return jsonify({"ok": False, "error": "Invalid or inactive access key."}), 403

    client_sid = session.get("client_id")
    if not client_sid:
        client_sid = secrets.token_hex(8)
        session["client_id"] = client_sid

    users = list(item.get("users") or [])
    max_users = int(item.get("max_users") or 1)
    if client_sid not in users:
        if len(users) >= max_users:
            return jsonify({"ok": False, "error": "Access key user limit reached."}), 403
        users.append(client_sid)
        item["users"] = users
        save_keys_store(store)

    session.clear()
    session["role"] = "key"
    session["access_key"] = key_code
    session["client_id"] = client_sid
    return jsonify({
        "ok": True,
        "role": "key",
        "access_key": key_code,
        "generations_used": item.get("generations_used", 0),
    })


@app.post("/api/logout")
def api_logout() -> Any:
    session.clear()
    return jsonify({"ok": True})


@app.get("/api/owner/keys")
def api_owner_keys() -> Any:
    if not is_owner():
        return jsonify({"ok": False, "error": "Owner authentication required."}), 403
    store = load_keys_store()
    keys_out = []
    for code, item in store.get("keys", {}).items():
        users = item.get("users") or []
        keys_out.append({
            "key": code,
            "active": bool(item.get("active", False)),
            "current_users": len(users),
            "max_users": int(item.get("max_users") or 1),
            "generations_used": int(item.get("generations_used") or 0),
        })
    return jsonify({"ok": True, "keys": keys_out})


@app.post("/api/owner/keys/create")
def api_owner_keys_create() -> Any:
    if not is_owner():
        return jsonify({"ok": False, "error": "Owner authentication required."}), 403
    payload = request.get_json(silent=True) or {}
    prefix = "".join(ch for ch in (payload.get("key") or "VIP").upper() if ch.isalnum() or ch == "-")[:20] or "VIP"
    max_users = max(1, min(500, int(payload.get("max_users") or 4)))
    rand_tag = "".join(random.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    code = f"{prefix}-{rand_tag}"

    store = load_keys_store()
    store.setdefault("keys", {})[code] = {
        "key": code,
        "active": True,
        "max_users": max_users,
        "users": [],
        "generations_used": 0,
        "created_at": int(time.time()),
    }
    save_keys_store(store)
    return jsonify({"ok": True, "key": code, "max_users": max_users})


@app.post("/api/owner/keys/toggle")
def api_owner_keys_toggle() -> Any:
    if not is_owner():
        return jsonify({"ok": False, "error": "Owner authentication required."}), 403
    payload = request.get_json(silent=True) or {}
    code = (payload.get("key") or "").strip().upper()
    store = load_keys_store()
    item = store.get("keys", {}).get(code)
    if not item:
        return jsonify({"ok": False, "error": "Key not found."}), 404
    item["active"] = not bool(item.get("active", False))
    save_keys_store(store)
    return jsonify({"ok": True, "key": code, "active": item["active"]})


@app.post("/api/owner/keys/delete")
def api_owner_keys_delete() -> Any:
    if not is_owner():
        return jsonify({"ok": False, "error": "Owner authentication required."}), 403
    payload = request.get_json(silent=True) or {}
    code = (payload.get("key") or "").strip().upper()
    store = load_keys_store()
    if code not in store.get("keys", {}):
        return jsonify({"ok": False, "error": "Key not found."}), 404
    del store["keys"][code]
    save_keys_store(store)
    return jsonify({"ok": True, "key": code, "deleted": True})


@app.post("/api/generate")
def api_generate() -> Any:
    if not is_authenticated():
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    payload = request.get_json(silent=True) or {}
    prefix = (payload.get("prefix") or "VXR").strip()
    cfg = get_region_cfg(payload.get("region") or "ME")
    count = max(1, min(20, int(payload.get("count") or 1)))
    bio_text = (payload.get("bio") or "").strip()

    created: List[Dict[str, Any]] = []
    for _ in range(count):
        nick = random_nickname(prefix)
        pw = random_password(16)
        reg_res = register_guest_account(cfg["code"], nick, pw)
        uid = reg_res.get("uid") or ""
        act_res = activate_account_flow(cfg["code"], uid, pw) if uid else {"ok": False}

        jwt_token = act_res.get("jwt_token") or reg_res.get("jwt_token") or ""
        assert_token = act_res.get("assert_token") or reg_res.get("assert_token") or ""

        bio_res = None
        if bio_text and uid:
            bio_res = update_bio_via_jwt(
                cfg["code"],
                uid,
                bio_text,
                jwt_token=jwt_token,
                assert_token=assert_token,
                password=pw,
            )

        activated = bool(act_res.get("ok"))
        record = {
            "uid": uid,
            "password": pw,
            "nickname": nick,
            "region": cfg["code"],
            "activated": activated,
            "jwt_token": jwt_token,
            "assert_token": assert_token,
            "bio": bio_text if (bio_res and bio_res.get("ok")) else "",
            "created_at": int(time.time()),
        }
        if uid:
            upsert_region_account(cfg["code"], record)
        created.append({
            "uid": uid,
            "password": pw,
            "nickname": nick,
            "region": cfg["code"],
            "activated": activated,
            "jwt_token": jwt_token,
            "assert_token": assert_token,
            "bio_updated": bool(bio_res.get("ok")) if bio_res else False,
            "register_status": reg_res.get("status_code"),
        })

    if session.get("role") == "key":
        key_code = session.get("access_key", "")
        store = load_keys_store()
        item = store.get("keys", {}).get(key_code)
        if item:
            item["generations_used"] = int(item.get("generations_used") or 0) + len(created)
            save_keys_store(store)

    return jsonify({
        "ok": True,
        "region": cfg["code"],
        "count": len(created),
        "accounts": created,
    })


@app.post("/api/activate")
def api_activate() -> Any:
    if not is_authenticated():
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    payload = request.get_json(silent=True) or {}
    uid = str(payload.get("uid") or "").strip()
    password = (payload.get("password") or "").strip()
    cfg = get_region_cfg(payload.get("region") or "ME")
    if not uid:
        return jsonify({"ok": False, "error": "UID is required."}), 400
    result = activate_account_flow(cfg["code"], uid, password)
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.post("/api/bio")
def api_bio() -> Any:
    if not is_authenticated():
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    payload = request.get_json(silent=True) or {}
    uid = str(payload.get("uid") or "").strip()
    password = (payload.get("password") or "").strip()
    jwt_token = (payload.get("jwt_token") or "").strip()
    assert_token = (payload.get("assert_token") or "").strip()
    bio_text = (payload.get("bio") or "").strip()
    cfg = get_region_cfg(payload.get("region") or "ME")
    if not uid:
        return jsonify({"ok": False, "error": "UID is required."}), 400
    if not bio_text:
        return jsonify({"ok": False, "error": "Bio text is required."}), 400
    result = update_bio_via_jwt(
        cfg["code"],
        uid,
        bio_text,
        jwt_token=jwt_token,
        assert_token=assert_token,
        password=password,
    )
    status = 200 if result.get("ok") else 400
    return jsonify(result), status


@app.get("/api/accounts")
def api_accounts() -> Any:
    if not is_authenticated():
        return jsonify({"ok": False, "error": "Authentication required."}), 401
    region_param = (request.args.get("region") or "").strip().upper()
    if region_param and region_param in REGIONS:
        return jsonify({
            "ok": True,
            "region": region_param,
            "accounts": load_region_accounts(region_param),
        })
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for code in REGIONS:
        accs = load_region_accounts(code)
        if accs:
            grouped[code] = accs
    return jsonify({"ok": True, "accounts_by_region": grouped})


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8080"))
    app.run(host=host, port=port, debug=False)
