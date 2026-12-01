"""
Toshkent Metropoliteni Yangiliklarini Formatlash Moduli.
AI tahlil natijalari mavjud bo'lganda tozalangan O'zbek lotin matnini, aks holda
yaxshilangan mahalliy tozalash orqali asl matnni chiroyli HTML va Caption formatiga keltiradi.
"""

import re
import html
import datetime
from email.utils import parsedate_to_datetime
from typing import Optional
from dataclasses import dataclass

from config import format_uz_time
from parsers.base import NewsItem
from core.filter import (
    detect_line_and_station,
    detect_metro_topic,
    is_resolution_text,
)


def parse_published_datetime(published_at: Optional[str]) -> Optional[datetime.datetime]:
    """ISO-8601 va RSS RFC-2822 sanalarni timezone-aware datetime ga aylantirish."""
    if not published_at:
        return None
    raw = str(published_at).strip()
    if not raw:
        return None

    try:
        dt = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except Exception:
        pass

    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except Exception:
        return None


def clean_raw_news_text(text: str) -> str:
    """
    Xom matndan reklama, bot/kanal havolalari, heshteg uyumlari va ortiqcha shovqinlarni tozalash.
    """
    if not text:
        return ""

    t = text

    # 1. URL va Telegram havolalarni tozalash (http, https, t.me)
    t = re.sub(r'https?://[^\s\)\]]+', '', t)
    t = re.sub(r'(?:t\.me|telegram\.me)/[^\s\)\]]+', '', t)

    # 2. @username havolalarni tozalash
    t = re.sub(r'@[a-zA-Z0-9_]{4,}', '', t)

    # 3. Keng tarqalgan reklama, chaqiriq va ortiqcha jumlalar
    noise_patterns = [
        r'(?i)bizga\s+obuna\s+b[oóõö][\'’`]?ling[:!\s]*',
        r'(?i)kanalga\s+a[\'’`]?zo\s+b[oóõö][\'’`]?ling[:!\s]*',
        r'(?i)kanalimizga\s+(?:obuna\s+b[oóõö][\'’`]?ling|qo[\'’`]?shiling|ulan(?:ing)?)[:!\s]*',
        r'(?i)rasmiy\s+kanalimizga\s+ulan(?:ing)?[:!\s]*',
        r'(?i)batafsil\s+(?:bu\s+yerda|havola\s+orqali|quyidagi|saytimizda|o[\'’`]?qing)[:!\s—-]*',
        r'(?i)k[oóõö][\'’`]?proq\s+yangiliklar[:!\s]*',
        r'(?i)подписывайтесь\s+на\s+(?:наш\s+)?канал[:!\s]*',
        r'(?i)читайте\s+(?:также|подробнее)[:!\s—-]*',
        r'(?i)barcha\s+huquqlar\s+himoyalangan\.?',
        r'(?i)все\s+права\s+защищены\.?',
        r'(?i)foto\s*:\s*[^\n]+',
        r'(?i)video\s*:\s*[^\n]+',
        r'(?i)manba\s*:\s*[^\n]+',
        r'(?i)reklama\s*:\s*[^\n]+',
        r'(?i)реклама\s*:\s*[^\n]+',
        # Qator oxiridagi yoki boshidagi faqat heshteglardan iborat bloklar
        r'(?m)^(?:\s*#[a-zA-Zа-яА-ЯёЁўЎқҚғҒҳҲ0-9_]+){2,}\s*$',
    ]
    for pat in noise_patterns:
        t = re.sub(pat, '', t)

    # 4. Bo'sh qavslar va yetim qolgan ishoraviy belgilarni tozalash
    t = re.sub(r'\(\s*\)|\[\s*\]', '', t)
    t = re.sub(r'(?m)^[\s👉👇🔗📌✅🔹🔸•|—-]+$', '', t)
    t = re.sub(r'(?m)[👉🔗]\s*$', '', t)

    # 5. Ortiqcha bo'shliqlar va bo'sh qatorlarni normallashtirish
    t = re.sub(r'[ \t]+', ' ', t)
    t = re.sub(r' *\n *', '\n', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    return t.strip()


def safe_truncate_words(text: str, max_len: int) -> str:
    """Matnni so'zlarni chala qoldirmasdan, butun so'z bo'yicha toza qisqartirish."""
    if not text or len(text) <= max_len:
        return (text or "").strip()
    truncated = text[:max_len]
    last_space = max(truncated.rfind(" "), truncated.rfind("\n"))
    if last_space > int(max_len * 0.55):
        truncated = truncated[:last_space]
    return truncated.rstrip(" ,;:-—") + "..."


def _strip_duplicate_title_prefix(title: str, content: str) -> str:
    """Agar matn boshida sarlavha aynan takrorlangan bo'lsa, takror qismini olib tashlaydi."""
    if not content:
        return ""
    t_norm = re.sub(r'\s+', ' ', title.rstrip('. ')).strip().lower()
    c_norm = re.sub(r'\s+', ' ', content).strip()
    if not t_norm or not c_norm:
        return content

    if c_norm.lower() == t_norm or c_norm.lower().rstrip('.') == t_norm:
        return ""

    # Sarlavha matnning dastlabki qismidan olingan bo'lsa (masalan birinchi gap yoki 100+ belgi)
    probe = t_norm[:min(len(t_norm), 80)]
    if len(probe) >= 25 and c_norm.lower().startswith(probe):
        # Agar to'liq sarlavha matn boshida bo'lsa, undan keyingi qismini qoldiramiz
        if c_norm.lower().startswith(t_norm):
            remainder = c_norm[len(t_norm):].lstrip(" .,:;—-\n")
            return remainder
    return content


@dataclass
class FormattedAlert:
    """Formatlangan metro xabari obyekti."""
    html_text: str
    caption_text: str
    line: str = ""
    station: str = ""
    topic: str = ""
    is_resolution: bool = False
    badge: str = "🚇 METRO XABARI"


def format_metro_alert(item: NewsItem, ai_result=None) -> FormattedAlert:
    """
    Yangilikni AI natijasi (agar mavjud bo'lsa) yoki mahalliy tozalash orqali
    chiroyli, toza HTML va Telegram Caption (<=1024 belgi) formatiga keltirish.
    """
    full_text = f"{item.title} {item.content}"
    local_line, local_station = detect_line_and_station(full_text)
    local_topic = detect_metro_topic(full_text)
    local_res = is_resolution_text(full_text)

    if ai_result is not None:
        line_val = getattr(ai_result, "line", "") or local_line or ""
        station_val = getattr(ai_result, "station", "") or local_station or ""
        topic = getattr(ai_result, "topic", "") or local_topic
        is_res = bool(getattr(ai_result, "is_resolution", False)) or local_res
        badge = getattr(ai_result, "badge", "") or (
            "🟢 HARAKAT QAYTA TIKLANDI" if is_res else (line_val or "🚇 METRO XABARI")
        )
        chosen_title = (getattr(ai_result, "title", "") or "").strip()
        chosen_summary = (getattr(ai_result, "summary", "") or "").strip()
    else:
        line_val = local_line or ""
        station_val = local_station or ""
        topic = local_topic
        is_res = local_res
        badge = "🟢 HARAKAT QAYTA TIKLANDI" if is_res else (line_val or "🚇 METRO XABARI")
        chosen_title = ""
        chosen_summary = ""

    now_str = format_uz_time(fmt="%H:%M | %d.%m.%Y")
    pub_dt = parse_published_datetime(item.published_at)
    if pub_dt is not None:
        now_str = format_uz_time(pub_dt, fmt="%H:%M | %d.%m.%Y")

    if not chosen_title:
        chosen_title = clean_raw_news_text(item.title.strip()) or item.title.strip()
        chosen_title = safe_truncate_words(chosen_title, 140)

    if not chosen_summary:
        chosen_summary = clean_raw_news_text(item.content.strip())
        chosen_summary = _strip_duplicate_title_prefix(chosen_title, chosen_summary)
    else:
        chosen_summary = _strip_duplicate_title_prefix(chosen_title, chosen_summary)

    clean_title = html.escape(chosen_title, quote=False)
    clean_source = html.escape(item.source_name.strip(), quote=False)
    tags_str = " ".join(item.tags) if item.tags else "#metro"

    # Sarlavha blokini shakllantirish (foydalanuvchi ko'rsatgan toza shablon)
    if is_res:
        header_line = "🟢 <b>HARAKAT QAYTA TIKLANDI | MONITORING XABARI</b>"
    else:
        header_line = "🚇 <b>METRO YANGILIK / MONITORING XABARI</b>"

    meta_lines = [
        f"📌 <b>Manba:</b> {clean_source}",
    ]
    loc_parts = []
    if line_val:
        loc_parts.append(html.escape(line_val, quote=False))
    if station_val:
        loc_parts.append(html.escape(station_val, quote=False))
    if loc_parts:
        meta_lines.append(f"📍 <b>Manzil:</b> {' | '.join(loc_parts)}")

    meta_lines.extend([
        f"🕒 <b>Vaqt:</b> {now_str}",
        f"🔍 <b>Belgilar:</b> <code>{html.escape(tags_str, quote=False)}</code>",
    ])
    meta_block = "\n".join(meta_lines)

    footer_full = (
        "────────────────────────\n"
        "<i>⚡ Xabar avtomatik ravishda aniqlanib, kross-dublikat tekshiruvidan o'tkazildi.</i>"
    )

    # To'liq HTML xabar (rasmsiz, matnli format)
    content_safe_full = html.escape(safe_truncate_words(chosen_summary, 900), quote=False) if chosen_summary else ""
    html_text = f"{header_line}\n\n{meta_block}\n\n📰 <b>Sarlavha:</b>\n<b>{clean_title}</b>\n\n"
    if content_safe_full and content_safe_full.lower() != clean_title.lower():
        html_text += f"📝 <b>Tafsilot:</b>\n{content_safe_full}\n\n"
    html_text += footer_full

    # Orqaga moslik uchun ixcham caption_text
    content_safe_caption = html.escape(safe_truncate_words(chosen_summary, 450), quote=False) if chosen_summary else ""
    caption_text = f"{header_line}\n\n{meta_block}\n\n📰 <b>Sarlavha:</b>\n<b>{clean_title}</b>\n\n"
    if content_safe_caption and content_safe_caption.lower() != clean_title.lower():
        caption_text += f"📝 <b>Tafsilot:</b>\n{content_safe_caption}\n\n"
    caption_text += footer_full

    return FormattedAlert(
        html_text=html_text,
        caption_text=caption_text,
        line=line_val,
        station=station_val,
        topic=topic,
        is_resolution=is_res,
        badge=badge,
    )


# Orqaga moslik (Backwards compatibility)
def format_original_news_html(item: NewsItem, badge: str = "🚇 METRO XABARI", result=None) -> str:
    return format_metro_alert(item, ai_result=result).html_text


def format_original_news_caption(item: NewsItem, badge: str = "🚇 METRO XABARI", result=None) -> str:
    return format_metro_alert(item, ai_result=result).caption_text
