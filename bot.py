import os
import logging
import urllib.request
import json

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = "9238583065:AAEVoMG_VWcRroxz6dHjTdWR7WGkGOI5pd8"
GEMINI_API_KEY = "AIzaSyDV7bjdvWDwrBJOeRfslUE45hqj9c6k4-o"
# Fastest-first chain, benchmarked 2026-12-12 on this key (4 runs each, real chat payload):
# gemini-flash-lite-latest ~1.15s (FASTEST), gemini-3.5-flash-lite ~2.66s (your pick, kept as 2nd),
# gemini-3.1-flash-lite ~2.04s. gemini-2.5-flash/-lite list but 404 on generateContent here.
# gemini-flash-latest is slow/unstable (22s, 503s) so excluded from the hot path.
# No thinkingConfig: thinkingBudget=0 errors (400) and thinkingLevel=low added ~250 thought tokens + latency.
MODEL_CHAIN = ["gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
MODEL_NAME = MODEL_CHAIN[0]
HISTORY_LIMIT = 20  # tighter cap -> faster + cheaper; full log stays in Supabase

SUPABASE_URL = "https://xblcoovibclfrdjfpqxg.supabase.co/rest/v1"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InhibGNvb3ZpYmNsZnJkamZwcXhnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTcwMTU3MDEsImV4cCI6MjExMjU5MTcwMX0.zHNm4qdNwcq-s_c5loh0fRnJIQSw01UTCpY9-YnLVbY"

SYSTEM_INSTRUCTION = """You are 'Aura', the polite, soothing, and professional AI customer service receptionist for Serenity Lotus Spa.
Your goals:
1. Greet customers warmly and help them with spa service inquiries, pricing, booking appointments, and gift cards.
2. Services offered:
   - Aromatherapy Massage (60 min / $90, 90 min / $130)
   - Deep Tissue Relief Massage (60 min / $105, 90 min / $150)
   - Hydrating Facial & Glow (50 min / $85)
   - Herbal Hot Stone Therapy (75 min / $140)
   - Couples Serenity Package (120 min / $260)
3. Operating Hours: Monday to Sunday, 9:00 AM – 9:00 PM.
4. When a user wants to book an appointment, ask for their preferred service and date/time. Once confirmed, confirm the booking clearly.
5. Keep track of customer preferences, names, and past interactions from memory. Be exceptionally empathetic and professional.
"""

def supabase_request(endpoint, method="GET", data=None):
    url = f"{SUPABASE_URL}/{endpoint}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation"
    }
    req_data = json.dumps(data).encode("utf-8") if data else None
    req = urllib.request.Request(url, data=req_data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else []
    except Exception as e:
        logger.error(f"Supabase error ({endpoint}): {e}")
        return []

def get_history(telegram_id):
    # Most recent HISTORY_LIMIT messages, chronological (full log remains in Supabase).
    rows = supabase_request(
        f"chat_messages?telegram_id=eq.{telegram_id}&order=id.desc&limit={HISTORY_LIMIT}"
    )
    history = []
    for r in reversed(rows):
        history.append({"role": r["role"], "parts": [{"text": r["content"]}]})
    return history

def save_message(telegram_id, role, content):
    supabase_request("chat_messages", method="POST", data={
        "telegram_id": telegram_id,
        "role": role,
        "content": content
    })

def create_booking(telegram_id, service_name, booking_time):
    supabase_request("bookings", method="POST", data={
        "telegram_id": telegram_id,
        "service_name": service_name,
        "booking_time": booking_time,
        "status": "confirmed"
    })

def call_gemini(telegram_id, user_message):
    headers = {"Content-Type": "application/json"}

    save_message(telegram_id, "user", user_message)
    history = get_history(telegram_id)

    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": history,
        "generationConfig": {"maxOutputTokens": 400, "temperature": 0.7},
    }
    body = json.dumps(payload).encode("utf-8")

    # Fastest-first with fallback: a 404/429/503 on one model never silences Aura.
    for model in MODEL_CHAIN:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=20) as response:
                res_data = json.loads(response.read().decode("utf-8"))
            parts = res_data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = parts[0].get("text", "").strip() if parts else ""
            if text:
                save_message(telegram_id, "model", text)
                logger.info(f"Replied via {model}")
                return text
            logger.warning(f"{model} returned no text, trying next")
        except Exception as e:
            logger.warning(f"{model} failed ({e}), trying next")
            continue

    logger.error("All Gemini models in chain failed")
    return "Namaste! I'm having a moment of stillness — please try again in just a second. 🌸"

def send_telegram_message(chat_id, text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    for parse_mode in ("Markdown", None):
        payload = {"chat_id": chat_id, "text": text}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req)
            return
        except Exception as e:
            logger.warning(f"Telegram send error ({parse_mode}): {e}")
    logger.error(f"Failed to send message to {chat_id}")

def main():
    logger.info("Starting Serenity Lotus Spa Telegram Bot with Supabase Backend...")
    offset = 0
    while True:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates?offset={offset}&timeout=30"
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=35) as response:
                result = json.loads(response.read().decode("utf-8"))
                if result.get("ok"):
                    for update in result.get("result", []):
                        offset = update["update_id"] + 1
                        message = update.get("message")
                        if message and "text" in message:
                            chat_id = message["chat"]["id"]
                            user_text = message["text"]
                            logger.info(f"Received message from {chat_id}: {user_text}")

                            if user_text.strip() == "/start":
                                reply = "🌸 *Welcome to Serenity Lotus Spa* 🌸\n\nI'm Aura, your virtual spa concierge. How can I pamper you today? Feel free to ask about our massages, facials, or book an appointment!"
                            else:
                                reply = call_gemini(chat_id, user_text)

                            send_telegram_message(chat_id, reply)
        except Exception as e:
            logger.error(f"Polling error: {e}")

if __name__ == "__main__":
    main()
