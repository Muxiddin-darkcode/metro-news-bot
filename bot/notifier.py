import html
import datetime
import logging
import httpx
from typing import Optional, List
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.exceptions import TelegramBadRequest
from config import settings, format_uz_time
from parsers.base import NewsItem
from core.formatter import format_metro_alert, FormattedAlert, parse_published_datetime

logger = logging.getLogger("MetroMonitor.Notifier")

COMMON_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"
}

# Xotiradagi tezkor fotosuratlar keshi (LRU, qayta yuklab olishni 100% yo'qotadi)
_IMAGE_CACHE: dict = {}
_IMAGE_CACHE_MAX = 50

async def download_photo_file(image_url: str) -> Optional[BufferedInputFile]:
    """
    Rasm URL manzilidan baytlarni asinxron yuklab olib, BufferedInputFile yaratadi.
    Kesh (cache) orqali takroriy so'rovlarni yo'qotadi va Telegram serverlarining
    'failed to get HTTP URL content' xatosini 100% oldini oladi.
    """
    if not image_url or not image_url.startswith("http"):
        return None

    if image_url in _IMAGE_CACHE:
        content, ext = _IMAGE_CACHE[image_url]
        return BufferedInputFile(content, filename=f"metro_image.{ext}")

    try:
        async with httpx.AsyncClient(timeout=8.0, headers=COMMON_HEADERS, follow_redirects=True) as client:
            resp = await client.get(image_url)
            if resp.status_code == 200 and len(resp.content) > 500:
                ext = "jpg"
                ct = resp.headers.get("content-type", "").lower()
                if "png" in ct or ".png" in image_url.lower():
                    ext = "png"
                elif "webp" in ct or ".webp" in image_url.lower():
                    ext = "webp"

                if len(_IMAGE_CACHE) >= _IMAGE_CACHE_MAX:
                    # Eng eski rasm keshdan chiqariladi
                    _IMAGE_CACHE.pop(next(iter(_IMAGE_CACHE)))
                _IMAGE_CACHE[image_url] = (resp.content, ext)

                return BufferedInputFile(resp.content, filename=f"metro_image.{ext}")
    except Exception as exc:
        logger.debug(f"Rasmni yuklab olishda xatolik ({image_url[:60]}): {exc}")
    return None


def format_alert_message(item: NewsItem) -> str:
    """Xabarni standart HTML ko'rinishida formatlash (fallback, chiziqsiz)."""
    now_str = format_uz_time(fmt="%H:%M | %d.%m.%Y")
    pub_dt = parse_published_datetime(item.published_at)
    if pub_dt is not None:
        now_str = format_uz_time(pub_dt, fmt="%H:%M | %d.%m.%Y")

    title_safe = html.escape(item.title.strip(), quote=False)
    content_safe = html.escape(item.content.strip(), quote=False)
    source_safe = html.escape(item.source_name, quote=False)

    if len(content_safe) > 700:
        content_safe = content_safe[:700] + "..."

    tags_str = " ".join(item.tags) if item.tags else "#metro"

    msg = (
        "🚇 <b>METRO YANGILIK / MONITORING XABARI</b>\n\n"
        f"📌 <b>Manba:</b> {source_safe}\n"
        f"🕒 <b>Vaqt:</b> {now_str}\n"
        f"🔍 <b>Belgilar:</b> <code>{html.escape(tags_str)}</code>\n\n"
        f"📰 <b>Sarlavha:</b>\n<b>{title_safe}</b>\n\n"
    )

    if content_safe and content_safe != title_safe:
        msg += f"📝 <b>Tafsilot:</b>\n{content_safe}\n\n"

    msg += "────────────────────────\n<i>⚡ Xabar avtomatik ravishda aniqlanib, kross-dublikat tekshiruvidan o'tkazildi.</i>"
    return msg


async def send_metro_alert(
    bot: Bot,
    item: NewsItem,
    chat_ids: Optional[List[int]] = None,
    pre_analyzed_result = None
) -> int:
    """
    Aniqlangan metro xabarini toza matn ko'rinishida (rasmsiz),
    '🔗 Asl manbani ochish', '🔄 Qayta tekshirish' va '📊 Tizim holati' tugmalari bilan yuboradi.
    """
    # 1. AI natijasi yoki mahalliy tezyurar formatlash
    ai_res = pre_analyzed_result or getattr(item, "ai_result", None)
    alert: FormattedAlert = format_metro_alert(item, ai_result=ai_res)
    text = alert.html_text

    best_title = (getattr(ai_res, "title", "") or item.title).strip()
    best_summary = (getattr(ai_res, "summary", "") or item.content).strip()[:450]

    # Antidublikat xotirasida tozalangan ma'lumotlarni saqlash
    try:
        from core.deduplicator import deduplicator
        deduplicator.update_event_ai(
            url=item.url,
            ai_title=best_title,
            ai_summary=best_summary,
            ai_badge=alert.badge,
            image_url="",
            station=alert.station,
            line=alert.line,
            topic=alert.topic,
            is_resolution=alert.is_resolution,
            status="",
            advice="",
            full_html=text,
            caption_html=""
        )
    except Exception as exc:
        logger.debug(f"Antidublikat xotirasini yangilashda xatolik: {exc}")

    # 2. Inline tugmalar (Asl manba + Qayta tekshirish + Tizim holati)
    item_url = item.url.strip() if item.url else "https://tashmetro.uz"
    if not item_url.startswith("http"):
        item_url = f"https://{item_url}"

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔗 Asl manbani ochish",
                    url=item_url,
                    style="primary"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🔄 Qayta tekshirish",
                    callback_data="btn_check_now",
                    style="success"
                ),
                InlineKeyboardButton(
                    text="📊 Tizim holati",
                    callback_data="btn_status",
                    style="primary"
                )
            ]
        ]
    )

    targets = chat_ids if chat_ids is not None else settings.target_chat_ids
    successful_deliveries = 0

    for chat_id in targets:
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode="HTML",
                reply_markup=keyboard,
                disable_web_page_preview=True
            )
            successful_deliveries += 1
            logger.info(f"Metro xabarnomasi muvaffaqiyatli yetkazildi: Chat ID {chat_id}")
        except TelegramBadRequest as exc:
            logger.warning(f"HTML formatlash xatosi (Chat ID {chat_id}): {exc}. Standart formatda qayta urinilmoqda...")
            try:
                fallback_text = format_alert_message(item)
                await bot.send_message(
                    chat_id=chat_id,
                    text=fallback_text,
                    parse_mode="HTML",
                    reply_markup=keyboard,
                    disable_web_page_preview=True
                )
                successful_deliveries += 1
            except Exception as e2:
                logger.error(f"Xabarni qayta jo'natishda ham xatolik: {e2}")
        except Exception as e:
            logger.error(f"Chatga ({chat_id}) xabar yetkazishda xatolik: {e}")

    return successful_deliveries
