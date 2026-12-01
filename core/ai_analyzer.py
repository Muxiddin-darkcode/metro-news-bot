"""
Toshkent Metropoliteni Xabarlarini AI Verifikatsiya va Matn Sifatini Oshirish Moduli.
Dual-Provider: Google Gemini API + OpenRouter Fallback.
Agar API kalitlari kiritilmagan yoki AI o'chirilgan bo'lsa, 0ms mahalliy dvigatelga tushadi.
"""

import re
import json
import logging
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field
import httpx

from config import settings
from parsers.base import NewsItem
from core.formatter import (
    clean_raw_news_text,
    safe_truncate_words,
    format_metro_alert,
    format_original_news_html,
    format_original_news_caption,
    FormattedAlert,
)
from core.filter import (
    detect_line_and_station,
    detect_metro_topic,
    is_resolution_text,
    is_disruption_text,
)

logger = logging.getLogger("MetroMonitor.AIAnalyzer")

# Krill harflari va transliteratsiya
CYRILLIC_TO_LATIN_MAP = {
    'А': 'A', 'а': 'a', 'Б': 'B', 'б': 'b', 'В': 'V', 'в': 'v',
    'Г': 'G', 'г': 'g', 'Д': 'D', 'д': 'd', 'Ё': 'Yo', 'ё': 'yo',
    'Ж': 'J', 'ж': 'j', 'З': 'Z', 'з': 'z', 'И': 'I', 'и': 'i',
    'Й': 'Y', 'й': 'y', 'К': 'K', 'к': 'k', 'Л': 'L', 'л': 'l',
    'М': 'M', 'м': 'm', 'Н': 'N', 'н': 'n', 'О': 'O', 'о': 'o',
    'П': 'P', 'п': 'p', 'Р': 'R', 'р': 'r', 'С': 'S', 'с': 's',
    'Т': 'T', 'т': 't', 'У': 'U', 'у': 'u', 'Ф': 'F', 'ф': 'f',
    'Х': 'X', 'х': 'x', 'Ц': 'Ts', 'ц': 'ts', 'Ч': 'Ch', 'ч': 'ch',
    'Ш': 'Sh', 'ш': 'sh', 'Щ': 'Sh', 'щ': 'sh', 'Ъ': "'", 'ъ': "'",
    'Ы': 'I', 'ы': 'i', 'Ь': '', 'ь': '', 'Э': 'E', 'э': 'e', 'Е': 'E', 'е': 'e',
    'Ю': 'Yu', 'ю': 'yu', 'Я': 'Ya', 'я': 'ya',
    'Ў': "O'", 'ў': "o'", 'Ғ': "G'", 'ғ': "g'", 'Қ': "Q", 'қ': "q", 'Ҳ': "H", 'ҳ': "h"
}


def contains_cyrillic(text: str) -> bool:
    """Matnda kirill harflari bor-yo'qligini tekshirish."""
    return bool(re.search(r'[а-яА-ЯёЁўЎқҚғҒҳҲ]', text or ""))


def cyrillic_to_latin(text: str) -> str:
    """Kirillcha matnni O'zbek lotin alifbosiga o'tkazish."""
    if not text:
        return ""
    return "".join(CYRILLIC_TO_LATIN_MAP.get(char, char) for char in text)


def normalize_model_name(model: str, default_model: str) -> str:
    """Model nomlarini OpenRouter va Gemini API talablariga moslashtirish."""
    m = model.strip() if model else ""
    if not m:
        return default_model
    if "llama-3.3-70b" in m.lower() and "meta-llama/" not in m.lower():
        return "meta-llama/llama-3.3-70b-instruct"
    if "gemini" in m.lower() and ("3.5" in m.lower() or "2.0-flash-exp" in m.lower()):
        return "gemini-1.5-flash"
    return m


CATEGORY_BADGES = {
    "EMERGENCY": "🔴 SHOSHILINCH: HARAKAT TO'XTATILDI",
    "WARNING": "🟡 DIQQAT: HARAKAT O'ZGARISHI",
    "RESOLUTION": "🟢 HARAKAT QAYTA TIKLANDI",
    "NEWS": "🟢 METRO YANGILIGI",
    "INFO": "ℹ️ RASMIY AXBOROT",
}

METRO_AI_SYSTEM_PROMPT = """Sen Toshkent Metropoliteni yangiliklari bo'yicha professional muharrir va aqlli filtrsan.
Sening ikkita vazifang bor:
1. VERIFIKATSIYA (is_metro): Post HAQIQATDAN HAM Toshkent metrosining o'ziga (poyezdlar, bekatlar, yo'nalishlar, nosozliklar, kechikishlar, harakat tiklanishi, ta'mirlash, tarif/ATTO, yangi vagonlar, metropoliten rasmiy bayonotlari, metro ichidagi hodisalar) tegishli ekanligini tekshirish.
2. TAHRIR VA FORMATLASH: Agar post Toshkent metrosiga oid bo'lsa (is_metro: true), xom va tartibsiz matnni (ruscha, kirillcha yoki reklama/heshteglar aralashgan matnni) toza, aniq, tushunarli O'zbek LOTIN alifbosida qayta tahrirlab berish.

QAT'IY RAD ETILADIGAN SOXTA POSTLAR (is_metro: false):
- Ko'chmas mulk, kvartira, ofis, do'kon, biznes sotish/ijara reklamalari ("metro yonida", "metroga 5 daqiqa", "у метро").
- Ish o'rinlari / vakansiyalar ("metro yaqinidagi kafega xodim kerak").
- Chet el metrolari (Moskva, Sankt-Peterburg, Baku, Tbilisi, Istanbul, London, Parij, Pekin, Tokio, Dubay, Seul, Olmaota va h.k. — hatto matnda O'zbekiston yoki Toshkent sayyohlari tilga olingan bo'lsa ham).
- Elektr podstansiyalari ("подстанция"), gaz/temiryo'l/nasos stansiyalari ("станция закрыта").
- Avtomobil yo'llaridagi YTH/tirbandliklar ("Kichik halqa yo'li", "Katta halqa yo'li" ko'chasi), avtobus/metrobus xabarlari.
- Sport masofalari ("100 metr", "200 metr suzish/yugurish"), metrologiya, santimetr, "Metro Cash & Carry" do'koni, "Metro 2033", mehmonxona/kino.
- Metrodan tashqari oddiy shahar voqealari (masalan: "Pushkin haykali", "Chorsu bozorida narxlar", "IT Texnoparkda tadbir", "Bodomzor mahallasida gaz o'chdi", "Xalqlar do'stligi saroyida konsert").

TAHRIRLASH QOIDALARI (faqat is_metro: true bo'lganda):
- Hech qanday fakt, raqam, vaqt yoki bekat nomini o'ylab topma! Faqat asl matndagi faktlarga tayan.
- Ruscha yoki kirillcha matnni ravon O'zbek LOTIN tiliga tarjima/transliteratsiya qilib ixchamlashtir.
- Kanal reklamalari, "obuna bo'ling", URL, @username, ortiqcha emoji va takrorlarni olib tashla.
- "clean_title": 1 qatorli aniq, professional sarlavha (uzog'i 110 belgi, so'z yarmida uzilmasin).
- "clean_summary": 2-4 ta aniq va ravon gapdan iborat toza xulosa (200-550 belgi oralig'ida).

FAQAT quyidagi JSON formatda javob ber (boshqa matn yozma):
{
  "is_metro": true,
  "confidence": 0.96,
  "category": "EMERGENCY | WARNING | RESOLUTION | NEWS | INFO",
  "line": "🔴 Chilonzor yo'li | 🔵 O'zbekiston yo'li | 🟢 Yunusobod yo'li | 🟣 Yerusti halqa yo'li | ",
  "station": "Bekat nomi (masalan: 📌 Novza bekati) yoki bo'sh string",
  "topic": "Qisqa mavzu nomi (masalan: Harakat va oraliq intervallar)",
  "is_resolution": false,
  "clean_title": "Toza sarlavha (O'zbek lotin)",
  "clean_summary": "Toza va ravon asosiy matn (O'zbek lotin)",
  "reason": "1 jumlalik sabab"
}"""


@dataclass
class AIAnalysisResult:
    """AI yoki mahalliy dvigatel tahlil natijasi."""
    success: bool = True
    is_metro: bool = True
    confidence: float = 1.0
    category: str = "NEWS"
    badge: str = "🚇 METRO XABARI"
    line: str = ""
    station: str = ""
    topic: str = ""
    is_resolution: bool = False
    title: str = ""
    summary: str = ""
    station_and_line: str = ""
    incident_status: str = ""
    key_points: List[str] = field(default_factory=list)
    advice: str = ""
    reason: str = "Mahalliy deterministik filtr tasdiqladi"
    provider_used: str = "Mahalliy tezyurar filtr"
    model_name: str = "local-engine"
    error_message: Optional[str] = None

    def to_telegram_html(self, item: NewsItem) -> str:
        return format_metro_alert(item, ai_result=self).html_text

    def to_telegram_caption_html(self, item: NewsItem) -> str:
        return format_metro_alert(item, ai_result=self).caption_text


class AIAnalyzer:
    """
    Dual-Provider AI Tahlilchi va Matn Formatlovchi (Gemini + OpenRouter Fallback).
    API kalitlari mavjud bo'lmasa yoki AI o'chirilgan bo'lsa, yaxshilangan mahalliy rejimda ishlaydi.
    """

    def __init__(self):
        self._sync_config()

    def _sync_config(self) -> None:
        self.enabled: bool = bool(getattr(settings, "AI_ENABLED", True))
        self.gemini_api_key: str = (getattr(settings, "GEMINI_API_KEY", "") or "").strip()
        self.gemini_model: str = normalize_model_name(
            getattr(settings, "GEMINI_MODEL", "gemini-2.0-flash"),
            "gemini-2.0-flash",
        )
        self.openrouter_api_key: str = (getattr(settings, "OPENROUTER_API_KEY", "") or "").strip()
        self.openrouter_model: str = normalize_model_name(
            getattr(settings, "OPENROUTER_MODEL", "google/gemini-2.0-flash-001"),
            "google/gemini-2.0-flash-001",
        )
        self.timeout: float = float(getattr(settings, "AI_TIMEOUT", 15.0))
        self.min_confidence: float = float(getattr(settings, "AI_MIN_CONFIDENCE", 0.70))

    @property
    def has_any_provider(self) -> bool:
        self._sync_config()
        return bool(self.gemini_api_key or self.openrouter_api_key)

    def get_status_info(self) -> Dict[str, Any]:
        self._sync_config()
        providers = []
        if self.gemini_api_key:
            providers.append(f"Gemini ({self.gemini_model})")
        if self.openrouter_api_key:
            providers.append(f"OpenRouter ({self.openrouter_model})")
        active_ai = self.enabled and bool(providers)
        return {
            "ai_enabled": active_ai,
            "configured": bool(providers),
            "providers": providers,
            "engine": " + ".join(providers) if active_ai else "Mahalliy Deterministik Dvigatel",
            "gemini_configured": bool(self.gemini_api_key),
            "openrouter_configured": bool(self.openrouter_api_key),
            "gemini_model": self.gemini_model,
            "openrouter_model": self.openrouter_model,
        }

    async def verify_metro_news(self, item: NewsItem) -> AIAnalysisResult:
        return await self.analyze_news(item)

    async def analyze_news(self, item: NewsItem) -> AIAnalysisResult:
        """Xabarni avval AI (Gemini -> OpenRouter) orqali tahlil qiladi, bo'lmasa mahalliy fallback."""
        self._sync_config()

        if not self.enabled or not self.has_any_provider:
            return self._build_local_result(item)

        user_prompt = self._build_user_prompt(item)
        errors: List[str] = []

        if self.gemini_api_key:
            try:
                res = await self._call_gemini(user_prompt, item)
                res.provider_used = "Google Gemini"
                res.model_name = self.gemini_model
                return res
            except Exception as ge:
                errors.append(f"Gemini: {ge}")
                logger.warning(f"Gemini AI xatosi (fallback ga o'tilmoqda): {ge}")

        if self.openrouter_api_key:
            try:
                res = await self._call_openrouter(user_prompt, item)
                res.provider_used = "OpenRouter"
                res.model_name = self.openrouter_model
                return res
            except Exception as oe:
                errors.append(f"OpenRouter: {oe}")
                logger.warning(f"OpenRouter AI xatosi (mahalliy rejimga o'tilmoqda): {oe}")

        local_res = self._build_local_result(item)
        local_res.error_message = "; ".join(errors) if errors else None
        local_res.provider_used = "Mahalliy fallback (AI xato)"
        return local_res

    def _build_user_prompt(self, item: NewsItem) -> str:
        raw_title = clean_raw_news_text(item.title or "")
        raw_content = clean_raw_news_text(item.content or "")
        return (
            f"Manba: {item.source_name}\n"
            f"Sarlavha: {raw_title[:300]}\n"
            f"Matn:\n{raw_content[:2000]}"
        )

    async def _call_gemini(self, user_prompt: str, item: NewsItem) -> AIAnalysisResult:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.gemini_model}:generateContent?key={self.gemini_api_key}"
        )
        payload = {
            "systemInstruction": {"parts": [{"text": METRO_AI_SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 512,
                "responseMimeType": "application/json",
            },
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 429:
                raise RuntimeError("Rate limit (429)")
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")

            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise RuntimeError("Bo'sh javob qaytardi")
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            if not text:
                raise RuntimeError("Matn qismi bo'sh")
            return self._parse_json_response(text, item)

    async def _call_openrouter(self, user_prompt: str, item: NewsItem) -> AIAnalysisResult:
        url = "https://openrouter.ai/api/v1/chat/completions"
        payload = {
            "model": self.openrouter_model,
            "messages": [
                {"role": "system", "content": METRO_AI_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.1,
            "max_tokens": 512,
        }
        headers = {
            "Authorization": f"Bearer {self.openrouter_api_key}",
            "HTTP-Referer": "https://tashmetro-bot.local",
            "X-Title": "Tashkent Metro Monitor",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code == 429:
                raise RuntimeError("Rate limit (429)")
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")

            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError("Bo'sh javob qaytardi")
            text = (choices[0].get("message", {}).get("content") or "").strip()
            if not text:
                raise RuntimeError("Kontent bo'sh")
            return self._parse_json_response(text, item)

    def _parse_json_response(self, text: str, item: NewsItem) -> AIAnalysisResult:
        """AI JSON javobini xavfsiz o'qish va mahalliy tekshiruv bilan boyitish."""
        clean_json = text.strip()
        if "```json" in clean_json:
            m = re.search(r"```json\s*(.*?)\s*```", clean_json, re.DOTALL)
            if m:
                clean_json = m.group(1).strip()
        elif "```" in clean_json:
            m = re.search(r"```\s*(.*?)\s*```", clean_json, re.DOTALL)
            if m:
                clean_json = m.group(1).strip()

        first_brace = clean_json.find("{")
        last_brace = clean_json.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            clean_json = clean_json[first_brace:last_brace + 1]

        try:
            data = json.loads(clean_json)
            if not isinstance(data, dict):
                raise ValueError("JSON dict emas")
        except Exception as exc:
            raise RuntimeError(f"JSON parse xatosi: {exc}")

        raw_is_metro = data.get("is_metro", True)
        if isinstance(raw_is_metro, str):
            is_metro = raw_is_metro.strip().lower() in ("true", "1", "yes", "ha")
        else:
            is_metro = bool(raw_is_metro)

        try:
            confidence = max(0.0, min(1.0, float(data.get("confidence", 0.9))))
        except Exception:
            confidence = 0.85

        if confidence < self.min_confidence:
            is_metro = False

        category = str(data.get("category", "NEWS")).upper().strip()
        if category not in CATEGORY_BADGES:
            category = "NEWS"

        full_text = f"{item.title} {item.content}"
        local_line, local_station = detect_line_and_station(full_text)
        is_res = bool(data.get("is_resolution", False)) or category == "RESOLUTION" or is_resolution_text(full_text)
        if is_res:
            category = "RESOLUTION"

        line_val = str(data.get("line") or "").strip() or (local_line or "")
        station_val = str(data.get("station") or "").strip() or (local_station or "")
        if station_val and not station_val.startswith("📌"):
            station_val = f"📌 {station_val}"

        topic_val = str(data.get("topic") or "").strip() or detect_metro_topic(full_text)
        badge = CATEGORY_BADGES.get(category, line_val or "🚇 METRO XABARI")
        if category == "NEWS" and line_val:
            badge = line_val

        clean_title = str(data.get("clean_title") or "").strip()
        clean_summary = str(data.get("clean_summary") or "").strip()
        reason = str(data.get("reason") or "").strip()

        # Agar AI sarlavha/xulosani bo'sh qaytarsa, mahalliy tozalashdan olamiz
        if not clean_title:
            clean_title = safe_truncate_words(clean_raw_news_text(item.title), 110)
        if not clean_summary:
            clean_summary = safe_truncate_words(clean_raw_news_text(item.content), 600)

        # Lotin alifbosi kafolati
        if contains_cyrillic(clean_title):
            clean_title = cyrillic_to_latin(clean_title)
        if contains_cyrillic(clean_summary):
            clean_summary = cyrillic_to_latin(clean_summary)

        return AIAnalysisResult(
            success=True,
            is_metro=is_metro,
            confidence=confidence,
            category=category,
            badge=badge,
            line=line_val,
            station=station_val,
            topic=topic_val,
            is_resolution=is_res,
            title=clean_title,
            summary=clean_summary,
            reason=reason or ("AI tasdiqladi" if is_metro else "AI metroga aloqador emas deb rad etdi"),
        )

    def _build_local_result(self, item: NewsItem) -> AIAnalysisResult:
        alert = format_metro_alert(item)
        full_text = f"{item.title} {item.content}"
        if alert.is_resolution:
            category = "RESOLUTION"
        elif is_disruption_text(full_text):
            category = "EMERGENCY"
        else:
            category = "NEWS"

        clean_title = safe_truncate_words(clean_raw_news_text(item.title), 120)
        clean_summary = safe_truncate_words(clean_raw_news_text(item.content), 650)

        return AIAnalysisResult(
            success=True,
            is_metro=True,
            confidence=1.0,
            category=category,
            badge=alert.badge,
            line=alert.line,
            station=alert.station,
            topic=alert.topic,
            is_resolution=alert.is_resolution,
            title=clean_title,
            summary=clean_summary,
            reason="Mahalliy tezyurar filtr orqali tasdiqlandi",
            provider_used="Mahalliy filtr",
            model_name="local-engine",
        )

    def _build_fallback_result(self, item: NewsItem, reason: str = "") -> AIAnalysisResult:
        res = self._build_local_result(item)
        if contains_cyrillic(res.title):
            res.title = cyrillic_to_latin(res.title)
        if contains_cyrillic(res.summary):
            res.summary = cyrillic_to_latin(res.summary)
        if reason:
            res.reason = reason
        return res


ai_analyzer = AIAnalyzer()
