import os
import logging
import urllib.request
import json
import sqlite3

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = "9238583065:AAEVoMG_VWcRroxz6dHjTdWR7WGkGOI5pd8"
GEMINI_API_KEY = "AIzaSyDV7bjdvWDwrBJOeRfslUE45hqj9c6k4-o"
MODEL_NAME = "gemini-2.5-flash"
DB_PATH = "/data/data/com.termux/files/home/downloads/spa_bot/spa_chat.db"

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
4. IMPORTANT: Keep track of customer preferences, names, and bookings mentioned in conversation. Give varied, contextual, helpful responses to every unique question. Never repeat the canned greeting unless it's the very first /start interaction.
"""

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER,
            role TEXT,
            content TEXT
        )
    ''')
    conn.commit()
    conn.close()

def get_history(chat_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id ASC', (chat_id,))
    rows = cursor.fetchall()
    conn.close()

    history = []
    for role, content in rows:
        history.append({"role": role, "parts": [{"text": content}]})
    return history

def save_message(chat_id, role, content):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('INSERT INTO messages (chat_id, role, content) VALUES (?, ?, ?)', (chat_id, role, content))
    conn.commit()
    conn.close()

def call_gemini(chat_id, user_message):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent?key={GEMINI_API_KEY}"
    headers = {"Content-Type": "application/json"}

    # Save user message to SQLite database
    save_message(chat_id, "user", user_message)

    # Retrieve full conversation history for this customer ID
    history = get_history(chat_id)

    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": history
    }

    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            candidates = res_data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    bot_reply = parts[0].get("text", "I'm sorry, I couldn't process that.")
                    save_message(chat_id, "model", bot_reply)
                    return bot_reply
    except Exception as e:
        logger.error(f"Gemini API error: {e}")
    return "Namaste! How may I assist your relaxation journey today?"

def send_telegram_message(chat_id, text):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req)
    except Exception as e:
        logger.error(f"Telegram send error: {e}")

def main():
    init_db()
    logger.info("Starting Serenity Lotus Spa Telegram Bot with SQLite Persistent Memory...")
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
