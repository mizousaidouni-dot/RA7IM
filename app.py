import os
import json
import time
import random
import hashlib
import hmac
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import urllib.request
import urllib.parse
import urllib.error
import ssl
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from flask import Flask, render_template, jsonify, request, session

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')
PROXY_FILE = os.path.join(BASE_DIR, 'proxies.txt')
KEYS_FILE = os.path.join(BASE_DIR, 'access_keys.json')
ACCOUNTS_FILE = os.path.join(BASE_DIR, 'accounts.json')
FAILED_FILE = os.path.join(BASE_DIR, 'failed.txt')

OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "OWNER")
OWNER_PASSWORD = os.environ.get("OWNER_PASSWORD", "RAHIM@OWNER2026")

RELEASE_VERSION = os.environ.get("FF_RELEASE_VERSION", "OB55")
CLIENT_VER_REGISTER = os.environ.get("FF_CLIENT_VER_REG", "2.133.8")
CLIENT_VER_LOGIN = os.environ.get("FF_CLIENT_VER_LOGIN", "2.133.9")
LOGIN_HOST = os.environ.get("FF_LOGIN_HOST", "loginbp.ppmainecoonghj.com")
NEWBIE_CHOICE = int(os.environ.get("FF_NEWBIE_CHOICE", "3"))
REQUIRE_JWT_FOR_VALID = os.environ.get("FF_REQUIRE_JWT", "0").strip() in ("1", "true", "yes")

app = Flask(__name__, template_folder=TEMPLATE_DIR)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "ff_owner_secret_key_2026_change_me")
SSL_CONTEXT = ssl._create_unverified_context()


class RateLimiter:
    def __init__(self, min_gap_sec=0.35):
        self.min_gap = min_gap_sec
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self):
        with self._lock:
            now = time.time()
            delta = now - self._last
            if delta < self.min_gap:
                time.sleep(self.min_gap - delta)
            self._last = time.time()


RATE = RateLimiter(min_gap_sec=0.35)

_proxy_list = []
_proxy_lock = threading.Lock()
_proxy_idx = 0

_keys_lock = threading.RLock()
_file_lock = threading.Lock()
_fail_lock = threading.Lock()
_used_numbers = set()
_used_lock = threading.Lock()


def load_proxies():
    global _proxy_list
    try:
        with open(PROXY_FILE, "r", encoding="utf-8") as f:
            _proxy_list = [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    except FileNotFoundError:
        _proxy_list = []
    return _proxy_list


def next_proxy():
    global _proxy_idx
    if not _proxy_list:
        load_proxies()
    if not _proxy_list:
        return None
    with _proxy_lock:
        p = _proxy_list[_proxy_idx % len(_proxy_list)]
        _proxy_idx += 1
        return p


def save_account_to_file(account):
    with _file_lock:
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                data = []
        except Exception:
            data = []
        data.append(account)
        tmp = ACCOUNTS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, ACCOUNTS_FILE)


def log_failure(idx, uid, step, reason):
    with _fail_lock:
        try:
            with open(FAILED_FILE, "a", encoding="utf-8") as f:
                f.write(
                    f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] "
                    f"idx={idx} uid={uid} step={step} reason={reason}\n"
                )
        except Exception:
            pass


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
    raw = f"{first_ip}|{ua}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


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


NICK_SEPARATOR = "ã¤"
_SUPERSCRIPT_MAP = {
    "0": "â°", "1": "Â¹", "2": "Â²", "3": "Â³", "4": "â´",
    "5": "âµ", "6": "â¶", "7": "â·", "8": "â¸", "9": "â¹",
}


def sanitize_base_name(raw_name):
    cleaned = "".join(ch for ch in str(raw_name or "").strip() if ch.isalnum())
    if not cleaned:
        cleaned = "RAHIM"
    return cleaned[:9]


def to_superscript(number: int) -> str:
    return "".join(_SUPERSCRIPT_MAP[d] for d in str(number))


def build_nickname(base_name="RAHIM"):
    prefix = sanitize_base_name(base_name)
    with _used_lock:
        if len(_used_numbers) >= 9999:
            num = random.randint(1, 9999)
        else:
            while True:
                num = random.randint(1, 9999)
                if num not in _used_numbers:
                    _used_numbers.add(num)
                    break
    return f"{prefix}{NICK_SEPARATOR}{to_superscript(num)}"


XOR_KEY = [
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30
]

FIELD_22_HEX = (
    "474752450101010062020000a78910bd098e3ff2e4345d59a31db114ea088f37e32e65"
    "212ff96621793d9eb78720d0bf2ac95176569765247ada5eb01376b3b9931794a4946"
    "d76ef8890779f3f2129317e6e1cb2fdcf7b06247cea343b8d4f167eff85a2e1dfe99"
    "b4583a7e1a155dbe7f7f85cff3b223eb77222ec1228f3ee1ef6ce7f8ca24b00a554"
    "e497328812f8df74c82d519ae3e3ceab436eb145e8a517089a7cef6a4efb22214b2"
    "a4b19989b74807584afe5e52825e7ac60e19a596a9bf02d961de6a0ed2515ec6023"
    "fdb7684d9464b97b21c527ce61b6bee4ef30d20a1fa33a996952d44d44e44f2f86c"
    "768aaf2a7808ad60f91048dca0207961ba7c2555c48341b30190debc775edb2cee24"
    "4cf51fca3760ce4388be2db45e80b813b5beb9c784007b7762d7a1e428affc8a3a4"
    "cd76cbaef648a274297fde33233dccd3f272cb77f39a1affe0365a24954111f768f72"
    "0e77535af024bea2b2726c3bac992374755c3deacf09235e6865d456e651680d115a"
    "751a797225eaacdf9a513cf104526e1a32e5296e111a33ae581a63850837921df848"
    "9adfd41ea895b7cf3f5b2e45d538a6e4f032f590ccbb7daf5fa9c50adadee0799661"
    "4c3f957bda349e6c484fdf55970d1943ad7955a76671298b6d98b636b69ebde6bc94"
    "dbd93ac3393a6ae230130445b2d744189167854a5617be2393e7d8fbb5719a1b4754"
    "1ba466167e3e05a6c244f1301ee2035acf94dffc8adbde747d5cd85e35ead3acc372"
    "a59c4220e54bf63f9d80485f3de2518495c1d0f78c911d2da595911fd2a1989cf17"
    "cf3ded5f6c92dea64d675c555c11df92d6c517ca5d0d61a8962f43f76ec7e87596c"
    "8325ebf9ab0f8e6d2eca33c511ceac6980906ebd68c478665591dcecf788ec6ef34c"
    "fbe3fcc279c6147c5bf91cd43cdc9704236"
)

AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])

CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
APP_ID = 100067

OAUTH_REGISTER_URL = "https://100067.connect.garena.com/api/v2/oauth/guest:register"
OAUTH_TOKEN_URL = "https://100067.connect.garena.com/oauth/guest/token/grant"
MAJOR_REGISTER_URL = f"https://{LOGIN_HOST}/MajorRegister"
NEWBIE_URL = f"https://{LOGIN_HOST}/ChooseNewbieChoice"
MAJOR_LOGIN_URL = f"https://{LOGIN_HOST}/MajorLogin"


def unity_headers(content_length: int) -> dict:
    return {
        "Host": LOGIN_HOST,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "X-GA-SV": str(int(time.time())),
        "Authorization": "Bearer",
        "X-GA": "v1 1",
        "ReleaseVersion": RELEASE_VERSION,
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2018.4.12f1",
        "Content-Length": str(content_length),
    }


def xor_open_id(open_id: str) -> bytes:
    b = open_id.encode("utf-8")
    return bytes(x ^ XOR_KEY[i % len(XOR_KEY)] for i, x in enumerate(b))


class SimpleResponse:
    def __init__(self, status_code, content, error_detail=""):
        self.status_code = status_code
        self.content = content
        self.text = content.decode("utf-8", errors="ignore")
        self.error_detail = error_detail

    def json(self):
        return json.loads(self.text)


def http_post(url, data=None, headers=None, timeout=25, step="request"):
    RATE.wait()
    if isinstance(data, str):
        data = data.encode("utf-8")
    req_headers = dict(headers or {})
    req_headers.pop("Accept-Encoding", None)
    proxy = next_proxy()
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}),
            urllib.request.HTTPSHandler(context=SSL_CONTEXT),
        )
    else:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=SSL_CONTEXT)
        )
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    try:
        with opener.open(req, timeout=timeout) as resp:
            return SimpleResponse(resp.getcode(), resp.read())
    except urllib.error.HTTPError as e:
        body = e.read()
        snippet = body.decode("utf-8", errors="ignore").strip().replace("\n", " ")[:180]
        print(f"[HTTP_ERR] step={step} code={e.code} url={url} body={snippet}", flush=True)
        detail = f"HTTP {e.code} [{step}]" + (f": {snippet}" if snippet else "")
        return SimpleResponse(e.code, body, error_detail=detail)


def retry_step(func, retries=2, delay=0.8, backoff=1.8):
    last = None
    for attempt in range(1, retries + 1):
        try:
            RATE.wait()
            return func()
        except Exception as e:
            last = e
            msg = str(e)
            if "429" in msg:
                wait = random.uniform(1.2, 2.5) if _proxy_list else random.uniform(5.0, 9.0)
                time.sleep(wait)
            elif attempt < retries:
                time.sleep(delay * (backoff ** (attempt - 1)))
    raise last


def write_varint(value: int) -> bytes:
    out = []
    while value > 127:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def write_varint_field(f, v):
    return write_varint((f << 3) | 0) + write_varint(v)


def write_string_field(f, v):
    b = v.encode("utf-8") if isinstance(v, str) else v
    return write_varint((f << 3) | 2) + write_varint(len(b)) + b


def write_bytes_field(f, v):
    return write_varint((f << 3) | 2) + write_varint(len(v)) + v


def assemble_proto(fields):
    data = bytearray()
    for k, v in fields.items():
        if isinstance(v, bool):
            data.extend(write_varint_field(k, int(v)))
        elif isinstance(v, int):
            data.extend(write_varint_field(k, v))
        elif isinstance(v, str):
            data.extend(write_string_field(k, v))
        elif isinstance(v, bytes):
            data.extend(write_bytes_field(k, v))
    return bytes(data)


def read_varint(data, offset):
    r, s = 0, 0
    while True:
        b = data[offset]
        offset += 1
        r |= (b & 0x7F) << s
        if not (b & 0x80):
            break
        s += 7
    return r, offset


def parse_proto(data):
    out = {}
    off = 0
    while off < len(data):
        try:
            tag, off = read_varint(data, off)
        except Exception:
            break
        f = tag >> 3
        w = tag & 0x7
        if f == 0:
            break
        try:
            if w == 0:
                v, off = read_varint(data, off)
                out[f] = v
            elif w == 2:
                ln, off = read_varint(data, off)
                val = data[off:off + ln]
                off += ln
                try:
                    out[f] = val.decode("utf-8")
                except Exception:
                    out[f] = val.hex()
            else:
                break
        except Exception:
            break
    return out


def aes_encrypt(plain):
    return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(plain, AES.block_size))


def aes_decrypt(ciphertext):
    if not ciphertext or len(ciphertext) % 16 != 0:
        return ciphertext
    try:
        try:
            return unpad(
                AES.new(AES_KEY, AES.MODE_CBC, AES_IV).decrypt(ciphertext),
                AES.block_size,
            )
        except ValueError:
            return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).decrypt(ciphertext)
    except Exception:
        return ciphertext


def register_guest(password):
    payload = {"app_id": APP_ID, "client_type": 2, "password": password, "source": 2}
    body = json.dumps(payload, separators=(",", ":"))
    sig = hmac.new(CLIENT_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    headers = {
        "User-Agent": "GarenaMSDK/4.0.42(KB2003 ;Android 13;en;HK;app 2.130.1 2019118332;)",
        "Accept": "application/json",
        "Content-Type": "application/json; charset=utf-8",
        "Connection": "Keep-Alive",
        "Authorization": f"Signature {sig}",
    }
    r = http_post(OAUTH_REGISTER_URL, data=body, headers=headers, timeout=15, step="register_guest")
    if r.status_code != 200:
        raise RuntimeError(r.error_detail or f"HTTP {r.status_code} [register_guest]")
    d = r.json()
    if d.get("code") != 0:
        raise RuntimeError(f"register failed [register_guest]: {d.get('message')}")
    uid = str((d.get("data") or {}).get("uid") or "").strip()
    if not uid:
        raise RuntimeError("empty uid [register_guest]")
    return uid


def get_token(uid, password):
    payload = {
        "uid": uid,
        "password": password,
        "response_type": "token",
        "client_type": "2",
        "client_secret": CLIENT_SECRET,
        "client_id": "100067",
    }
    body = urllib.parse.urlencode(payload)
    headers = {
        "User-Agent": "GarenaMSDK/4.0.30",
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Connection": "Keep-Alive",
    }
    r = http_post(OAUTH_TOKEN_URL, data=body, headers=headers, timeout=25, step="get_token")
    if r.status_code != 200:
        raise RuntimeError(r.error_detail or f"HTTP {r.status_code} [get_token]")
    d = r.json()
    at = d.get("access_token")
    oi = d.get("open_id")
    if not at or not oi:
        raise RuntimeError(f"token missing fields [get_token]: {str(d)[:120]}")
    return at, oi


def send_major_register(region, nickname, access_token, open_id):
    fields = {
        1: nickname,
        2: access_token,
        3: open_id,
        5: 102000007,
        6: 4,
        7: 1,
        13: 1,
        14: xor_open_id(open_id),
        15: region,
        16: 2,
        20: CLIENT_VER_REGISTER,
        21: 1,
        22: bytes.fromhex(FIELD_22_HEX),
    }
    encrypted = aes_encrypt(assemble_proto(fields))
    r = http_post(
        MAJOR_REGISTER_URL,
        data=encrypted,
        headers=unity_headers(len(encrypted)),
        timeout=25,
        step="send_major_register",
    )
    if r.status_code != 200:
        raise RuntimeError(r.error_detail or f"HTTP {r.status_code} [send_major_register]")
    raw = r.content
    parsed = parse_proto(raw)
    if not parsed:
        parsed = parse_proto(aes_decrypt(raw))
    aid = parsed.get(3)
    if not aid or int(aid) <= 0:
        raise RuntimeError(f"no account_id [send_major_register] parsed={parsed}")
    print(f"[STEP_OK] send_major_register account_id={aid} region={region}", flush=True)
    return int(aid)


def send_newbie(account_id, choice=NEWBIE_CHOICE):
    plain = assemble_proto({1: int(account_id), 2: 1, 3: int(choice)})
    encrypted = aes_encrypt(plain)
    r = http_post(
        NEWBIE_URL,
        headers=unity_headers(len(encrypted)),
        data=encrypted,
        timeout=25,
        step="send_newbie",
    )
    if r.status_code != 200:
        raise RuntimeError(r.error_detail or f"HTTP {r.status_code} [send_newbie]")
    print(f"[STEP_OK] send_newbie account_id={account_id}", flush=True)
    return True


def send_major_login(region, access_token, open_id, platform="4"):
    fields = {
        3: time.strftime("%Y-%m-%d %H:%M:%S"),
        4: "free fire", 5: 1, 7: CLIENT_VER_LOGIN,
        8: "Android OS 10 / API-29 (QP1A.190711.020/1617006012)",
        9: "Handheld", 10: "Vi India", 11: "WIFI",
        12: 1600, 13: 720, 14: "320",
        15: "ARM64 FP ASIMD AES | 2301 | 8", 16: 2799,
        17: "PowerVR Rogue GE8320",
        18: "OpenGL ES 3.2 build 1.11@5425693",
        19: "Google|9f7d6b8b-b10c-454a-852d-06332cd498eb",
        20: f"{random.randint(1,223)}.{random.randint(1,255)}.{random.randint(1,255)}.{random.randint(1,255)}",
        21: "en", 22: open_id, 23: str(platform),
        24: "Handheld", 25: "realme RMX2189", 26: region,
        29: access_token, 30: 1,
        41: "Vi India", 42: "WIFI",
        57: "1ac4b80ecf0478a44203bf8fac6120f5",
        60: 19799, 61: 2536, 62: 5056, 64: 2768,
        65: 19999, 66: 2536, 67: 19799,
        73: 1,
        74: "/data/app/com.dts.freefiremax-ShI7E0dK8p1IiZ785pvuVQ==/lib/arm64",
        76: 2,
        77: "38f4751a330688ab124c2c804cec90a5|/data/app/com.dts.freefiremax-ShI7E0dK8p1IiZ785pvuVQ==/base.apk",
        78: 2, 79: 2, 81: "64", 83: "2019118527",
        86: "OpenGLES3", 87: 3071, 88: 4, 92: 67920,
        93: "android_max",
        94: "KqsHT+UrR1HKqb6+1db+Ofei+NtZr2+hbiBo3yKDL8w+8E3S5qF2IgEEe1fFQFyHRzl4iyHjHp+QsfeLbjJ6+DidTiKxm0ak2uYYa6QR4nAUdlZR",
        95: 111107,
        96: '{"cur_rate":null,"support_etc2":true}',
        97: 1, 98: 1, 99: "4", 100: "4", 102: "",
        104: 83812, 105: 1,
        106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
        107: "1.9393e7b8e53e8aeb",
    }
    encrypted = aes_encrypt(assemble_proto(fields))
    r = http_post(
        MAJOR_LOGIN_URL,
        data=encrypted,
        headers=unity_headers(len(encrypted)),
        timeout=25,
        step="send_major_login",
    )
    if r.status_code != 200:
        raise RuntimeError(r.error_detail or f"HTTP {r.status_code} [send_major_login]")

    raw = r.content
    for buf in (aes_decrypt(raw), raw[64:] if len(raw) > 64 else b"", raw):
        if not buf:
            continue
        try:
            parsed = parse_proto(buf)
        except Exception:
            continue
        jwt = parsed.get(8)
        if isinstance(jwt, bytes):
            try:
                jwt = jwt.decode("utf-8", "ignore")
            except Exception:
                jwt = ""
        if isinstance(jwt, str) and jwt.startswith("eyJ") and jwt.count(".") == 2:
            sixteen = []
            for fnum in sorted(parsed.keys()):
                v = parsed[fnum]
                vals = v if isinstance(v, list) else [v]
                for val in vals:
                    if isinstance(val, (bytes, bytearray)) and len(val) == 16:
                        sixteen.append(bytes(val))
            k = sixteen[-2] if len(sixteen) >= 2 else AES_KEY
            i_ = sixteen[-1] if len(sixteen) >= 2 else AES_IV
            print("[STEP_OK] send_major_login jwt_received=True", flush=True)
            return jwt, k, i_
    return "", AES_KEY, AES_IV


def generate_one_backend(idx, region, base_name="RAHIM", retries=2):
    password = hashlib.sha256(os.urandom(32)).hexdigest().upper()
    uid = None
    try:
        uid = retry_step(lambda: register_guest(password), retries=retries)
        access_token, open_id = retry_step(lambda: get_token(uid, password), retries=retries)
        nickname = build_nickname(base_name)

        account_id = retry_step(
            lambda: send_major_register(region, nickname, access_token, open_id),
            retries=retries,
        )
        retry_step(lambda: send_newbie(account_id, NEWBIE_CHOICE), retries=retries)

        jwt, session_key, session_iv = "", AES_KEY, AES_IV
        login_verified = False
        try:
            jwt, session_key, session_iv = retry_step(
                lambda: send_major_login(region, access_token, open_id),
                retries=retries,
            )
            login_verified = bool(jwt)
        except Exception as login_err:
            if REQUIRE_JWT_FOR_VALID:
                raise
            print(f"[LOGIN_WARN] idx={idx} uid={uid} aid={account_id} err={login_err}", flush=True)

        account = {
            "uid": uid,
            "password": password,
            "nickname": nickname,
            "open_id": open_id,
            "access_token": access_token,
            "account_id": account_id,
            "region": region,
            "activated_in_game": True,
            "login_verified": login_verified,
            "release_version": RELEASE_VERSION,
            "jwt": jwt,
            "session_key": session_key.hex(),
            "session_iv": session_iv.hex(),
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

        required = ["uid", "password", "nickname", "open_id", "access_token", "account_id"]
        if REQUIRE_JWT_FOR_VALID:
            required.append("jwt")

        if not all(account.get(k) for k in required):
            log_failure(idx, uid, "final_check", "missing required activation fields")
            return {"ok": False, "error": "Incomplete account activation data"}

        save_account_to_file(account)
        return {"ok": True, "data": account}

    except Exception as e:
        err_msg = f"{type(e).__name__}: {e}"
        print(f"[GEN_ERR] idx={idx} uid={uid or '-'} err={err_msg}", flush=True)
        log_failure(idx, uid or "-", "generate", err_msg[:220])
        return {"ok": False, "error": err_msg}


@app.route('/')
def home():
    if os.path.exists(os.path.join(TEMPLATE_DIR, 'index.html')):
        return render_template('index.html')
    return "Error: index.html not found.", 404


@app.route('/health')
def health():
    return jsonify({"status": "ok"}), 200


@app.route('/api/session', methods=['GET'])
def api_session():
    return jsonify(current_session_info())


@app.route('/api/login', methods=['POST'])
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
        return jsonify({"ok": False, "error": "Ø£Ø¯Ø®Ù ÙÙÙØ© Ø§ÙØ³Ø± / Ø§ÙÙÙØªØ§Ø­ Ø£ÙÙØ§Ù."}), 400

    fp = get_client_fingerprint()
    with _keys_lock:
        data = load_keys_data()
        entry = data["keys"].get(code)
        if not entry or not entry.get("active", True):
            return jsonify({"ok": False, "error": "ÙÙÙØ© Ø§ÙØ³Ø± ØºÙØ± ØµØ§ÙØ­Ø© Ø£Ù ÙØªÙÙÙØ©."}), 403

        max_users = max(1, int(entry.get("max_users", 1)))
        used_users = list(entry.get("used_users") or [])
        if fp not in used_users:
            if len(used_users) >= max_users:
                return jsonify({"ok": False, "error": f"Ø§ÙØªÙÙ Ø§ÙØ¹Ø¯Ø¯ Ø§ÙÙØ³ÙÙØ­ ÙÙØ°Ù Ø§ÙÙÙÙØ© ({max_users} Ø£Ø´Ø®Ø§Øµ)."}), 403
            used_users.append(fp)
            entry["used_users"] = used_users
            save_keys_data_unlocked(data)

    session.clear()
    session["role"] = "user"
    session["access_key"] = code
    return jsonify({"ok": True, "session": current_session_info()})


@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({"ok": True, "session": current_session_info()})


@app.route('/api/owner/keys', methods=['GET'])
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


@app.route('/api/owner/keys/create', methods=['POST'])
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


@app.route('/api/owner/keys/toggle', methods=['POST'])
def api_owner_toggle_key():
    info = current_session_info()
    if info.get("role") != "owner":
        return jsonify({"ok": False, "error": "ØµÙØ§Ø­ÙØ© Ø§ÙÙØ§ÙÙ ÙØ·ÙÙØ¨Ø©."}), 403

    payload = request.get_json(silent=True) or {}
    code = str(payload.get("key", "")).strip().upper()
    with _keys_lock:
        data = load_keys_data()
        if code not in data["keys"]:
            return jsonify({"ok": False, "error": "Ø§ÙÙÙÙØ© ØºÙØ± ÙÙØ¬ÙØ¯Ø©."}), 404
        data["keys"][code]["active"] = not bool(data["keys"][code].get("active", True))
        save_keys_data_unlocked(data)
    return jsonify({"ok": True})


@app.route('/api/owner/keys/delete', methods=['POST'])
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


@app.route('/api/generate', methods=['POST'])
def generate():
    info = current_session_info()
    if not info.get("authenticated"):
        return jsonify({"success": False, "error": "ÙØ¬Ø¨ ØªØ³Ø¬ÙÙ Ø§ÙØ¯Ø®ÙÙ Ø¨ÙÙÙØ© Ø³Ø± Ø£Ù Ø­Ø³Ø§Ø¨ Ø§ÙÙØ§ÙÙ Ø£ÙÙØ§Ù."}), 401

    data = request.get_json(silent=True) or {}
    region = str(data.get('region', 'ME')).upper()
    base_name = sanitize_base_name(data.get('base_name', 'RAHIM'))
    try:
        count = max(1, min(50, int(data.get('count', 1))))
    except Exception:
        count = 1

    workers = 6 if _proxy_list else 2
    accounts = []
    errors = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(generate_one_backend, i + 1, region, base_name, 2)
            for i in range(count)
        ]
        for future in as_completed(futures):
            res = future.result()
            if res and res.get("ok"):
                accounts.append(res["data"])
            elif res:
                errors.append(res.get("error", "Unknown error"))

    if info.get("role") == "user" and accounts:
        code = info.get("access_key")
        with _keys_lock:
            kdata = load_keys_data()
            if code in kdata["keys"]:
                kdata["keys"][code]["generations_used"] = int(kdata["keys"][code].get("generations_used", 0)) + len(accounts)
                save_keys_data_unlocked(kdata)

    return jsonify({
        "success": len(accounts) > 0,
        "requested": count,
        "generated_count": len(accounts),
        "accounts": accounts,
        "errors": errors,
        "session": current_session_info(),
    })


if __name__ == '__main__':
    load_proxies()
    load_keys_data()
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
