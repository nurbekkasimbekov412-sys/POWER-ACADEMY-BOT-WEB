import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    bot_token: str
    admin_ids: list[int]
    db_path: str
    banner_image: str
    # Texnik server (Webhook) sozlamalari
    run_mode: str  # "polling" yoki "webhook"
    webhook_url: str
    webhook_path: str
    web_host: str
    web_port: int


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise ValueError("BOT_TOKEN .env faylida ko'rsatilmagan!")

    raw_admins = os.getenv("ADMIN_IDS", "")
    admin_ids = [
        int(x.strip()) for x in raw_admins.split(",") if x.strip().isdigit()
    ]

    db_path = os.getenv("DB_PATH", "power_academy.sqlite3").strip() or "power_academy.sqlite3"
    banner_image = os.getenv("BANNER_IMAGE", "assets/academy.jpg").strip()

    run_mode = os.getenv("RUN_MODE", "polling").strip().lower()
    webhook_url = os.getenv("WEBHOOK_URL", "").strip()
    webhook_path = os.getenv("WEBHOOK_PATH", "/webhook/power-academy").strip()
    web_host = os.getenv("WEB_HOST", "0.0.0.0").strip()
    web_port = int(os.getenv("WEB_PORT", "8080").strip() or "8080")

    return Config(
        bot_token=token,
        admin_ids=admin_ids,
        db_path=db_path,
        banner_image=banner_image,
        run_mode=run_mode,
        webhook_url=webhook_url,
        webhook_path=webhook_path,
        web_host=web_host,
        web_port=web_port,
    )