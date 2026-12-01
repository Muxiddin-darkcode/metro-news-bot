import re
import logging
import asyncio
import httpx
from bs4 import BeautifulSoup
from typing import List, Optional
from parsers.base import NewsItem

logger = logging.getLogger("MetroMonitor.TelegramParser")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "uz,ru,en;q=0.9",
}

def _parse_telegram_html(
    html_text: str,
    clean_username: str,
    channel_name: str,
    limit: int
) -> List[NewsItem]:
    """
    Sinxron CPU-bound HTML parse jarayoni.
    Worker threadda bajariladi, asosiy asyncio event loopni zarracha bloklamaydi.
    """
    items: List[NewsItem] = []
    # Agar sahifada xabarlar umuman bo'lmasa, og'ir DOM daraxti tuzilmaydi
    if not html_text or "tgme_widget_message" not in html_text:
        return items

    soup = BeautifulSoup(html_text, "lxml")
    posts = soup.find_all("div", class_="tgme_widget_message")
    
    # Eng so'nggi postlardan limit miqdorda olish
    for post in posts[-limit:]:
        post_id = post.get("data-post", "")
        
        # Matnni qidirish
        text_el = post.find("div", class_="tgme_widget_message_text")
        text = text_el.get_text(separator="\n", strip=True) if text_el else ""
        
        # Agar matn bo'lmasa (faqat rasm/stiker), davom etish
        if not text:
            continue

        # Havola va vaqt
        date_el = post.find("a", class_="tgme_widget_message_date")
        post_url = date_el.get("href", f"https://t.me/{post_id}") if date_el else f"https://t.me/{post_id}"
        time_el = post.find("time")
        published_at = time_el.get("datetime") if time_el else None

        # Sarlavha va matnni toza, so'zni uzmasdan ajratib olish
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        # Boshidagi faqat heshteg yoki @kanaldan iborat shovqin qatorlarni o'tkazib yuborish
        while len(lines) > 1 and (
            lines[0].startswith("#")
            or lines[0].startswith("@")
            or len(re.sub(r'[^\w]', '', lines[0])) < 4
        ):
            lines.pop(0)

        if not lines:
            title = f"Telegram xabari (@{clean_username})"
            content = text
        elif len(lines) == 1:
            single = lines[0]
            # Birinchi jumlani yoki so'z chegarasida qisqa sarlavhani ajratish
            sent_m = re.match(r'^(.{20,140}?[.!?])(?:\s+|$)', single)
            if sent_m:
                title = sent_m.group(1).strip()
                rest = single[sent_m.end():].strip()
                content = rest if rest else single
            elif len(single) > 140:
                cut = single[:140]
                sp = cut.rfind(" ")
                title = (cut[:sp] if sp > 60 else cut).rstrip(" ,;:-—") + "..."
                content = single
            else:
                title = single
                content = ""
        else:
            first = lines[0]
            if len(first) > 140:
                cut = first[:140]
                sp = cut.rfind(" ")
                title = (cut[:sp] if sp > 60 else cut).rstrip(" ,;:-—") + "..."
                content = "\n".join(lines)
            else:
                title = first
                content = "\n".join(lines[1:])

        # Manba nomini chiroyli formatlash
        if not channel_name or channel_name.strip().lstrip("@").lower() == clean_username.lower():
            display_name = f"Telegram / @{clean_username}"
        else:
            display_name = f"Telegram / {channel_name} (@{clean_username})"

        # Xabardagi rasmni (foto yoki video thumbnail) ajratib olish
        image_url = None
        photo_wrap = post.find("a", class_="tgme_widget_message_photo_wrap")
        if photo_wrap:
            style_attr = photo_wrap.get("style", "")
            m = re.search(r"background-image:url\(['\"]?(https?://[^'\"]+)['\"]?\)", style_attr)
            if m:
                image_url = m.group(1)

        if not image_url:
            video_thumb = post.find("i", class_="tgme_widget_message_video_thumb")
            if video_thumb:
                style_attr = video_thumb.get("style", "")
                m = re.search(r"background-image:url\(['\"]?(https?://[^'\"]+)['\"]?\)", style_attr)
                if m:
                    image_url = m.group(1)

        item = NewsItem(
            title=title,
            content=content,
            url=post_url,
            source_name=display_name,
            source_type="telegram",
            raw_id=post_id or post_url,
            published_at=published_at,
            image_url=image_url
        )
        items.append(item)

    return items

async def fetch_telegram_channel(
    client: httpx.AsyncClient,
    username: str,
    channel_name: str,
    limit: int = 8
) -> List[NewsItem]:
    """
    Telegram ochiq kanalidan eng so'nggi postlarni oladi (https://t.me/s/{username}).
    Hech qanday bot tokeni, API sessiyasi yoki telefon raqamsiz ishlaydi.
    """
    clean_username = username.strip().lstrip("@")
    url = f"https://t.me/s/{clean_username}"

    try:
        req_timeout = httpx.Timeout(8.0, connect=4.0)
        response = await client.get(url, headers=HEADERS, timeout=req_timeout, follow_redirects=True)
        if response.status_code != 200:
            logger.warning(f"Telegram kanal ochilmadi: @{clean_username} (status: {response.status_code})")
            return []

        # CPU-talab parsingni alohida worker threadda bajaramiz
        return await asyncio.to_thread(_parse_telegram_html, response.text, clean_username, channel_name, limit)

    except httpx.TimeoutException:
        logger.debug(f"Telegram kanal so'rov vaqti tugadi (timeout): @{clean_username}")
    except Exception as e:
        logger.warning(f"Telegram kanalni o'qishda xatolik (@{clean_username}): {e}")

    return []
