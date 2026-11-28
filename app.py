#!/usr/bin/env python3
import os
import sys
import time
import json
import random
import codecs
import signal
import threading
import hashlib
import hmac
import urllib3
from datetime import datetime
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from flask import Flask, request, jsonify, render_template, render_template_string, session
import requests

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
ACCOUNTS_DIR = os.environ.get("VEXSOR_ACCOUNTS_DIR", os.path.join(BASE_DIR, "VEXSOR_ACCOUNTS"))
KEYS_FILE = os.environ.get("VEXSOR_KEYS_FILE", os.path.join(BASE_DIR, "access_keys.json"))

OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "OWNER")
OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "RAHIM@OWNER2026")

EXIT = False
SUCCESS_COUNT = 0
LOCK = threading.Lock()
_keys_lock = threading.RLock()

API_HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
API_SECRET_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
AES_KEY_G = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
AES_IV_G = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

RELEASE_VERSION = os.environ.get("FF_RELEASE_VERSION", "OB55")
CLIENT_VER_REG = os.environ.get("FF_CLIENT_VER_REG", "1.132.6")
CLIENT_VER_LOGIN = os.environ.get("FF_CLIENT_VER_LOGIN", "1.132.9")
LOGIN_HOST = os.environ.get("FF_LOGIN_HOST", "loginbp.ppmainecoonghj.com")
DEFAULT_CLIENT_HOST = os.environ.get("FF_CLIENT_HOST", "clientbp.ppmainecoonghj.com")

REGION_LANG = {
    "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
    "ME": "ar", "VN": "vi", "TW": "zh", "CIS": "ru", "TH": "th",
    "EU": "en", "US": "en", "SAC": "es", "LK": "en", "BR": "pt",
}
Garena = "xY4KOUB"


def sanitize_prefix(prefix):
    cleaned = "".join(ch for ch in str(prefix or "").strip() if ch.isascii() and ch.isalnum())
    return cleaned[:5] if cleaned else "VXR"


def safe_exit(signum=None, frame=None):
    global EXIT
    EXIT = True
    sys.exit(0)


signal.signal(signal.SIGINT, safe_exit)
signal.signal(signal.SIGTERM, safe_exit)


def _default_keys_data():
    return {
        "keys": {
            "RAHIM-VIP-4": {
                "max_users": 4,
                "used_users": [],
                "generations_used": 0,
                "active": True,
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
        }
    }


def save_keys_data_unlocked(data):
    os.makedirs(os.path.dirname(os.path.abspath(KEYS_FILE)), exist_ok=True)
    tmp_file = KEYS_FILE + ".tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, KEYS_FILE)


def load_keys_data():
    with _keys_lock:
        if not os.path.exists(KEYS_FILE):
            data = _default_keys_data()
            save_keys_data_unlocked(data)
            return data
        try:
            with open(KEYS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or not isinstance(data.get("keys"), dict):
                data = _default_keys_data()
            return data
        except Exception:
            return _default_keys_data()


def get_client_fingerprint():
    ua = request.headers.get("User-Agent", "")
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "")
    first_ip = ip.split(",")[0].strip()
    return hashlib.sha256(f"{first_ip}|{ua}".encode("utf-8")).hexdigest()[:16]


def current_session_info():
    role = session.get("role")
    if role == "owner":
        return {"authenticated": True, "role": "owner", "label": OWNER_USERNAME}
    if role == "user":
        code = (session.get("access_key") or "").strip().upper()
        data = load_keys_data()
        entry = data["keys"].get(code)
        if entry and entry.get("active", True):
            max_u = int(entry.get("max_users", 1))
            used_u = entry.get("used_users") or []
            return {
                "authenticated": True,
                "role": "user",
                "access_key": code,
                "max_users": max_u,
                "current_users": len(used_u),
                "remaining_slots": max(0, max_u - len(used_u)),
                "generations_used": int(entry.get("generations_used", 0)),
            }
        session.clear()
    return {"authenticated": False, "role": None}


def encode_varint(n):
    if n < 0:
        return b""
    result = []
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            byte |= 0x80
        result.append(byte)
        if not n:
            break
    return bytes(result)


def create_proto_field(field_num, value):
    if isinstance(value, bool):
        return encode_varint((field_num << 3) | 0) + encode_varint(1 if value else 0)
    elif isinstance(value, int):
        return encode_varint((field_num << 3) | 0) + encode_varint(value)
    elif isinstance(value, (str, bytes)):
        encoded_val = value.encode() if isinstance(value, str) else value
        return encode_varint((field_num << 3) | 2) + encode_varint(len(encoded_val)) + encoded_val
    return b""


def build_proto(fields):
    return b"".join(create_proto_field(k, v) for k, v in fields.items())


def read_varint(data, pos):
    result = 0
    shift = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, pos


def parse_protobuf(data):
    fields = {}
    pos = 0
    n = len(data)
    while pos < n:
        try:
            key, pos = read_varint(data, pos)
        except Exception:
            break
        fn = key >> 3
        wt = key & 0x07
        try:
            if wt == 0:
                val, pos = read_varint(data, pos)
            elif wt == 2:
                ln, pos = read_varint(data, pos)
                val = data[pos:pos + ln]
                pos += ln
            elif wt == 5:
                val = data[pos:pos + 4]
                pos += 4
            elif wt == 1:
                val = data[pos:pos + 8]
                pos += 8
            else:
                break
        except Exception:
            break
        fields.setdefault(fn, []).append(val)
    return fields


def encrypt_api(plain_bytes):
    cipher = AES.new(AES_KEY_G, AES_MODE_CBC, AES_IV_G)
    return cipher.encrypt(pad(plain_bytes, 16))


def _region_file(region):
    os.makedirs(ACCOUNTS_DIR, exist_ok=True)
    return os.path.join(ACCOUNTS_DIR, f"accs_{str(region or 'ME').upper()}.json")


def load_accounts_by_region(region=None):
    os.makedirs(ACCOUNTS_DIR, exist_ok=True)
    results = []
    if region:
        files = [f"accs_{region.upper()}.json"]
    else:
        files = [f for f in os.listdir(ACCOUNTS_DIR) if f.startswith("accs_") and f.endswith(".json")]
    for fname in sorted(files):
        fpath = os.path.join(ACCOUNTS_DIR, fname)
        if not os.path.exists(fpath):
            continue
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict):
                            results.append(item)
        except Exception:
            pass
    return results


def save_account_to_json(account_data):
    try:
        with LOCK:
            region = account_data.get("region", "ME").upper()
            filename = _region_file(region)
            accounts = []
            if os.path.exists(filename):
                with open(filename, "r", encoding="utf-8") as f:
                    try:
                        accounts = json.load(f)
                        if not isinstance(accounts, list):
                            accounts = []
                    except Exception:
                        accounts = []

            updated = False
            for idx, existing in enumerate(accounts):
                if str(existing.get("uid")) == str(account_data.get("uid")):
                    accounts[idx] = account_data
                    updated = True
                    break
            if not updated:
                accounts.append(account_data)

            with open(filename, "w", encoding="utf-8") as f:
                json.dump(accounts, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def update_account_record(uid, updates):
    with LOCK:
        os.makedirs(ACCOUNTS_DIR, exist_ok=True)
        for fname in os.listdir(ACCOUNTS_DIR):
            if not (fname.startswith("accs_") and fname.endswith(".json")):
                continue
            fpath = os.path.join(ACCOUNTS_DIR, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    accounts = json.load(f)
                if not isinstance(accounts, list):
                    continue
                changed = False
                for acc in accounts:
                    if str(acc.get("uid")) == str(uid):
                        acc.update(updates)
                        changed = True
                if changed:
                    with open(fpath, "w", encoding="utf-8") as f:
                        json.dump(accounts, f, indent=2, ensure_ascii=False)
                    return True
            except Exception:
                pass
    return False


def generate_password():
    return hashlib.sha256(os.urandom(24)).hexdigest()[:16].upper()


def build_login_payload(access_token, open_id, region, lang):
    PyL = {
        3: datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        4: "free fire",
        5: 1,
        7: CLIENT_VER_LOGIN,
        8: "Android OS 14 / API-34 (UP1A.231005.007/V816.0.15.0.UNQMIXM)",
        9: "Handheld",
        10: "WIFI",
        11: "CarrierDataNetwork",
        12: 1666,
        13: 750,
        14: "352",
        15: "ARM64 FP ASIMD AES | 2400 | 8",
        16: 5563,
        17: "Mali-G57 MC2",
        18: "OpenGL ES 3.2",
        19: "Google|9cc73f7a-91f6-40f6-87ec-5b67e597eb8c",
        20: f"{random.randint(1, 223)}.{random.randint(1, 255)}.{random.randint(1, 255)}.{random.randint(1, 255)}",
        21: lang,
        22: open_id,
        23: "8",
        24: "Handheld",
        25: "Xiaomi 2312DRAABI",
        26: region,
        29: access_token,
        30: 1,
        41: "WIFI",
        42: "Cellular",
        57: "7428b253defc164018c604a1ebbfebdf",
        60: 109685,
        61: 58294,
        62: 797,
        63: 18000,
        64: 58818,
        65: 109685,
        66: 58818,
        67: 109685,
        73: 2,
        74: "/data/app/~~cqQgpdMykLQEM3odipXatw==/com.dts.freefireth-G6e5yOt1dtuXG5Ambhj18g==/lib/arm64",
        76: 1,
        77: "b8e0cd5e295eee42f5860d3c86e483dd|/data/app/~~cqQgpdMykLQEM3odipXatw==/com.dts.freefireth-G6e5yOt1dtuXG5Ambhj18g==/base.apk",
        78: 3,
        79: 2,
        81: "64",
        83: "2019121229",
        85: 3,
        86: "OpenGLES2",
        87: 4095,
        88: 8,
        89: b"FwQVTgUPX1UaUllDDwcWCRBpWAUOUgsvA1snWlBaO1kFYg==",
        90: "City",
        91: "C",
        92: 8043,
        93: "android",
        94: "KqsHT4XbSZhqerDNUhjbS3DxG/4+I62zQU2tZFJN91kBUICAlZ5yujshLKvjlk/KiShfKfis8EeB1PMhFHIodWPncZC4fCHYF3TcTwNj95aWY/S3",
        95: 111207,
        96: '{"cur_rate":[60,90,120],"support_etc2":false}',
        97: 1,
        98: 1,
        99: "4",
        100: "4",
        102: "GQ]        e",
        103: 1,
        104: 45174,
        105: 1,
        106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
        107: "1.9393e7b8e53e8aeb",
    }
    return encrypt_api(build_proto(PyL))


def grant_guest_token(session, uid, password, region):
    payload_token = json.dumps(
        {
            "client_id": 100067,
            "client_secret": API_HEX_KEY,
            "client_type": 2,
            "device_id": "02-%s" % hashlib.md5(str(uid).encode()).hexdigest()[:36],
            "password": password,
            "response_type": "token",
            "uid": str(uid),
        },
        separators=(",", ":"),
    )
    headers_tok = {
        "User-Agent": f"GarenaMSDK/4.0.44(ASUS ;Android 13;en;{region};app 1.132.1 2019121229;)",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
        "Host": "100067.connect.garena.com",
    }
    resp_tok = session.post(
        "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant",
        headers=headers_tok,
        data=payload_token,
        timeout=15,
        verify=False,
    )
    if resp_tok.status_code != 200:
        raise RuntimeError(f"Token grant HTTP {resp_tok.status_code}")
    tok_json = resp_tok.json()
    if tok_json.get("code") != 0:
        raise RuntimeError(f"Token grant code={tok_json.get('code')} msg={tok_json.get('message')}")
    data = tok_json.get("data") or {}
    access_token = data.get("access_token")
    open_id = data.get("open_id")
    if not access_token or not open_id:
        raise RuntimeError("Missing access_token or open_id")
    return access_token, open_id


def send_newbie_choice(session, account_id, client_url, choice=3):
    plain = build_proto({1: int(account_id), 2: 1, 3: int(choice)})
    encrypted = encrypt_api(plain)
    headers = {
        "Host": LOGIN_HOST,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "X-GA-SV": str(int(time.time())),
        "Authorization": "Bearer",
        "X-GA": "v1 1",
        "ReleaseVersion": RELEASE_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
    }
    for base in [f"https://{LOGIN_HOST}", client_url]:
        try:
            r = session.post(f"{base}/ChooseNewbieChoice", headers=headers, data=encrypted, timeout=12, verify=False)
            if r.status_code == 200:
                return True
        except Exception:
            pass
    return False


def full_activate_account(access_token, open_id, region, lang, session=None):
    sess = session or requests.Session()
    try:
        login_payload = build_login_payload(access_token, open_id, region, lang)
        headers = {
            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "Accept-Encoding": "identity",
            "X-GA-SV": str(int(time.time())),
            "Authorization": "Bearer",
            "X-GA": "v1 1",
            "ReleaseVersion": RELEASE_VERSION,
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Unity-Version": "2018.4.12f1",
            "Host": LOGIN_HOST,
        }
        res = sess.post(
            f"https://{LOGIN_HOST}/MajorLogin",
            headers=headers,
            data=login_payload,
            verify=False,
            timeout=15,
        )
        if res.status_code != 200:
            return {"ok": False, "error": f"MajorLogin HTTP {res.status_code}"}

        body = res.content
        if len(body) > 64:
            try:
                if 8 not in parse_protobuf(body):
                    body = body[64:]
            except Exception:
                body = body[64:]

        parsed = parse_protobuf(body)
        jwt_raw = parsed.get(8)
        client_url_raw = parsed.get(10)

        if not jwt_raw:
            return {"ok": False, "error": "MajorLogin did not return JWT"}

        jwt = jwt_raw[0].decode(errors="ignore") if isinstance(jwt_raw[0], bytes) else str(jwt_raw[0])
        client_url = (
            client_url_raw[0].decode(errors="ignore")
            if client_url_raw and isinstance(client_url_raw[0], bytes)
            else f"https://{DEFAULT_CLIENT_HOST}"
        )
        if not client_url.startswith(("http://", "https://")):
            client_url = "https://" + client_url

        gl_headers = {
            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "X-GA-SV": str(int(time.time())),
            "Authorization": f"Bearer {jwt}",
            "X-GA": "v1 1",
            "ReleaseVersion": RELEASE_VERSION,
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Unity-Version": "2018.4.12f1",
        }
        gl_res = sess.post(
            f"{client_url}/GetLoginData",
            headers=gl_headers,
            data=login_payload,
            verify=False,
            timeout=15,
        )
        if gl_res.status_code != 200:
            return {"ok": False, "error": f"GetLoginData HTTP {gl_res.status_code}"}

        gl_parsed = parse_protobuf(gl_res.content)

        def gi(n):
            v = gl_parsed.get(n)
            if not v:
                return None
            return int(v[0]) if isinstance(v[0], int) else None

        account_id = gi(1) or gi(5)
        if not account_id:
            return {"ok": False, "error": "GetLoginData missing account_id"}

        send_newbie_choice(sess, account_id, client_url, choice=3)

        return {
            "ok": True,
            "account_id": str(account_id),
            "jwt_token": jwt,
            "client_url": client_url,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def set_account_bio(jwt_token, bio_text, client_url=None):
    try:
        payload = build_proto({
            2: 17,
            8: str(bio_text),
            9: 1,
        })
        encrypted_data = encrypt_api(payload)
        target_url = (client_url or f"https://{DEFAULT_CLIENT_HOST}").rstrip("/") + "/UpdateSocialBasicInfo"
        host_val = target_url.split("/")[2]

        headers = {
            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "Accept-Encoding": "deflate, gzip",
            "X-GA-SV": str(int(time.time())),
            "Authorization": f"Bearer {jwt_token}",
            "X-GA": "v1 1",
            "ReleaseVersion": RELEASE_VERSION,
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Unity-Version": "2018.4.12f1",
            "Host": host_val,
            "Connection": "Keep-Alive",
        }
        response = requests.post(
            target_url,
            headers=headers,
            data=encrypted_data,
            timeout=15,
            verify=False,
        )
        return response.status_code == 200
    except Exception:
        return False


def create_account(region, prefix, thread_id, bio_text=""):
    region = str(region or "ME").upper()
    if region not in REGION_LANG:
        region = "ME"
    lang = REGION_LANG.get(region, "en")
    clean_prefix = sanitize_prefix(prefix)

    max_attempts = 4
    last_err = "Unknown error"
    for attempt in range(max_attempts):
        try:
            sess = requests.Session()
            password = generate_password()
            payload_register = json.dumps(
                {"app_id": 100067, "client_type": 2, "password": password, "source": 2},
                separators=(",", ":"),
            )
            signature = hmac.new(API_SECRET_KEY.encode(), payload_register.encode(), hashlib.sha256).hexdigest()
            headers_reg = {
                "User-Agent": f"GarenaMSDK/4.0.44(ASUS ;Android 13;en;{region};app 1.132.1 2019121229;)",
                "Accept": "application/json",
                "Authorization": f"Signature {signature}",
                "Content-Type": "application/json; charset=utf-8",
                "Host": "100067.connect.garena.com",
            }
            resp_reg = sess.post(
                "https://100067.connect.garena.com/api/v2/oauth/guest:register",
                headers=headers_reg,
                data=payload_register,
                timeout=12,
                verify=False,
            )
            if resp_reg.status_code != 200:
                last_err = f"Register HTTP {resp_reg.status_code}"
                if resp_reg.status_code == 429:
                    time.sleep(2 ** attempt)
                continue

            reg_json = resp_reg.json()
            if reg_json.get("code") != 0:
                last_err = f"Register code={reg_json.get('code')}"
                continue

            uid = reg_json["data"]["uid"]
            access_token, open_id = grant_guest_token(sess, uid, password, region)

            keystream = [
                0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30,
                0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
                0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31,
                0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30,
            ]
            field = codecs.decode(
                "".join(chr(ord(open_id[i]) ^ keystream[i % len(keystream)]) for i in range(len(open_id)))
                .encode("unicode_escape")
                .decode("utf-8"),
                "unicode_escape",
            ).encode("latin1")

            number = random.randint(10, 999)
            name = f"{clean_prefix}{number}"

            proto_data = build_proto({
                1: name,
                2: access_token,
                3: open_id,
                5: 102000007,
                6: 4,
                7: 1,
                13: 1,
                14: field,
                15: lang,
                16: 1,
                17: 1,
                20: CLIENT_VER_REG,
                21: 1,
                22: bytes.fromhex(
                    "474752450101010067020000a6a42db7bc5516876af3d1ba4adc337bac558af092eb3757d59d65c9323bba42c6593a48b74f33b2b5b3dc45cbd7ac02040db58f394045be4835213e12c35e5566445a5224f39d205fcf91c0e6bec797e7b3968ac00e90d7500b5865828a9d6f2091c3070f5319a130748e407ed57e6638974670ac045631b3d08c310cf1256cebcf1aed2d97d177534603d1c95d9c5d698340e797e72aa7ecc67a33122e48b0dfda050a1649586aca5e979be1fd9d99f48cd8cf59630e0ff60f67d4ed2ec4e5e7475970449a6c06329009ee0ce2567892587675781a31e4bb2774403b2f78e9811df2cb397fa602572266747704c6258077910902eb7420bcb4ab743d1610cddba9019e7867aaad3aa7ba9b04968064a409b66733f9f78c566a25ff478cba37a2ffe23203d4b05bceef826f174b0be7912d19432cc759325251fa094d70693fb672d6f9e799284081b3adb541dd8f27ef80dcf1e7f0ff30f2fd976659457ce41e175a2d6301b777981ccc16b9a8247abaab8de0867836c27de0146fe4d0e1fd39b86ba51f0b58601cfcbd7f6f3451fe4184b26ed44ac2f6f7bb4ce5d9a80f88c2cbfe7553e5ab97c8b028ae16b4f70f037753b8c229a6e5e9038fcbb9b4c2abb954894f8f2faf177bfdaab3b0ed537156633621d16b62d58ba4ebe518997c33e2304976ba6af9df7e7e34302c7910ae559c7e3d20a30d71c14f85c0e86f26291bbf18c2d9dfe9a908592eea4523e6c1e5d9bb5abfbebfccd5c4e136f9be777723e932b06c029df5125191000c90fde62a8e5f8fceb28648f0c69ec3037d09302b2ade908a20dbd42761ca449b2743fc362649e16235769d9fbd7f87cd64972b58d69c0441abb5d22ddc6ed059f7ac1bdbfaef8c60e64631809c5e08c7cb4074c8ce6170d94b411604986be4ae163a"
                ),
            })

            encrypted_payload = encrypt_api(proto_data)
            headers_major = {
                "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                "Accept-Encoding": "identity",
                "X-GA-SV": str(int(time.time())),
                "Authorization": "Bearer",
                "X-GA": "v1 1",
                "ReleaseVersion": RELEASE_VERSION,
                "Content-Type": "application/x-www-form-urlencoded",
                "X-Unity-Version": "2018.4.12f1",
                "Host": LOGIN_HOST,
            }
            resp_major = sess.post(
                f"https://{LOGIN_HOST}/MajorRegister",
                headers=headers_major,
                data=encrypted_payload,
                verify=False,
                timeout=15,
            )
            if resp_major.status_code != 200:
                last_err = f"MajorRegister HTTP {resp_major.status_code}"
                continue

            login_res = full_activate_account(access_token, open_id, region, lang, session=sess)
            if not login_res.get("ok"):
                last_err = login_res.get("error", "Activation failed")
                continue

            bio_status = "none"
            applied_bio = ""
            if bio_text:
                ok_bio = set_account_bio(
                    login_res["jwt_token"],
                    bio_text,
                    client_url=login_res.get("client_url"),
                )
                bio_status = "ok" if ok_bio else "failed"
                applied_bio = bio_text if ok_bio else ""

            account_data = {
                "uid": int(uid),
                "password": password,
                "account_id": login_res["account_id"],
                "jwt_token": login_res["jwt_token"],
                "client_url": login_res.get("client_url", f"https://{DEFAULT_CLIENT_HOST}"),
                "name": name,
                "region": region,
                "activated": True,
                "Telegram": Garena,
                "bio": applied_bio,
                "bio_status": bio_status,
                "date_created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            save_account_to_json(account_data)
            return {"ok": True, "account": account_data}
        except Exception as e:
            last_err = str(e)
        time.sleep(0.3)
    return {"ok": False, "error": last_err}


def activate_existing_account(uid, password, region="ME"):
    region = str(region or "ME").upper()
    if region not in REGION_LANG:
        region = "ME"
    lang = REGION_LANG.get(region, "en")

    saved_match = None
    for acc in load_accounts_by_region(region):
        if str(acc.get("uid")) == str(uid):
            saved_match = acc
            break

    pwd = (password or (saved_match.get("password") if saved_match else "") or "").strip()
    if not uid or not pwd:
        return {"ok": False, "error": "UID and password are required"}

    try:
        sess = requests.Session()
        access_token, open_id = grant_guest_token(sess, uid, pwd, region)
        act_res = full_activate_account(access_token, open_id, region, lang, session=sess)
        if not act_res.get("ok"):
            return {"ok": False, "error": act_res.get("error", "Activation failed")}

        updates = {
            "account_id": act_res["account_id"],
            "jwt_token": act_res["jwt_token"],
            "client_url": act_res.get("client_url", f"https://{DEFAULT_CLIENT_HOST}"),
            "activated": True,
            "last_activated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        update_account_record(uid, updates)
        return {
            "ok": True,
            "uid": str(uid),
            "account_id": act_res["account_id"],
            "jwt_token": act_res["jwt_token"],
            "activated": True,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def update_bio_via_credentials(uid, password, bio_text, region="ME", jwt_token="", client_url=""):
    region = str(region or "ME").upper()
    if region not in REGION_LANG:
        region = "ME"
    lang = REGION_LANG.get(region, "en")
    bio_text = str(bio_text or "").strip()[:250]
    if not bio_text:
        return {"ok": False, "error": "Bio text is required"}

    token = (jwt_token or "").strip()
    c_url = (client_url or "").strip()

    if not token:
        saved_match = None
        for acc in load_accounts_by_region(region):
            if str(acc.get("uid")) == str(uid):
                saved_match = acc
                break
        pwd = (password or (saved_match.get("password") if saved_match else "") or "").strip()
        if not uid or not pwd:
            return {"ok": False, "error": "Provide UID + Password or a valid JWT token"}

        sess = requests.Session()
        access_token, open_id = grant_guest_token(sess, uid, pwd, region)
        act_res = full_activate_account(access_token, open_id, region, lang, session=sess)
        if not act_res.get("ok"):
            return {"ok": False, "error": act_res.get("error", "Login before bio update failed")}
        token = act_res["jwt_token"]
        c_url = act_res.get("client_url", f"https://{DEFAULT_CLIENT_HOST}")

    ok = set_account_bio(token, bio_text, client_url=c_url)
    if not ok:
        return {"ok": False, "error": "Server rejected UpdateSocialBasicInfo"}

    if uid:
        update_account_record(uid, {
            "bio": bio_text,
            "bio_status": "ok",
            "jwt_token": token,
            "activated": True,
        })

    return {"ok": True, "uid": str(uid), "bio": bio_text, "bio_status": "ok"}


web_app = Flask(__name__, template_folder=TEMPLATE_DIR)
web_app.secret_key = os.environ.get("FLASK_SECRET_KEY", "vexsor_web_secret_2026")

FALLBACK_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>VEXSOR Panel</title>
  <style>
    body { font-family: Arial, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; }
    .container { max-width: 960px; margin: auto; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 18px; margin-bottom: 18px; }
    .row { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 10px; }
    input, select, button { padding: 10px 12px; border-radius: 8px; border: 1px solid #475569; font-size: 14px; }
    input, select { background: #0f172a; color: #f8fafc; flex: 1; min-width: 150px; }
    button { background: #0284c7; color: #fff; border: none; cursor: pointer; font-weight: bold; }
    button:hover { background: #0369a1; }
    pre { background: #090d16; padding: 12px; border-radius: 8px; overflow-x: auto; color: #a7f3d0; font-size: 13px; }
  </style>
</head>
<body>
  <div class="container">
    <h2>VEXSOR Control Panel</h2>

    <div class="card">
      <h3>ØªØ³Ø¬ÙÙ Ø§ÙØ¯Ø®ÙÙ (ÙÙØªØ§Ø­ ÙØµÙÙ Ø£Ù Ø­Ø³Ø§Ø¨ Ø§ÙÙØ§ÙÙ)</h3>
      <div class="row">
        <input id="accessKeyInput" placeholder="ÙÙØªØ§Ø­ Ø§ÙÙØµÙÙ (ÙØ«Ø§Ù: RAHIM-VIP-4)" />
        <button onclick="loginWithKey()">Ø¯Ø®ÙÙ Ø¨Ø§ÙÙÙØªØ§Ø­</button>
      </div>
      <div class="row">
        <input id="ownerUser" placeholder="Ø§Ø³Ù Ø§ÙÙØ§ÙÙ" value="OWNER" />
        <input id="ownerPass" type="password" placeholder="ÙÙÙØ© ÙØ±ÙØ± Ø§ÙÙØ§ÙÙ" />
        <button onclick="loginOwner()">Ø¯Ø®ÙÙ Ø§ÙÙØ§ÙÙ</button>
        <button onclick="logoutSession()">Ø®Ø±ÙØ¬</button>
      </div>
      <pre id="sessionBox">Ø¬Ø§Ø±Ù Ø§ÙØªØ­ÙÙ ÙÙ Ø§ÙØ¬ÙØ³Ø©...</pre>
    </div>

    <div class="card">
      <h3>Ø¥Ø¯Ø§Ø±Ø© ÙÙØ§ØªÙØ­ Ø§ÙÙØµÙÙ (ÙÙÙØ§ÙÙ ÙÙØ·)</h3>
      <div class="row">
        <input id="newKeyName" placeholder="Ø§Ø³Ù Ø§ÙÙÙØªØ§Ø­ (ÙØ«Ø§Ù: VIP-TEST)" />
        <input id="newKeyMax" type="number" min="1" max="500" value="4" />
        <button onclick="createKey()">Ø¥ÙØ´Ø§Ø¡ ÙÙØªØ§Ø­</button>
        <button onclick="listKeys()">ØªØ­Ø¯ÙØ« Ø§ÙÙÙØ§ØªÙØ­</button>
      </div>
      <pre id="keysBox">-</pre>
    </div>

    <div class="card">
      <h3>1) ØªÙÙÙØ¯ Ø­Ø³Ø§Ø¨Ø§Øª ÙÙØ¹ÙØ©</h3>
      <div class="row">
        <input id="genPrefix" placeholder="Ø¨Ø§Ø¯Ø¦Ø© Ø§ÙØ§Ø³Ù" value="VXR" />
        <select id="genRegion">
          <option value="ME">ME</option><option value="IND">IND</option><option value="BD">BD</option>
          <option value="PK">PK</option><option value="SG">SG</option><option value="ID">ID</option>
          <option value="BR">BR</option><option value="EU">EU</option><option value="US">US</option>
        </select>
        <input id="genCount" type="number" min="1" max="20" value="1" />
        <input id="genBio" placeholder="Ø¨Ø§ÙÙ ÙØ¨Ø¯Ø¦Ù (Ø§Ø®ØªÙØ§Ø±Ù)" />
        <button onclick="generateAccounts()">ØªÙÙÙØ¯ ÙØªÙØ¹ÙÙ</button>
      </div>
    </div>

    <div class="card">
      <h3>2) ØªÙØ¹ÙÙ Ø­Ø³Ø§Ø¨ ÙÙØ¬ÙØ¯</h3>
      <div class="row">
        <input id="actUid" placeholder="UID" />
        <input id="actPass" placeholder="Password" />
        <select id="actRegion">
          <option value="ME">ME</option><option value="IND">IND</option><option value="BD">BD</option>
          <option value="PK">PK</option><option value="SG">SG</option><option value="ID">ID</option>
          <option value="BR">BR</option><option value="EU">EU</option><option value="US">US</option>
        </select>
        <button onclick="activateAccount()">ØªÙØ¹ÙÙ Ø§ÙØ­Ø³Ø§Ø¨</button>
      </div>
    </div>

    <div class="card">
      <h3>3) ØªØºÙÙØ± Ø§ÙØ¨Ø§ÙÙ (Bio)</h3>
      <div class="row">
        <input id="bioUid" placeholder="UID" />
        <input id="bioPass" placeholder="Password" />
        <input id="bioJwt" placeholder="JWT Token (Ø§Ø®ØªÙØ§Ø±Ù)" />
        <select id="bioRegion">
          <option value="ME">ME</option><option value="IND">IND</option><option value="BD">BD</option>
          <option value="PK">PK</option><option value="SG">SG</option><option value="ID">ID</option>
          <option value="BR">BR</option><option value="EU">EU</option><option value="US">US</option>
        </select>
      </div>
      <div class="row">
        <input id="bioText" placeholder="Ø§ÙÙØµ Ø§ÙØ¬Ø¯ÙØ¯ ÙÙØ¨Ø§ÙÙ (Ø­ØªÙ 250 Ø­Ø±Ù)" />
        <button onclick="changeBio()">ØªØ­Ø¯ÙØ« Ø§ÙØ¨Ø§ÙÙ</button>
      </div>
    </div>

    <div class="card">
      <h3>Ø§ÙÙØªÙØ¬Ø© / Ø§ÙØ³Ø¬Ù</h3>
      <button onclick="loadAccounts()">Ø¹Ø±Ø¶ Ø§ÙØ­Ø³Ø§Ø¨Ø§Øª Ø§ÙÙØ­ÙÙØ¸Ø©</button>
      <pre id="output">Ø¬Ø§ÙØ²...</pre>
    </div>
  </div>

  <script>
    const out = document.getElementById("output");
    const sessBox = document.getElementById("sessionBox");
    const keysBox = document.getElementById("keysBox");
    const show = (data) => { out.textContent = JSON.stringify(data, null, 2); };

    async function refreshSession() {
      const res = await fetch("/api/session");
      const data = await res.json();
      sessBox.textContent = JSON.stringify(data, null, 2);
      if (data.role === "owner") listKeys();
    }

    async function loginWithKey() {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ mode: "key", key: document.getElementById("accessKeyInput").value })
      });
      show(await res.json());
      refreshSession();
    }

    async function loginOwner() {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          mode: "owner",
          username: document.getElementById("ownerUser").value,
          password: document.getElementById("ownerPass").value
        })
      });
      show(await res.json());
      refreshSession();
    }

    async function logoutSession() {
      await fetch("/api/logout", { method: "POST" });
      refreshSession();
    }

    async function createKey() {
      const res = await fetch("/api/owner/keys/create", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          key: document.getElementById("newKeyName").value,
          max_users: parseInt(document.getElementById("newKeyMax").value || "4", 10)
        })
      });
      show(await res.json());
      listKeys();
    }

    async function listKeys() {
      const res = await fetch("/api/owner/keys");
      keysBox.textContent = JSON.stringify(await res.json(), null, 2);
    }

    async function generateAccounts() {
      show("Ø¬Ø§Ø±Ù Ø§ÙØªÙÙÙØ¯ ÙØ§ÙØªÙØ¹ÙÙ...");
      const res = await fetch("/api/generate", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          prefix: document.getElementById("genPrefix").value,
          region: document.getElementById("genRegion").value,
          count: parseInt(document.getElementById("genCount").value || "1", 10),
          bio: document.getElementById("genBio").value
        })
      });
      show(await res.json());
      refreshSession();
    }

    async function activateAccount() {
      show("Ø¬Ø§Ø±Ù ØªÙØ¹ÙÙ Ø§ÙØ­Ø³Ø§Ø¨...");
      const res = await fetch("/api/activate", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          uid: document.getElementById("actUid").value,
          password: document.getElementById("actPass").value,
          region: document.getElementById("actRegion").value
        })
      });
      show(await res.json());
    }

    async function changeBio() {
      show("Ø¬Ø§Ø±Ù ØªØ­Ø¯ÙØ« Ø§ÙØ¨Ø§ÙÙ...");
      const res = await fetch("/api/bio", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          uid: document.getElementById("bioUid").value,
          password: document.getElementById("bioPass").value,
          jwt_token: document.getElementById("bioJwt").value,
          region: document.getElementById("bioRegion").value,
          bio: document.getElementById("bioText").value
        })
      });
      show(await res.json());
    }

    async function loadAccounts() {
      const res = await fetch("/api/accounts");
      show(await res.json());
    }

    refreshSession();
  </script>
</body>
</html>
"""


@web_app.route("/")
def web_home():
    index_path = os.path.join(TEMPLATE_DIR, "index.html")
    if os.path.exists(index_path):
        return render_template("index.html")
    return render_template_string(FALLBACK_HTML)


@web_app.route("/health")
def health():
    return jsonify({"status": "ok"}), 200


@web_app.route("/api/session", methods=["GET"])
def api_session():
    return jsonify(current_session_info())


@web_app.route("/api/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True) or {}
    mode = str(payload.get("mode", "key")).lower()

    if mode == "owner":
        username = str(payload.get("username", "")).strip()
        password = str(payload.get("password", ""))
        if username == OWNER_USERNAME and password == OWNER_PASSWORD:
            session.clear()
            session["role"] = "owner"
            return jsonify({"ok": True, "session": current_session_info()})
        return jsonify({"ok": False, "error": "Ø¨ÙØ§ÙØ§Øª Ø¯Ø®ÙÙ Ø§ÙÙØ§ÙÙ ØºÙØ± ØµØ­ÙØ­Ø©."}), 401

    code = str(payload.get("key", "")).strip().upper()
    if not code:
        return jsonify({"ok": False, "error": "Ø£Ø¯Ø®Ù ÙÙØªØ§Ø­ Ø§ÙÙØµÙÙ Ø£ÙÙØ§Ù."}), 400

    fp = get_client_fingerprint()
    with _keys_lock:
        data = load_keys_data()
        entry = data["keys"].get(code)
        if not entry or not entry.get("active", True):
            return jsonify({"ok": False, "error": "ÙÙØªØ§Ø­ Ø§ÙÙØµÙÙ ØºÙØ± ØµØ§ÙØ­ Ø£Ù ÙØªÙÙÙ."}), 403

        max_users = max(1, int(entry.get("max_users", 1)))
        used_users = list(entry.get("used_users") or [])
        if fp not in used_users:
            if len(used_users) >= max_users:
                return jsonify({"ok": False, "error": f"Ø§ÙØªÙÙ Ø§ÙØ¹Ø¯Ø¯ Ø§ÙÙØ³ÙÙØ­ ÙÙØ°Ø§ Ø§ÙÙÙØªØ§Ø­ ({max_users} Ø£Ø´Ø®Ø§Øµ)."}), 403
            used_users.append(fp)
            entry["used_users"] = used_users
            save_keys_data_unlocked(data)

    session.clear()
    session["role"] = "user"
    session["access_key"] = code
    return jsonify({"ok": True, "session": current_session_info()})


@web_app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"ok": True, "session": current_session_info()})


@web_app.route("/api/owner/keys", methods=["GET"])
def api_owner_list_keys():
    info = current_session_info()
    if info.get("role") != "owner":
        return jsonify({"ok": False, "error": "ØµÙØ§Ø­ÙØ© Ø§ÙÙØ§ÙÙ ÙØ·ÙÙØ¨Ø©."}), 403
    data = load_keys_data()
    items = []
    for k, v in data["keys"].items():
        used = v.get("used_users") or []
        max_u = int(v.get("max_users", 1))
        items.append({
            "key": k,
            "max_users": max_u,
            "current_users": len(used),
            "remaining": max(0, max_u - len(used)),
            "generations_used": int(v.get("generations_used", 0)),
            "active": bool(v.get("active", True)),
            "created_at": v.get("created_at", ""),
        })
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return jsonify({"ok": True, "keys": items})


@web_app.route("/api/owner/keys/create", methods=["POST"])
def api_owner_create_key():
    info = current_session_info()
    if info.get("role") != "owner":
        return jsonify({"ok": False, "error": "ØµÙØ§Ø­ÙØ© Ø§ÙÙØ§ÙÙ ÙØ·ÙÙØ¨Ø©."}), 403
    payload = request.get_json(silent=True) or {}
    custom_key = "".join(ch for ch in str(payload.get("key", "")).strip().upper() if ch.isalnum() or ch in "-_")
    try:
        max_users = max(1, min(500, int(payload.get("max_users", 4))))
    except Exception:
        max_users = 4
    if not custom_key:
        custom_key = "VIP-RA7-123"
    elif not custom_key.endswith("-RA7-123"):
        custom_key = f"{custom_key}-RA7-123"
    with _keys_lock:
        data = load_keys_data()
        if custom_key in data["keys"]:
            return jsonify({"ok": False, "error": "ÙØ°Ø§ Ø§ÙÙÙØªØ§Ø­ ÙÙØ¬ÙØ¯ ÙØ³Ø¨ÙØ§Ù."}), 400
        data["keys"][custom_key] = {
            "max_users": max_users,
            "used_users": [],
            "generations_used": 0,
            "active": True,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        save_keys_data_unlocked(data)
    return jsonify({"ok": True, "key": custom_key, "max_users": max_users})


@web_app.route("/api/owner/keys/toggle", methods=["POST"])
def api_owner_toggle_key():
    info = current_session_info()
    if info.get("role") != "owner":
        return jsonify({"ok": False, "error": "ØµÙØ§Ø­ÙØ© Ø§ÙÙØ§ÙÙ ÙØ·ÙÙØ¨Ø©."}), 403
    payload = request.get_json(silent=True) or {}
    code = str(payload.get("key", "")).strip().upper()
    with _keys_lock:
        data = load_keys_data()
        if code not in data["keys"]:
            return jsonify({"ok": False, "error": "Ø§ÙÙÙØªØ§Ø­ ØºÙØ± ÙÙØ¬ÙØ¯."}), 404
        data["keys"][code]["active"] = not bool(data["keys"][code].get("active", True))
        save_keys_data_unlocked(data)
    return jsonify({"ok": True})


@web_app.route("/api/owner/keys/delete", methods=["POST"])
def api_owner_delete_key():
    info = current_session_info()
    if info.get("role") != "owner":
        return jsonify({"ok": False, "error": "ØµÙØ§Ø­ÙØ© Ø§ÙÙØ§ÙÙ ÙØ·ÙÙØ¨Ø©."}), 403
    payload = request.get_json(silent=True) or {}
    code = str(payload.get("key", "")).strip().upper()
    with _keys_lock:
        data = load_keys_data()
        if code in data["keys"]:
            del data["keys"][code]
            save_keys_data_unlocked(data)
    return jsonify({"ok": True})


@web_app.route("/api/generate", methods=["POST"])
def api_generate():
    info = current_session_info()
    if not info.get("authenticated"):
        return jsonify({"success": False, "error": "ÙØ¬Ø¨ ØªØ³Ø¬ÙÙ Ø§ÙØ¯Ø®ÙÙ Ø¨ÙÙØªØ§Ø­ ÙØµÙÙ Ø£Ù Ø­Ø³Ø§Ø¨ Ø§ÙÙØ§ÙÙ Ø£ÙÙØ§Ù."}), 401

    data = request.get_json(silent=True) or {}
    prefix = data.get("prefix", data.get("base_name", "VXR"))
    region = str(data.get("region", "ME")).upper()
    bio = str(data.get("bio", "")).strip()
    try:
        count = max(1, min(20, int(data.get("count", 1))))
    except Exception:
        count = 1

    created = []
    errors = []
    for i in range(count):
        res = create_account(region, prefix, i + 1, bio_text=bio)
        if res.get("ok"):
            created.append(res["account"])
        else:
            errors.append(res.get("error", "Failed"))

    if info.get("role") == "user" and created:
        code = info.get("access_key")
        with _keys_lock:
            kdata = load_keys_data()
            if code in kdata["keys"]:
                kdata["keys"][code]["generations_used"] = int(kdata["keys"][code].get("generations_used", 0)) + len(created)
                save_keys_data_unlocked(kdata)

    return jsonify({
        "success": len(created) > 0,
        "generated_count": len(created),
        "accounts": created,
        "errors": errors,
        "session": current_session_info(),
    })


@web_app.route("/api/activate", methods=["POST"])
def api_activate():
    info = current_session_info()
    if not info.get("authenticated"):
        return jsonify({"ok": False, "error": "ÙØ¬Ø¨ ØªØ³Ø¬ÙÙ Ø§ÙØ¯Ø®ÙÙ Ø¨ÙÙØªØ§Ø­ ÙØµÙÙ Ø£Ù Ø­Ø³Ø§Ø¨ Ø§ÙÙØ§ÙÙ Ø£ÙÙØ§Ù."}), 401
    data = request.get_json(silent=True) or {}
    res = activate_existing_account(
        uid=str(data.get("uid", "")).strip(),
        password=str(data.get("password", "")).strip(),
        region=str(data.get("region", "ME")).upper(),
    )
    return jsonify(res), (200 if res.get("ok") else 400)


@web_app.route("/api/bio", methods=["POST"])
def api_bio():
    info = current_session_info()
    if not info.get("authenticated"):
        return jsonify({"ok": False, "error": "ÙØ¬Ø¨ ØªØ³Ø¬ÙÙ Ø§ÙØ¯Ø®ÙÙ Ø¨ÙÙØªØ§Ø­ ÙØµÙÙ Ø£Ù Ø­Ø³Ø§Ø¨ Ø§ÙÙØ§ÙÙ Ø£ÙÙØ§Ù."}), 401
    data = request.get_json(silent=True) or {}
    res = update_bio_via_credentials(
        uid=str(data.get("uid", "")).strip(),
        password=str(data.get("password", "")).strip(),
        bio_text=str(data.get("bio", "")).strip(),
        region=str(data.get("region", "ME")).upper(),
        jwt_token=str(data.get("jwt_token", "")).strip(),
        client_url=str(data.get("client_url", "")).strip(),
    )
    return jsonify(res), (200 if res.get("ok") else 400)


@web_app.route("/api/accounts", methods=["GET"])
def api_accounts():
    info = current_session_info()
    if not info.get("authenticated"):
        return jsonify({"success": False, "error": "ÙØ¬Ø¨ ØªØ³Ø¬ÙÙ Ø§ÙØ¯Ø®ÙÙ Ø£ÙÙØ§Ù."}), 401
    region = request.args.get("region")
    accs = load_accounts_by_region(region.upper() if region else None)
    return jsonify({"success": True, "count": len(accs), "accounts": accs})


def worker(region, prefix, target, thread_id, bio_text=""):
    global SUCCESS_COUNT
    while not EXIT:
        with LOCK:
            if SUCCESS_COUNT >= target:
                break
        res = create_account(region, prefix, thread_id, bio_text)
        if res.get("ok"):
            acc = res["account"]
            with LOCK:
                if SUCCESS_COUNT >= target:
                    break
                SUCCESS_COUNT += 1
            print(f"\nName => {acc['name']} | UID => {acc['uid']} | ID GAME => {acc['account_id']} | Active => ok", flush=True)
        else:
            time.sleep(0.3)


def main_menu():
    print("=== VEXSOR CLI & WEB TOOL ===")
    print("[1] Create Single Account")
    print("[2] Create Multiple Accounts")
    print("[3] Activate Existing Account")
    print("[4] Change Account Bio")
    print("[5] Start Web Server (Generate / Activate / Bio)")
    print("[6] Exit")
    choice = input("Choose (1-6): ").strip()

    if choice == "1":
        prefix = input("Name prefix: ").strip() or "VXR"
        region = input("Region (e.g. ME, IND): ").strip().upper() or "ME"
        bio = input("Bio (optional): ").strip()
        res = create_account(region, prefix, 1, bio)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    elif choice == "2":
        global SUCCESS_COUNT
        SUCCESS_COUNT = 0
        prefix = input("Name prefix: ").strip() or "VXR"
        region = input("Region (e.g. ME, IND): ").strip().upper() or "ME"
        bio = input("Bio (optional): ").strip()
        target = int(input("Count: ").strip() or "1")
        threads = [
            threading.Thread(target=worker, args=(region, prefix, target, i + 1, bio), daemon=True)
            for i in range(5)
        ]
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            time.sleep(0.3)
            with LOCK:
                if SUCCESS_COUNT >= target:
                    break
        print(f"Done: {SUCCESS_COUNT}/{target}")
    elif choice == "3":
        uid = input("UID: ").strip()
        pwd = input("Password: ").strip()
        region = input("Region (e.g. ME): ").strip().upper() or "ME"
        print(json.dumps(activate_existing_account(uid, pwd, region), indent=2, ensure_ascii=False))
    elif choice == "4":
        uid = input("UID: ").strip()
        pwd = input("Password: ").strip()
        bio = input("New Bio: ").strip()
        region = input("Region (e.g. ME): ").strip().upper() or "ME"
        print(json.dumps(update_bio_via_credentials(uid, pwd, bio, region), indent=2, ensure_ascii=False))
    elif choice == "5":
        load_keys_data()
        port = int(os.environ.get("PORT", 8080))
        print(f"Starting web server on http://0.0.0.0:{port}")
        web_app.run(host="0.0.0.0", port=port, debug=False)
    else:
        sys.exit(0)


if __name__ == "__main__":
    if os.environ.get("RUN_WEB", "0").strip() in ("1", "true", "yes"):
        load_keys_data()
        port = int(os.environ.get("PORT", 8080))
        web_app.run(host="0.0.0.0", port=port, debug=False)
    else:
        main_menu()
