from collections import defaultdict
import os
import random
import time
from flask import Flask, jsonify, render_template, request
import requests

app = Flask(__name__, template_folder="../templates")

API_URL = os.getenv("LLM_API_URL", "https://api.openai.com/v1/chat/completions")
DEFAULT_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

RAW_KEYS = os.getenv("LLM_API_KEYS", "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")
API_KEYS = [k.strip() for k in RAW_KEYS.split(",") if k.strip()]

PROXIES = None
if os.getenv("HTTP_PROXY") or os.getenv("HTTPS_PROXY"):
    PROXIES = {
        "http": os.getenv("HTTP_PROXY"),
        "https": os.getenv("HTTPS_PROXY"),
    }

SYSTEM_PROMPT = """أنت مساعد تقني مباشر وواضح. قدم إجابات دقيقة ومنظمة."""

RATE_LIMIT_MAX = 15
RATE_LIMIT_WINDOW = 60
request_timestamps = defaultdict(list)


def is_rate_limited(client_ip):
    now = time.time()
    recent = [t for t in request_timestamps[client_ip] if now - t < RATE_LIMIT_WINDOW]
    request_timestamps[client_ip] = recent
    if len(recent) >= RATE_LIMIT_MAX:
        return True
    recent.append(now)
    return False


def clean_messages(messages_history, max_items=10):
    if not isinstance(messages_history, list):
        return []
    cleaned = []
    for msg in messages_history[-max_items:]:
        if (
            isinstance(msg, dict)
            and msg.get("role") in {"user", "assistant", "system"}
            and isinstance(msg.get("content"), str)
            and msg.get("content").strip()
        ):
            cleaned.append({"role": msg["role"], "content": msg["content"].strip()[:4000]})
    return cleaned


def ask_ai(messages_history, model=DEFAULT_MODEL, max_retries=3):
    if not API_KEYS:
        return {"error": "لم يتم ضبط مفتاح API في متغير البيئة LLM_API_KEYS.", "status": 500}

    cleaned = clean_messages(messages_history)
    if not cleaned:
        return {"error": "سجل الرسائل غير صالح أو فارغ.", "status": 400}

    payload = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}] + cleaned,
        "temperature": 0.7,
        "max_tokens": 1500,
        "stream": False,
    }

    last_error = "خطأ غير معروف"
    last_status = 502

    for attempt in range(max_retries):
        api_key = API_KEYS[attempt % len(API_KEYS)]
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                API_URL,
                headers=headers,
                json=payload,
                proxies=PROXIES,
                timeout=30,
            )

            if response.status_code == 200:
                data = response.json()
                choices = data.get("choices") or []
                if choices and isinstance(choices[0], dict):
                    content = (choices[0].get("message") or {}).get("content")
                    if isinstance(content, str) and content.strip():
                        return {"reply": content, "status": 200}
                return {"error": "استجابة API جاءت ببنية غير متوقعة.", "status": 502}

            if response.status_code == 401:
                return {"error": "مفتاح OpenAI غير صحيح أو منتهي الصلاحية (401).", "status": 401}

            if response.status_code == 403:
                return {"error": "تم رفض الوصول من OpenAI (403).", "status": 403}

            if response.status_code == 429:
                last_error = "تم تجاوز حد الطلبات أو الرصيد في OpenAI (429)."
                last_status = 429
                time.sleep(min((2 ** attempt) + random.uniform(0.2, 0.8), 6))
                continue

            last_error = f"رمز الحالة {response.status_code}: {response.text[:200]}"
            last_status = 502
            time.sleep(1.0)

        except requests.exceptions.RequestException as exc:
            last_error = f"خطأ في الاتصال بالشبكة: {exc}"
            last_status = 502
            time.sleep(1.0)
        except ValueError as exc:
            last_error = f"خطأ في تحليل JSON: {exc}"
            last_status = 502
            break

    return {"error": f"فشل الطلب بعد {max_retries} محاولات. السبب: {last_error}", "status": last_status}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/chat", methods=["POST"])
def chat():
    client_ip = request.remote_addr or "unknown"
    if is_rate_limited(client_ip):
        return jsonify({"error": "تم تجاوز الحد المسموح من الطلبات في الدقيقة."}), 429

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "طلب JSON غير صالح."}), 400

    messages = data.get("messages")
    model = data.get("model", DEFAULT_MODEL)
    if not isinstance(model, str) or not model.strip():
        model = DEFAULT_MODEL

    result = ask_ai(messages, model=model.strip())
    if "reply" in result:
        return jsonify({"reply": result["reply"]}), 200

    return jsonify({"error": result["error"]}), result["status"]


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
