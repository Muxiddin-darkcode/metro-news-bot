import os
import logging
from pathlib import Path
from typing import List, Set
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

class Settings(BaseSettings):
    BOT_TOKEN: str = "YOUR_TELEGRAM_BOT_TOKEN_HERE"
    
    # 3 ta alohida Admin Telegram ID o'zgaruvchilari
    ADMIN_ID_1: str = ""
    ADMIN_ID_2: str = ""
    ADMIN_ID_3: str = ""
    
    # Umumiy ro'yxat varianti (ixtiyoriy, vergul bilan)
    ADMIN_IDS: str = ""
    GROUP_ID: str = ""
    CHECK_INTERVAL_SECONDS: int = 60
    MAX_CONCURRENT_REQUESTS: int = 20
    SIMILARITY_THRESHOLD: float = 0.65
    
    # Path settings
    SOURCES_FILE: Path = DATA_DIR / "sources.json"
    SEEN_POSTS_FILE: Path = DATA_DIR / "seen_posts.json"
    SEEN_FINGERPRINTS_FILE: Path = DATA_DIR / "seen_fingerprints.json"
    
    # Parsing limits
    MAX_SEEN_CACHE_SIZE: int = 5000
    REQUEST_TIMEOUT: float = 10.0

    # AI Tahlilchi va Matn Sifatini Oshirish (Gemini + OpenRouter Fallback)
    AI_ENABLED: bool = True
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "google/gemini-2.0-flash-001"
    AI_TIMEOUT: float = 15.0
    AI_MIN_CONFIDENCE: float = 0.70

    # Ixtiyoriy HTTP health/logs endpointlari uchun token
    HEALTH_AUTH_TOKEN: str = ""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    @property
    def admin_id_list(self) -> List[int]:
        import re
        ids: List[int] = []
        raw_list = [
            self.ADMIN_ID_1,
            self.ADMIN_ID_2,
            self.ADMIN_ID_3,
            self.ADMIN_IDS,
            os.environ.get("ADMIN_1", ""),
            os.environ.get("ADMIN_2", ""),
            os.environ.get("ADMIN_3", ""),
            os.environ.get("ADMIN_IDS", ""),
            os.environ.get("ADMINS", ""),
            os.environ.get("ADMIN", "")
        ]
        for val in raw_list:
            if val:
                for match in re.findall(r'\d+', str(val)):
                    v = int(match)
                    if v not in ids:
                        ids.append(v)
        # Agar hech qanday o'zgaruvchi berilmagan bo'lsa, asosiy adminlar
        if not ids:
            return [6648563749, 240775367, 337332277]
        return ids

    @property
    def group_id_list(self) -> List[int]:
        import re
        raw = os.environ.get("GROUP_ID", self.GROUP_ID)
        return [int(x) for x in re.findall(r'-?\d+', str(raw))]

    @property
    def target_chat_ids(self) -> List[int]:
        """Adminlar va guruh(lar)ning barcha unikal ID lari."""
        res = []
        for cid in self.admin_id_list + self.group_id_list:
            if cid not in res:
                res.append(cid)
        return res

settings = Settings()

from datetime import datetime, timezone, timedelta

# O'zbekiston vaqti (Toshkent: UTC+5)
# Har qanday server (Render, Railway, Docker, VPS) da aniq O'zbekiston vaqtini ta'minlaydi
UZ_TZ = timezone(timedelta(hours=5))

def uz_now() -> datetime:
    """O'zbekiston (Toshkent: UTC+5) bo'yicha joriy vaqt."""
    return datetime.now(UZ_TZ)

def format_uz_time(dt_or_timestamp=None, fmt: str = "%H:%M:%S | %d.%m.%Y") -> str:
    """
    O'zbekiston vaqti (UTC+5) bo'yicha chiroyli formatda vaqt matnini qaytaradi.
    dt_or_timestamp: float (timestamp), datetime ob'ekti yoki None (joriy vaqt).
    """
    if dt_or_timestamp is None:
        dt = uz_now()
    elif isinstance(dt_or_timestamp, (int, float)):
        dt = datetime.fromtimestamp(dt_or_timestamp, tz=UZ_TZ)
    elif isinstance(dt_or_timestamp, datetime):
        if dt_or_timestamp.tzinfo is None:
            dt = dt_or_timestamp.replace(tzinfo=timezone.utc).astimezone(UZ_TZ)
        else:
            dt = dt_or_timestamp.astimezone(UZ_TZ)
    else:
        return "Noma'lum"
    return dt.strftime(fmt)

class UzFormatter(logging.Formatter):
    """Loglarda har doim O'zbekiston vaqtini (UTC+5) ko'rsatuvchi formatlovchi."""
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=UZ_TZ)
        if datefmt:
            return dt.strftime(datefmt)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

import collections

log_buffer = collections.deque(maxlen=300)

class BufferLogHandler(logging.Handler):
    def emit(self, record):
        try:
            log_buffer.append(self.format(record))
        except Exception:
            pass

_buf_handler = BufferLogHandler()
_buf_handler.setFormatter(UzFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))

# Configure standardized logging with Uzbekistan Time
_log_handler = logging.StreamHandler()
_log_handler.setFormatter(UzFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))

logging.basicConfig(
    level=logging.INFO,
    handlers=[_log_handler, _buf_handler]
)
logger = logging.getLogger("MetroMonitor")

def get_recent_logs(lines: int = 25) -> str:
    """Oxirgi tizim loglarini matn ko'rinishida olish."""
    if not log_buffer:
        return "Hozircha tizim loglari mavjud emas."
    selected = list(log_buffer)[-lines:]
    return "\n".join(selected)


