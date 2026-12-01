"""
Metro Monitoring Bot - Kengaytirilgan Admin Boshqaruv Paneli va Handlerlar.
aiogram 3.x asosida to'liq asinxron ishlaydi.
Barcha boshqaruv qat'iy ravishda Reply Keyboard (rangli tugmalar) orqali amalga oshiriladi.
Faqatgina alohida yangilik postlarida '🔗 Asl manbani ochish' inline tugmasi qoldirilgan.
Matnlarda separator chiziqlar o'rniga toza paragraflar (bo'sh qatorlar) qo'llangan.
"""

import re
import html
import time
import asyncio
import datetime
from typing import Optional, List, Dict

from aiogram import Router, F
from aiogram.filters import Command, StateFilter
from aiogram.types import Message, CallbackQuery, ReplyKeyboardRemove
from aiogram.fsm.context import FSMContext
from aiogram.exceptions import TelegramBadRequest

from config import settings, format_uz_time, logger, get_recent_logs
from core.storage import storage
from core.deduplicator import deduplicator
from core.ai_analyzer import ai_analyzer
from core.filter import (
    is_metro_related,
    explain_filter,
    add_custom_keyword,
    remove_custom_keyword,
    get_custom_keywords
)
from parsers.base import NewsItem
from parsers.manager import source_manager
from bot.middlewares import is_admin_user
from bot.notifier import send_metro_alert
from bot.states import AdminStates, SearchStates
from core.formatter import safe_truncate_words, clean_raw_news_text, _strip_duplicate_title_prefix
from bot.keyboards import (
    get_main_keyboard,
    get_collapsed_keyboard,
    get_settings_reply_keyboard,
    get_sources_reply_keyboard,
    get_logs_reply_keyboard,
    get_cache_reply_keyboard,
    get_keywords_reply_keyboard,
    get_cancel_keyboard,
    get_cancel_search_keyboard,
    get_metro_map_inline_keyboard,
    get_metro_info_inline_keyboard,
    post_source_url_kb
)

router = Router()


def _user_is_admin(message: Message) -> bool:
    return is_admin_user(message.from_user.id if message.from_user else None)


def _main_kb(message: Message):
    return get_main_keyboard(is_admin=_user_is_admin(message))


async def _require_admin(message: Message, state: Optional[FSMContext] = None) -> bool:
    if _user_is_admin(message):
        return True
    if state is not None:
        await state.clear()
    await message.answer(
        "⛔ <b>Ushbu bo'lim faqat tizim administratorlari uchun!</b>\n\n"
        "Yo'lovchilar uchun «Bugungi xabarlar», «So'nggi xabarlar», «Qidirish», "
        "«Metro xaritasi» va «Ish vaqti va tariflar» bo'limlari ochiq.",
        parse_mode="HTML",
        reply_markup=_main_kb(message),
    )
    return False


# =========================================================================
# MATN VA XABAR GENERATORLARI (SEPARATOR CHIZIQLARSIZ, TOZA INTERFEYS)
# =========================================================================

def build_dashboard_text() -> str:
    """Asosiy ekran uchun ixcham va to'liq ma'lumot."""
    status_icon = "⏸️ To'xtatilgan" if source_manager.is_paused else "🟢 24/7 Faol"
    last_time = "Hali yo'q"
    if source_manager.last_check_time > 0:
        last_time = format_uz_time(source_manager.last_check_time, "%H:%M:%S")

    tg_count = len(source_manager.telegram_channels)
    web_count = len(source_manager.web_sources)
    total_sources = tg_count + web_count
    ai_info = ai_analyzer.get_status_info()
    engine_label = (
        f"🤖 AI Faol ({html.escape(ai_info['engine'], quote=False)})"
        if ai_info["ai_enabled"]
        else "⚡ Mahalliy Tezyurar Filtr (API kalitsiz)"
    )

    return (
        "🚇 <b>TOSHKENT METROPOLITENI MONITORING BOTI</b>\n\n"
        f"• <b>Monitoring holati:</b> {status_icon}\n"
        f"• <b>Tahlil dvigateli:</b> {engine_label}\n"
        f"• <b>Kuzatilayotgan manbalar:</b> <b>{total_sources} ta</b> (📱 {tg_count} kanal, 💻 {web_count} sayt)\n"
        f"• <b>Avtomatik tekshiruv:</b> har {settings.CHECK_INTERVAL_SECONDS} soniyada\n"
        f"• <b>Oxirgi skaner:</b> {last_time} ({source_manager.last_check_duration:.1f}s)\n"
        f"• <b>Keshdagi postlar:</b> {storage.count} ta | <b>Dublikat xotirasi:</b> {len(deduplicator._history)} ta\n\n"
        "<i>Pastdagi menyudan kerakli bo'limni tanlang:</i>"
    )


def build_status_text() -> str:
    """Tizim holati va to'liq statistika."""
    last_time = "Hali tekshirilmadi"
    if source_manager.last_check_time > 0:
        last_time = format_uz_time(source_manager.last_check_time, "%H:%M:%S | %d.%m.%Y")

    tg_count = len(source_manager.telegram_channels)
    web_count = len(source_manager.web_sources)
    total_sources = tg_count + web_count
    
    group_count = len(settings.group_id_list)
    group_info = f"\n📢 <b>Ulangan guruhlar:</b> {group_count} ta" if group_count > 0 else "\n📢 <b>Ulangan guruh:</b> Hali ulanmagan"
    state_str = "⏸️ Vaqtincha to'xtatilgan" if source_manager.is_paused else "🟢 24/7 Faol"

    return (
        "📊 <b>TIZIMNING TO'LIQ STATISTIKASI:</b>\n\n"
        f"<b>Holat:</b> {state_str}\n"
        f"🌐 <b>Kuzatilayotgan manbalar:</b> {total_sources} ta\n"
        f"  ├ 📱 Telegram kanallar: {tg_count} ta\n"
        f"  └ 💻 Yangilik saytlari va RSS: {web_count} ta\n\n"
        f"⏱️ <b>Avtomatik tekshirish oralig'i:</b> har {settings.CHECK_INTERVAL_SECONDS} soniyada\n"
        f"⚡ <b>Oxirgi tekshiruv vaqti:</b> {last_time}\n"
        f"⏳ <b>Oxirgi skaner davomiyligi:</b> {source_manager.last_check_duration:.2f} soniya\n"
        f"🧠 <b>Antidublikat chegarasi:</b> {settings.SIMILARITY_THRESHOLD * 100:.0f}%\n"
        f"🗂️ <b>Keshdagi ko'rilgan postlar:</b> {storage.count} ta\n"
        f"🧠 <b>Antidublikat xotirasi (oxirgi 24 soat):</b> {len(deduplicator._history)} ta voqea\n"
        f"👥 <b>Ogohlantirish oluvchilar:</b> {len(settings.admin_id_list)} ta"
        f"{group_info}\n\n"
        f"<i>Tizim barcha {total_sources} ta nufuzli manbani parallel ravishda barqaror kuzatib bormoqda.</i>"
    )


def build_recent_news_text() -> str:
    """Tizim tomonidan topilgan eng so'nggi metro xabarlari ro'yxati."""
    events = deduplicator.get_recent_events(limit=8)
    if not events:
        return (
            "📰 <b>SO'NGGI METRO XABARLARI</b>\n\n"
            "<i>Hozircha tizim xotirasida topilgan yangi metro voqealari yo'q.\n"
            "Manbalardan yangilik chiqqan zahoti bu yerda avtomatik aks etadi.</i>"
        )

    lines = ["📰 <b>SO'NGGI ANIQLANGAN METRO XABARLARI:</b>\n"]
    for i, ev in enumerate(events, 1):
        t_str = format_uz_time(ev.get("timestamp", 0), "%H:%M | %d.%m")
        title = html.escape(ev.get("ai_title") or ev.get("title", "Sarlavhasiz"), quote=False)
        source = html.escape(ev.get("source", "Noma'lum"), quote=False)
        line = ev.get("line") or ""
        station = ev.get("station") or ""
        badge = html.escape(ev.get("ai_badge") or line or "🚇 METRO", quote=False)
        st_info = f" | {html.escape(station, quote=False)}" if station else ""
        url = ev.get("url", "")
        url_link = f' <a href="{html.escape(url, quote=True)}">[Asl manba]</a>' if url else ""
        lines.append(f"<b>{i}. {badge}{st_info}</b> [{t_str}] <b>{source}</b>:\n{title}{url_link}\n")

    return "\n".join(lines)


def build_engine_status_text() -> str:
    """Monitoring tahlil tizimi va AI holati haqida ma'lumot."""
    total_sources = len(source_manager.telegram_channels) + len(source_manager.web_sources)
    ai_info = ai_analyzer.get_status_info()
    ai_state = "🟢 Yoqilgan" if ai_info["ai_enabled"] else "🟡 Kutish rejimida (API kalit kiritilmagan)"
    gemini_state = f"✅ Sozlangan ({html.escape(ai_info['gemini_model'], quote=False)})" if ai_info["gemini_configured"] else "❌ Yo'q"
    openrouter_state = f"✅ Sozlangan ({html.escape(ai_info['openrouter_model'], quote=False)})" if ai_info["openrouter_configured"] else "❌ Yo'q"
    return (
        "🤖 <b>TOSHKENT METROSI AI VA TAHLIL DVIGATELI:</b>\n\n"
        f"• <b>AI Verifikator va Tahrirchi:</b> {ai_state}\n"
        f"• <b>Faol dvigatel:</b> <code>{html.escape(ai_info['engine'], quote=False)}</code>\n"
        f"• <b>Google Gemini:</b> {gemini_state}\n"
        f"• <b>OpenRouter Fallback:</b> {openrouter_state}\n"
        f"• <b>Kuzatilayotgan manbalar:</b> {total_sources} ta\n"
        "• <b>Liniyalar qamrovi:</b> 🔴 Chilonzor, 🔵 O'zbekiston, 🟢 Yunusobod, 🟣 Yerusti halqa\n"
        "• <b>Antidublikat:</b> Kross-manbali semantik tekshiruv (24 soatlik xotira)\n\n"
        "💡 <i>AI yoqilganda soxta postlarni rad etadi va xabarlarni toza O'zbek lotin tilida tahrirlab beradi.\n"
        "Sinash uchun: <code>/ai Matn...</code></i>"
    )


def build_settings_text() -> str:
    """Sozlamalar matni."""
    status_str = "⏸️ Vaqtincha to'xtatilgan" if source_manager.is_paused else "🟢 Faol"
    interval_sec = settings.CHECK_INTERVAL_SECONDS
    if interval_sec >= 60 and interval_sec % 60 == 0:
        interval_human = f"{interval_sec} soniyada ({interval_sec // 60} daqiqa)"
    else:
        interval_human = f"{interval_sec} soniyada"

    return (
        "⚙️ <b>TIZIM VA MONITORING SOZLAMALARI:</b>\n\n"
        f"• <b>Monitoring holati:</b> {status_str}\n"
        f"• <b>Tekshirish intervali:</b> har <b>{interval_human}</b>\n"
        f"• <b>Antidublikat chegarasi:</b> <b>{settings.SIMILARITY_THRESHOLD * 100:.0f}%</b>\n"
        f"• <b>Parallel so'rovlar limiti:</b> <b>{settings.MAX_CONCURRENT_REQUESTS} ta</b>\n\n"
        "<i>Kerakli sozlamani quyidagi tugmalar orqali boshqaring:</i>"
    )


def build_keywords_text() -> str:
    """Filtr kalit so'zlari matni."""
    custom_kws = get_custom_keywords()
    custom_str = html.escape(", ".join(custom_kws[:40]), quote=False) if custom_kws else "Hozircha qo'shilmagan"
    extra_note = f" ... (+{len(custom_kws) - 40} ta)" if len(custom_kws) > 40 else ""
    return (
        "🏷️ <b>METRO FILTR KALIT SO'ZLARI:</b>\n\n"
        "🚇 <b>Asosiy o'zaklar:</b> metro, metrosi, metropoliten, toshmetro, tashmetro, yerosti, yerusti metrosi\n\n"
        "🚉 <b>Metro liniyalari va bekatlar:</b> Chilonzor, O'zbekiston, Yunusobod, Sergeli, Halqa yo'li va barcha 50 ta bekat nomlari (ham lotin, ham kirill, ham yangi alifbo variantlari bilan).\n\n"
        "⚠️ <b>Hodisa belgilari:</b> to'xtab qoldi, nosozlik, kechikish, vagon, poyezd, rels, mashinist, tutun, tirbandlik, interval, chipta, turniket, tarif.\n\n"
        f"✨ <b>Qo'shimcha maxsus so'zlar ({len(custom_kws)} ta):</b>\n"
        f"<code>{custom_str}{extra_note}</code>"
    )


def build_cache_text() -> str:
    """Kesh holati matni."""
    return (
        "🧹 <b>KESH VA XOTIRANI BOSHQARISH:</b>\n\n"
        f"• <b>Keshdagi xabarlar (seen_posts):</b> <b>{storage.count} ta</b>\n"
        f"• <b>Antidublikat izlari (seen_fingerprints):</b> <b>{len(deduplicator._history)} ta</b> voqea\n\n"
        "💡 <i>Keshni tozalash avval ko'rilgan xabarlarning qayta tekshirilishiga imkon yaratadi.</i>"
    )


# =========================================================================
# ASOSIY MENU HANDLERLARI (REPLY KEYBOARD)
# =========================================================================

@router.message(StateFilter("*"), Command("close", "hide"))
@router.message(StateFilter("*"), F.text.in_(["❌ Panelni yig'ish", "Panelni yig'ish", "❌ Panelni yopish", "Panelni yopish", "❌ Yopish", "Yopish", "❌ Panelni yigish", "Panelni yigish"]))
async def cmd_close_panel(message: Message, state: FSMContext) -> None:
    """Boshqaruv panelini yig'ish (bitta ixcham tugma holatiga keltirish)."""
    await state.clear()
    await message.answer(
        "<i>Boshqaruv paneli yig'ildi. Qayta ochish uchun pastdagi tugmani bosing:</i>",
        parse_mode="HTML",
        reply_markup=get_collapsed_keyboard()
    )


@router.message(StateFilter("*"), Command("start", "menu", "panel", "dashboard", "cancel"))
@router.message(StateFilter("*"), F.text.in_(["◀️ Asosiy menyu", "❌ Bekor qilish", "Bekor qilish", "Asosiy menyu"]))
@router.message(StateFilter("*"), F.text.in_(["🎛 Panel", "🎛 Boshqaruv paneli", "Panel", "Boshqaruv", "🎛 Panelni ochish", "Panelni ochish"]))
async def cmd_main_menu(message: Message, state: FSMContext) -> None:
    """Asosiy menyuga qaytish va FSM holatini bekor qilish."""
    await state.clear()
    await message.answer(
        build_dashboard_text(),
        reply_markup=_main_kb(message),
        parse_mode="HTML"
    )


@router.message(StateFilter("*"), Command("check"))
@router.message(StateFilter("*"), F.text.in_(["🔍 Tekshirish", "🔍 Hozir tekshirish"]))
async def cmd_check_now(message: Message, state: FSMContext) -> None:
    """Barcha kuzatilayotgan manbalarni parallel tekshirish va yangi xabarlarni jo'natish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    if getattr(source_manager, "is_scanning", False):
        await message.answer(
            "⏳ <b>Hozirda manbalar tekshirilmoqda...</b>\n"
            "Monitoring jarayoni orqa fonda ketmoqda, iltimos natija tayyor bo'lishini kuting.",
            parse_mode="HTML"
        )
        return

    status_msg = await message.answer(
        "⏳ <b>Barcha manbalar parallel tekshirilmoqda...</b>\n"
        "Iltimos, kuting (bu bir necha soniya vaqt oladi)...",
        parse_mode="HTML"
    )
    try:
        new_alerts, stats = await source_manager.scan_all_sources()
        for idx, item in enumerate(new_alerts, 1):
            await send_metro_alert(message.bot, item)
            if idx < len(new_alerts):
                await asyncio.sleep(0.5)

        result_text = (
            "✅ <b>Tekshiruv muvaffaqiyatli yakunlandi!</b>\n\n"
            f"⏱️ <b>Sarflangan vaqt:</b> {stats['elapsed_seconds']} soniya\n"
            f"🌐 <b>Tekshirilgan manbalar:</b> {stats['total_sources']} ta ({stats['channels_count']} kanal, {stats['web_count']} sayt)\n"
            f"📥 <b>Yig'ilgan so'nggi postlar:</b> {stats['raw_posts_fetched']} ta\n"
            f"🚨 <b>Topilgan yangi metro xabarlari:</b> {stats['metro_alerts_found']} ta"
        )
        await status_msg.edit_text(result_text, parse_mode="HTML")
    except Exception as e:
        logger.error(f"Hozir tekshirishda xatolik: {e}")
        await status_msg.edit_text(f"❌ Tekshirishda xatolik yuz berdi: {e}", parse_mode="HTML")


@router.message(StateFilter("*"), Command("today"))
@router.message(StateFilter("*"), F.text.in_(["📅 Bugungi xabarlar", "📅 Bugungi yangiliklar"]))
async def cmd_today_news(message: Message, state: FSMContext) -> None:
    """Bugungi kun bo'yicha metro yangiliklarini AI tahlillari va rasmlari bilan ketma-ket chiqarish."""
    await state.clear()
    events = deduplicator.get_today_events()
    now_str = format_uz_time(fmt="%d.%m.%Y")

    if not events:
        total_src = len(source_manager.telegram_channels) + len(source_manager.web_sources)
        await message.answer(
            f"📅 <b>BUGUNGI METRO YANGILIKLARI ({now_str})</b>\n\n"
            "<i>Bugun hozircha monitoring orqali yangi metro yangiligi aniqlanmadi.\n"
            f"Tizim {total_src} ta rasmiy va ommabop manbani 24/7 rejimida uzluksiz kuzatmoqda.</i>",
            parse_mode="HTML",
            reply_markup=_main_kb(message)
        )
        return

    await message.answer(
        f"📅 <b>BUGUNGI METRO YANGILIKLARI ({now_str})</b>\n\n"
        f"Bugun jami <b>{len(events)} ta</b> metro yangiligi aniqlangan.\n"
        "Tozalangan matnlar va fotosuratlari bilan taqdim etilmoqda:",
        parse_mode="HTML",
        reply_markup=_main_kb(message)
    )

    for idx, ev in enumerate(events, 1):
        raw_title = (ev.get("ai_title") or ev.get("title") or "Sarlavhasiz").strip()
        raw_body = (ev.get("ai_summary") or ev.get("content") or "").strip()
        cleaned_body = _strip_duplicate_title_prefix(raw_title, clean_raw_news_text(raw_body))

        title = html.escape(safe_truncate_words(raw_title, 140), quote=False)
        content_safe = html.escape(safe_truncate_words(cleaned_body, 600), quote=False) if cleaned_body else ""
        source = html.escape(ev.get("source", "Noma'lum manba"), quote=False)
        t_str = format_uz_time(ev.get("timestamp", 0), "%H:%M | %d.%m.%Y")
        url = ev.get("url", "")

        lines = [
            "🚇 <b>METRO YANGILIK / MONITORING XABARI</b>\n",
            f"📌 <b>Manba:</b> {source}",
            f"🕒 <b>Vaqt:</b> {t_str}\n",
            f"📰 <b>Sarlavha:</b>\n<b>{title}</b>\n",
        ]
        if content_safe and content_safe.lower() != title.lower():
            lines.append(f"📝 <b>Tafsilot:</b>\n{content_safe}\n")

        lines.append("────────────────────────\n<i>⚡ Bugungi metro yangiligi.</i>")
        card_text = "\n".join(lines)

        item_kb = post_source_url_kb(url) if url else None
        await message.answer(
            text=card_text,
            parse_mode="HTML",
            reply_markup=item_kb,
            disable_web_page_preview=True
        )

        if idx < len(events):
            await asyncio.sleep(0.3)


@router.message(StateFilter("*"), Command("engine", "ai", "ai_test"))
async def cmd_engine_info(message: Message, state: FSMContext) -> None:
    """Tahlil dvigateli holati yoki /ai <matn> orqali AI tahlilini sinash."""
    if not await _require_admin(message, state):
        return
    await state.clear()

    test_text = ""
    if message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1:
            test_text = parts[1].strip()

    if not test_text:
        await message.answer(
            build_engine_status_text(),
            parse_mode="HTML",
            reply_markup=_main_kb(message)
        )
        return

    wait_msg = await message.answer("🤖 <b>Matn AI va filtr orqali tahlil qilinmoqda...</b>", parse_mode="HTML")
    filter_res = explain_filter(test_text, test_text)
    sample_item = NewsItem(
        title=safe_truncate_words(test_text, 120),
        content=test_text,
        url="https://tashmetro.uz",
        source_name="Manual /ai Test",
        tags=filter_res.get("tags") or ["#metro"],
    )
    ai_res = await ai_analyzer.analyze_news(sample_item)
    verdict = "✅ METROGA OID" if (filter_res["is_metro"] and ai_res.is_metro) else "❌ RAD ETILDI"
    reply_txt = (
        f"🤖 <b>AI VA FILTR TEST NATIJASI</b>\n\n"
        f"• <b>Yakuniy qaror:</b> {verdict}\n"
        f"• <b>Mahalliy filtr:</b> {'✅' if filter_res['is_metro'] else '❌'} ({html.escape(filter_res['reason'], quote=False)})\n"
        f"• <b>AI ({html.escape(ai_res.provider_used, quote=False)}):</b> {'✅' if ai_res.is_metro else '❌'} "
        f"(ishonch: {ai_res.confidence:.2f})\n"
        f"• <b>AI sababi:</b> {html.escape(ai_res.reason, quote=False)}\n\n"
        f"📌 <b>Tozalangan sarlavha:</b>\n{html.escape(ai_res.title, quote=False)}\n\n"
        f"📝 <b>Tozalangan matn:</b>\n{html.escape(ai_res.summary, quote=False)}"
    )
    await wait_msg.edit_text(reply_txt, parse_mode="HTML")


@router.message(StateFilter("*"), Command("history", "news"))
@router.message(StateFilter("*"), F.text == "📰 So'nggi xabarlar")
async def cmd_recent_news(message: Message, state: FSMContext) -> None:
    """Oxirgi aniqlangan metro xabarlarini ko'rsatish."""
    await state.clear()
    await message.answer(
        build_recent_news_text(),
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=_main_kb(message)
    )


def format_search_results_text(query: str, events: List[Dict]) -> str:
    """Qidiruv natijalarini chiroyli matn shaklida formatlash."""
    q_safe = html.escape(query, quote=False)
    if not events:
        return (
            f"🔎 <b>QIDIRUV NATIJALARI:</b> <i>«{q_safe}»</i>\n\n"
            "❌ <i>Afsuski, ushbu so'rov bo'yicha so'nggi 24 soat ichida metro xabarlari topilmadi.\n\n"
            "Boshqa bekat nomi yoki kalit so'z (masalan: Chilonzor, Novza, tarif, 5 vagon) bilan qayta qidirib ko'ring.</i>"
        )

    lines = [f"🔎 <b>QIDIRUV NATIJALARI:</b> <i>«{q_safe}»</i> (Topildi: {len(events)} ta)\n"]
    for i, ev in enumerate(events, 1):
        t_str = format_uz_time(ev.get("timestamp", 0), "%H:%M | %d.%m")
        title = html.escape(ev.get("ai_title") or ev.get("title", "Sarlavhasiz"), quote=False)
        source = html.escape(ev.get("source", "Manba"), quote=False)
        line = ev.get("line") or ""
        station = ev.get("station") or ""
        badge = html.escape(ev.get("ai_badge") or line or "🚇 METRO", quote=False)
        st_info = f" | {html.escape(station, quote=False)}" if station else ""
        url = ev.get("url", "")
        url_link = f' <a href="{html.escape(url, quote=True)}">[Asl manba]</a>' if url else ""
        lines.append(f"<b>{i}. {badge}{st_info}</b> [{t_str}] <b>{source}</b>:\n{title}{url_link}\n")

    return "\n".join(lines)


@router.message(StateFilter("*"), Command("search", "find"))
@router.message(StateFilter("*"), F.text.in_(["🔎 Qidirish", "Qidirish"]))
async def cmd_search_news(message: Message, state: FSMContext) -> None:
    """Yangiliklar ichidan bekat yoki kalit so'z bo'yicha qidirish."""
    cmd_args = ""
    if message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1 and parts[0].startswith("/"):
            cmd_args = parts[1].strip()

    if cmd_args:
        await state.clear()
        results = deduplicator.search_events(cmd_args, limit=10)
        await message.answer(
            format_search_results_text(cmd_args, results),
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=_main_kb(message)
        )
        return

    await state.set_state(SearchStates.waiting_for_query)
    await message.answer(
        "🔎 <b>METRO XABARLARINI QIDIRISH</b>\n\n"
        "Qidirmoqchi bo'lgan bekat nomi, yo'nalish yoki kalit so'zni kiriting:\n"
        "<i>(Masalan: Novza, Chilonzor, Beruniy, tarif, 5 vagon, nosozlik)</i>",
        parse_mode="HTML",
        reply_markup=get_cancel_search_keyboard()
    )


@router.message(SearchStates.waiting_for_query)
async def process_search_query(message: Message, state: FSMContext) -> None:
    """Foydalanuvchi kiritgan qidiruv so'rovini qayta ishlash."""
    query = (message.text or "").strip()
    if not query or query.startswith("/") or query in ["◀️ Asosiy menyu", "❌ Bekor qilish", "Bekor qilish"]:
        await state.clear()
        await cmd_main_menu(message, state)
        return

    results = deduplicator.search_events(query, limit=10)
    await state.clear()
    await message.answer(
        format_search_results_text(query, results),
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=_main_kb(message)
    )


METRO_MAP_TEXT = (
    "🗺️ <b>TOSHKENT METROPOLITENI YO'NALISHLARI VA SXEMASI</b>\n\n"
    "🔴 <b>Chilonzor yo'li (Qizil liniya - 17 ta bekat):</b>\n"
    "Buyuk Ipak Yo'li — Pushkin — Hamid Olimjon — Amir Temur xiyoboni — Mustaqillik maydoni — Paxtakor — Xalqlar do'stligi — Milliy bog' — Novza — Mirzo Ulug'bek — Chilonzor — Olmazor — Choshtepa — O'zgarish — Sirg'ali — Yangihayot — Chinor\n\n"
    "🔵 <b>O'zbekiston yo'li (Ko'k liniya - 11 ta bekat):</b>\n"
    "Beruniy — Tinchlik — Chorsu — G'afur G'ulom — Alisher Navoiy — O'zbekiston — Kosmonavtlar — Oybek — Toshkent (Vokzal) — Mashinasozlar — Do'stlik\n\n"
    "🟢 <b>Yunusobod yo'li (Yashil liniya - 7 ta bekat):</b>\n"
    "Turkiston — Shahriston — Bodomzor — Minor — Abdulla Qodiriy — Yunus Rajabiy — Ming O'rik\n\n"
    "🟣 <b>Yerusti halqa yo'li (30 yillik yo'li - 14 ta bekat):</b>\n"
    "Texnopark (1) — Yashnobod (2) — Tuzel (3) — Olmos (4) — Rohat (5) — Yangiobod (6) — Qo'yliq (7) — Matonat (8) — Qiyot (9) — Tolariq (10) — Xonobod (11) — Quruvchilar (12) — Turon (13) — Qipchoq (14)\n\n"
    "🔄 <b>O'tish (Peresadka) bekatlari:</b>\n"
    "• Paxtakor 🔁 Alisher Navoiy\n"
    "• Amir Temur xiyoboni 🔁 Yunus Rajabiy\n"
    "• Oybek 🔁 Ming O'rik\n"
    "• Do'stlik 🔁 Texnopark (1-bekat)\n"
    "• Chinor 🔁 Qipchoq (14-bekat)\n\n"
    "<i>Interaktiv xaritadan marshrut tanlash uchun quyidagi tugmani bosing:</i>"
)


@router.message(StateFilter("*"), Command("map", "sxema", "xarita"))
@router.message(StateFilter("*"), F.text.in_(["🗺️ Metro xaritasi", "Metro xaritasi", "Sxema", "Xarita"]))
async def cmd_metro_map(message: Message, state: FSMContext) -> None:
    """Toshkent Metropoliteni rasmiy sxemasi va marshrut ma'lumotlari."""
    await state.clear()
    await message.answer(
        METRO_MAP_TEXT,
        parse_mode="HTML",
        reply_markup=get_metro_map_inline_keyboard()
    )


METRO_INFO_TEXT = (
    "⏰ <b>TOSHKENT METROSI ISH VAQTI VA TARIFLAR</b>\n\n"
    "🕒 <b>Harakatlanish vaqtlari:</b>\n"
    "• <b>Metro har kuni:</b> <code>05:00 dan 00:00 gacha</code> uzluksiz ishlaydi.\n"
    "• <b>Yerusti halqa yo'li:</b> <code>05:00 dan 23:00 gacha</code> xizmat ko'rsatadi.\n\n"
    "⏱️ <b>Tig'iz vaqtlardagi oraliq intervallar (07:30-09:30 | 17:00-19:30):</b>\n"
    "🔴 Chilonzor yo'li: 1.5 - 2.5 daqiqa\n"
    "🔵 O'zbekiston yo'li: 3 - 4 daqiqa\n"
    "🟢 Yunusobod yo'li: 4 - 5 daqiqa\n"
    "🟣 Yerusti halqa yo'li: 7 - 9 daqiqa\n\n"
    "💳 <b>Yo'l haqi to'lov tariflari:</b>\n"
    "• <b>ATTO transport kartasi:</b> <code>1 700 so'm</code>\n"
    "• <b>Bank kartalari (Humo, Uzcard, Visa, Mastercard):</b> <code>1 700 so'm</code>\n"
    "• <b>Bir martalik QR-kodli qog'oz chipta:</b> <code>2 000 so'm</code>\n\n"
    "🔄 <b>1 soat ichida qayta minish (ATTO tariflari):</b>\n"
    "• 1-avtobusdan metroga o'tish: <code>1 000 so'm</code>\n"
    "• 2-marta va undan keyingi o'tishlar: <code>0 so'm (Mutlaqo bepul)</code>\n\n"
    "👶 <i>7 yoshgacha bo'lgan bolalar uchun metroda yurish bepul.</i>"
)


@router.message(StateFilter("*"), Command("info", "hours", "tarif", "ishvaqti"))
@router.message(StateFilter("*"), F.text.in_(["⏰ Ish vaqti va tariflar", "Ish vaqti va tariflar", "Tariflar", "Ish vaqti"]))
async def cmd_metro_info(message: Message, state: FSMContext) -> None:
    """Ish vaqti va to'lov tariflari haqida to'liq ma'lumot."""
    await state.clear()
    await message.answer(
        METRO_INFO_TEXT,
        parse_mode="HTML",
        reply_markup=get_metro_info_inline_keyboard()
    )


@router.message(StateFilter("*"), Command("status"))
@router.message(StateFilter("*"), F.text == "📊 Tizim holati")
async def cmd_status(message: Message, state: FSMContext) -> None:
    """Tizim holatini ko'rsatish."""
    await state.clear()
    await message.answer(
        build_status_text(),
        parse_mode="HTML",
        reply_markup=_main_kb(message)
    )


@router.message(StateFilter("*"), Command("sources"))
@router.message(StateFilter("*"), F.text == "🌐 Manbalar")
async def cmd_sources_menu(message: Message, state: FSMContext) -> None:
    """Manbalar bo'limi Reply klaviaturasini ochish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    tg_count = len(source_manager.telegram_channels)
    web_count = len(source_manager.web_sources)
    total_count = tg_count + web_count
    await message.answer(
        "🌐 <b>KUZATILAYOTGAN MANBALAR BOSHQARUVI:</b>\n\n"
        f"• 📱 Telegram kanallar: <b>{tg_count} ta</b>\n"
        f"• 💻 Veb-saytlar va OAV: <b>{web_count} ta</b>\n"
        f"• Jami manbalar: <b>{total_count} ta</b>\n\n"
        "<i>Kerakli ro'yxatni ko'rish yoki yangi manba kiritish uchun quyidagi tugmalardan foydalaning:</i>",
        reply_markup=get_sources_reply_keyboard(tg_count, web_count),
        parse_mode="HTML"
    )


@router.message(StateFilter("*"), F.text.startswith("📱 Telegram"))
async def cmd_list_tg_channels(message: Message, state: FSMContext) -> None:
    """Barcha kuzatilayotgan Telegram kanallari ro'yxatini matn ko'rinishida chiqarish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    channels = source_manager.telegram_channels
    tg_count = len(channels)
    web_count = len(source_manager.web_sources)

    chunk_size = 40
    chunks = [channels[i:i + chunk_size] for i in range(0, len(channels), chunk_size)]

    for idx, chunk in enumerate(chunks, 1):
        lines = [f"📱 <b>TELEGRAM KANALLAR RO'YXATI ({idx}/{len(chunks)}):</b>\n"]
        for c_idx, ch in enumerate(chunk, (idx - 1) * chunk_size + 1):
            name = html.escape(ch.get("name", "Kanal"), quote=False)
            user = html.escape(ch.get("username", ""), quote=True)
            lines.append(f"<b>{c_idx}.</b> {name} — <a href=\"https://t.me/{user}\">@{html.escape(ch.get('username', ''), quote=False)}</a>")
        await message.answer(
            "\n".join(lines),
            parse_mode="HTML",
            disable_web_page_preview=True,
            reply_markup=get_sources_reply_keyboard(tg_count, web_count)
        )


@router.message(StateFilter("*"), F.text.startswith("💻 Saytlar") | F.text.startswith("💻 Veb-saytlar"))
async def cmd_list_web_sources(message: Message, state: FSMContext) -> None:
    """Barcha kuzatilayotgan Veb-saytlar ro'yxatini matn ko'rinishida chiqarish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    websites = source_manager.web_sources
    tg_count = len(source_manager.telegram_channels)
    web_count = len(websites)

    lines = [f"💻 <b>VEB-SAYTLAR VA RSS RO'YXATI ({web_count} ta):</b>\n"]
    for idx, site in enumerate(websites, 1):
        name = html.escape(site.get("name", "Sayt"), quote=False)
        url = site.get("url", "")
        src_type = html.escape(site.get("type", "rss").upper(), quote=False)
        lines.append(f"<b>{idx}.</b> <b>{name}</b> ({src_type}) — <a href=\"{html.escape(url, quote=True)}\">{html.escape(url, quote=False)}</a>")

    lines.append(
        "\n⚡ <i>Veb-saytlardan chiqqan barcha maqolalarning asosiy rasmlari Open Graph (og:image) orqali avtomatik yuklab olinadi.</i>"
    )

    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        disable_web_page_preview=True,
        reply_markup=get_sources_reply_keyboard(tg_count, web_count)
    )


@router.message(StateFilter("*"), F.text.in_(["➕ Kanal", "➕ Kanal qo'shish"]))
async def cmd_add_tg_start(message: Message, state: FSMContext) -> None:
    """Telegram kanal qo'shish so'rovini boshlash."""
    if not await _require_admin(message, state):
        return
    await state.set_state(AdminStates.waiting_for_tg_username)
    await message.answer(
        "➕ <b>YANGI TELEGRAM KANAL QO'SHISH:</b>\n\n"
        "Kanalning <b>@username</b>ini yoki havolasini yuboring (masalan: <code>@tashkent_news</code>):\n\n"
        "<i>Bekor qilish uchun '❌ Bekor qilish' tugmasini bosing.</i>",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_tg_username))
async def process_add_tg_username(message: Message, state: FSMContext) -> None:
    """Telegram kanal username kiritilganda tekshirish va saqlash."""
    if not await _require_admin(message, state):
        return
    username = (message.text or "").strip().replace("https://t.me/", "").replace("t.me/", "")
    status_msg = await message.answer(f"⏳ <b>@{html.escape(username, quote=False)} tekshirilmoqda...</b>", parse_mode="HTML")
    
    test_res = await source_manager.test_single_source(username)
    if not test_res.get("success"):
        await status_msg.edit_text(
            f"❌ <b>Kanalni qo'shib bo'lmadi!</b>\n"
            f"Sabab: Kanal ochiq (public) emas yoki xatolik: {html.escape(str(test_res.get('error', '')), quote=False)}",
            parse_mode="HTML"
        )
        return

    success, msg = source_manager.add_telegram_channel(
        username=username,
        name=test_res.get("source_name", username)
    )
    await state.clear()
    tg_count = len(source_manager.telegram_channels)
    web_count = len(source_manager.web_sources)

    if success:
        await status_msg.edit_text(
            f"✅ <b>Muvaffaqiyatli!</b>\n\n"
            f"{html.escape(msg, quote=False)}\n"
            f"Oxirgi olingan postlar soni: <b>{test_res.get('total_fetched')} ta</b>\n"
            f"Endi ushbu kanal 24/7 monitoring ro'yxatiga kiritildi.",
            parse_mode="HTML"
        )
    else:
        await status_msg.edit_text(f"⚠️ {html.escape(msg, quote=False)}", parse_mode="HTML")
    await message.answer("Boshqaruv menyusi:", reply_markup=get_sources_reply_keyboard(tg_count, web_count))


@router.message(StateFilter("*"), F.text.in_(["➕ Sayt", "➕ Sayt qo'shish"]))
async def cmd_add_web_start(message: Message, state: FSMContext) -> None:
    """Veb-sayt qo'shish so'rovini boshlash."""
    if not await _require_admin(message, state):
        return
    await state.set_state(AdminStates.waiting_for_web_name)
    await message.answer(
        "➕ <b>YANGI VEB-SAYT QO'SHISH (1/3 QADAM):</b>\n\n"
        "Sayt nomini kiriting (masalan: <code>Gazeta.uz Maxsus</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_web_name))
async def process_add_web_name(message: Message, state: FSMContext) -> None:
    """Sayt nomi qabul qilinganda."""
    if not await _require_admin(message, state):
        return
    await state.update_data(web_name=(message.text or "").strip())
    await state.set_state(AdminStates.waiting_for_web_url)
    await message.answer(
        "🌐 <b>2/3 QADAM:</b>\n\n"
        "Saytning bosh sahifa URL manzilini kiriting (masalan: <code>https://gazeta.uz</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_web_url))
async def process_add_web_url(message: Message, state: FSMContext) -> None:
    """Sayt URL manzili qabul qilinganda."""
    if not await _require_admin(message, state):
        return
    await state.update_data(web_url=(message.text or "").strip())
    await state.set_state(AdminStates.waiting_for_web_feed)
    await message.answer(
        "📡 <b>3/3 QADAM:</b>\n\n"
        "Saytning RSS / Atom Feed manzilini kiriting (masalan: <code>https://gazeta.uz/uz/rss/</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_web_feed))
async def process_add_web_feed(message: Message, state: FSMContext) -> None:
    """Sayt Feed manzili qabul qilinganda saqlash."""
    if not await _require_admin(message, state):
        return
    data = await state.get_data()
    feed_url = (message.text or "").strip()
    name = data.get("web_name", "Yangi Sayt")
    url = data.get("web_url", "")
    await state.clear()

    status_msg = await message.answer("⏳ RSS manba tekshirilmoqda...", parse_mode="HTML")
    success, msg = source_manager.add_web_source(name=name, url=url, feed_url=feed_url)
    tg_count = len(source_manager.telegram_channels)
    web_count = len(source_manager.web_sources)

    if success:
        await status_msg.edit_text(
            f"✅ <b>Muvaffaqiyatli qo'shildi!</b>\n\n"
            f"Sayt: <b>{html.escape(name, quote=False)}</b>\n"
            f"URL: {html.escape(url, quote=False)}\n"
            f"RSS: {html.escape(feed_url, quote=False)}",
            parse_mode="HTML"
        )
    else:
        await status_msg.edit_text(f"⚠️ {html.escape(msg, quote=False)}", parse_mode="HTML")
    await message.answer("Boshqaruv menyusi:", reply_markup=get_sources_reply_keyboard(tg_count, web_count))


@router.message(StateFilter("*"), F.text.in_(["🔍 Manbani tekshirish", "🔍 Manba tekshirish"]))
async def cmd_test_source_prompt(message: Message, state: FSMContext) -> None:
    """Manbani testlash uchun nom so'rash."""
    if not await _require_admin(message, state):
        return
    await state.set_state(AdminStates.waiting_for_test_source)
    await message.answer(
        "🔍 <b>MANBANI TEKSHIRIB KO'RISH:</b>\n\n"
        "Tekshirmoqchi bo'lgan Telegram kanal @username yoki sayt ID sini yuboring (masalan: <code>@kunuzofficial</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_test_source))
async def process_test_source(message: Message, state: FSMContext) -> None:
    """Manbani testlash natijasini ko'rsatish."""
    if not await _require_admin(message, state):
        return
    ident = (message.text or "").strip()
    await state.clear()
    status_msg = await message.answer(f"⏳ <b>'{html.escape(ident, quote=False)}' tekshirilmoqda...</b>", parse_mode="HTML")
    res = await source_manager.test_single_source(ident)
    tg_count = len(source_manager.telegram_channels)
    web_count = len(source_manager.web_sources)

    if not res.get("success"):
        await status_msg.edit_text(
            f"❌ Xatolik yuz berdi: {html.escape(str(res.get('error', '')), quote=False)}",
            parse_mode="HTML"
        )
        await message.answer("Boshqaruv menyusi:", reply_markup=get_sources_reply_keyboard(tg_count, web_count))
        return

    text = (
        f"✅ <b>Tekshiruv natijasi:</b> {html.escape(str(res.get('source_name', '')), quote=False)}\n"
        f"• Turi: <b>{html.escape(str(res.get('source_type', '')), quote=False)}</b>\n"
        f"• Olingan so'nggi postlar: <b>{res.get('total_fetched')} ta</b>\n"
        f"• Metroga oid yangiliklar: <b>{res.get('metro_found')} ta</b>\n\n"
    )
    samples = res.get("sample_items", [])
    if samples:
        text += "<b>Oxirgi postlardan namunalar:</b>\n"
        for s in samples[:3]:
            text += f"• <i>{html.escape(s.title[:80], quote=False)}</i>\n"

    await status_msg.edit_text(text, parse_mode="HTML")
    await message.answer("Boshqaruv menyusi:", reply_markup=get_sources_reply_keyboard(tg_count, web_count))


@router.message(StateFilter("*"), Command("settings"))
@router.message(StateFilter("*"), F.text == "⚙️ Sozlamalar")
async def cmd_settings_menu(message: Message, state: FSMContext) -> None:
    """Sozlamalar bo'limi Reply klaviaturasini ochish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    await message.answer(
        build_settings_text(),
        parse_mode="HTML",
        reply_markup=get_settings_reply_keyboard(source_manager.is_paused)
    )


@router.message(StateFilter("*"), F.text.in_(["▶️ Kuzatuvni yoqish", "⏸️ Kuzatuvni to'xtatish", "▶️ Monitoringni yoqish", "⏸️ Monitoringni to'xtatish"]))
async def cmd_toggle_monitoring(message: Message, state: FSMContext) -> None:
    """Monitoringni to'xtatish yoki qayta yoqish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    is_paused = source_manager.toggle_pause()
    state_word = "vaqtincha to'xtatildi (Pause)" if is_paused else "qayta ishga tushirildi (24/7 Faol)"
    await message.answer(
        f"⚡ <b>Monitoring {state_word}!</b>",
        parse_mode="HTML",
        reply_markup=get_settings_reply_keyboard(is_paused)
    )


@router.message(StateFilter("*"), Command("ping", "diag"))
@router.message(StateFilter("*"), F.text == "🩺 Diagnostika")
async def cmd_diagnostics(message: Message, state: FSMContext) -> None:
    """Tizim diagnostikasi va Telegram API ping kechikishini o'lchash."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    t_start = time.time()
    ping_msg = await message.answer("📡 Server va Telegram API bilan aloqa tekshirilmoqda...")
    latency_ms = (time.time() - t_start) * 1000

    now_uz = format_uz_time(fmt="%H:%M:%S | %d.%m.%Y (UTC+5)")
    admin_count = len(settings.admin_id_list)
    group_count = len(settings.group_id_list)
    total_sources = len(source_manager.telegram_channels) + len(source_manager.web_sources)

    text = (
        "🩺 <b>TIZIM DIAGNOSTIKASI VA PING:</b>\n\n"
        f"⚡ <b>Telegram API kechikishi:</b> <code>{latency_ms:.1f} ms</code>\n"
        f"🕒 <b>O'zbekiston joriy vaqti:</b> <code>{now_uz}</code>\n"
        f"🟢 <b>Monitoring holati:</b> {'⏸️ Toxtatilgan' if source_manager.is_paused else '24/7 Faol'}\n"
        f"🌐 <b>Kuzatilayotgan manbalar:</b> {total_sources} ta\n"
        f"👥 <b>Ogohlantirish oluvchilar:</b> {admin_count} ta\n"
        f"📢 <b>Ulangan guruhlar:</b> {group_count} ta\n"
        f"🗂️ <b>Xotiradagi kesh:</b> {storage.count} ta xabar\n"
        f"🧠 <b>Antidublikat xotirasi:</b> {len(deduplicator._history)} ta voqea\n\n"
        "<i>Barcha asinxron jarayonlar to'liq barqaror ishlamoqda.</i>"
    )
    await ping_msg.edit_text(text, parse_mode="HTML")


INTERVAL_PRESETS = {
    "⏱️ 30s": 30,
    "⏱️ 60s": 60,
    "⏱️ 90s": 90,
    "⏱️ 120s": 120,
    "⏱️ 3 min": 180,
    "⏱️ 5 min": 300,
    "⏱️ 10 min": 600,
}

@router.message(
    StateFilter("*"),
    F.text.startswith("⏱️") | F.text.in_([
        "30s", "60s", "90s", "120s", "3 min", "5 min", "10 min",
        "3 minut", "5 minut", "10 minut"
    ])
)
async def cmd_set_interval(message: Message, state: FSMContext) -> None:
    """Tekshirish intervalini o'zgartirish (30s, 60s, 90s, 120s, 3 min, 5 min, 10 min)."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    txt = (message.text or "").strip()

    new_int = None
    if txt in INTERVAL_PRESETS:
        new_int = INTERVAL_PRESETS[txt]
    elif "min" in txt.lower():
        digits = re.findall(r'\d+', txt)
        if digits:
            new_int = int(digits[0]) * 60
    elif "s" in txt.lower() or "interval" in txt.lower():
        digits = re.findall(r'\d+', txt)
        if digits:
            new_int = int(digits[0])

    if new_int and 10 <= new_int <= 3600:
        settings.CHECK_INTERVAL_SECONDS = new_int
        if new_int >= 60 and new_int % 60 == 0:
            human_str = f"har <b>{new_int} soniyada ({new_int // 60} daqiqada)</b>"
        else:
            human_str = f"har <b>{new_int} soniyada</b>"

        await message.answer(
            f"✅ <b>Avtomatik tekshiruv oralig'i muvaffaqiyatli sozlandi!</b>\n\n"
            f"⏱️ Yangi interval: {human_str}\n\n"
            f"⚡ <i>Server endi belgilangan vaqt oralig'ida manbalarni me'yorida tekshirib boradi.</i>",
            parse_mode="HTML",
            reply_markup=get_settings_reply_keyboard(source_manager.is_paused)
        )
    else:
        await message.answer(
            "⚠️ Noto'g'ri interval qiymati. Iltimos, menyudagi tugmalardan birini tanlang.",
            reply_markup=get_settings_reply_keyboard(source_manager.is_paused)
        )


@router.message(StateFilter("*"), Command("keywords"))
@router.message(StateFilter("*"), F.text == "🏷️ Kalit so'zlar")
async def cmd_keywords_menu(message: Message, state: FSMContext) -> None:
    """Kalit so'zlar menyusi."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    await message.answer(
        build_keywords_text(),
        parse_mode="HTML",
        reply_markup=get_keywords_reply_keyboard()
    )


@router.message(StateFilter("*"), F.text.in_(["➕ So'z qo'shish", "➕ Yangi kalit so'z qo'shish"]))
async def cmd_add_keyword_start(message: Message, state: FSMContext) -> None:
    """Yangi kalit so'z kiritish so'rovi."""
    if not await _require_admin(message, state):
        return
    await state.set_state(AdminStates.waiting_for_new_keyword)
    await message.answer(
        "➕ <b>YANGI KALIT SO'Z QO'SHISH:</b>\n\n"
        "Metroga oid yangi so'z yoki bekat nomini kiriting (masalan: <code>Yangi Toshkent bekati</code>):",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_new_keyword))
async def process_add_keyword(message: Message, state: FSMContext) -> None:
    """Kalit so'zni saqlash."""
    if not await _require_admin(message, state):
        return
    kw = (message.text or "").strip()
    await state.clear()
    success = add_custom_keyword(kw)
    if success:
        await message.answer(
            f"✅ <b>'{html.escape(kw, quote=False)}'</b> kalit so'zi muvaffaqiyatli qo'shildi va filtrga kiritildi!",
            parse_mode="HTML",
            reply_markup=get_keywords_reply_keyboard()
        )
    else:
        await message.answer(
            "⚠️ Kalit so'z juda qisqa yoki xatolik yuz berdi.",
            reply_markup=get_keywords_reply_keyboard()
        )


@router.message(StateFilter("*"), F.text.in_(["🔍 Matnni tekshirish", "🔍 Matn tekshirish"]))
async def cmd_test_text_start(message: Message, state: FSMContext) -> None:
    """Matnni filtrdan tekshirish so'rovi."""
    if not await _require_admin(message, state):
        return
    await state.set_state(AdminStates.waiting_for_test_text)
    await message.answer(
        "🔍 <b>MATNNI FILTRDAN TEKSHIRISH:</b>\n\n"
        "Ixtiyoriy xabar matnini yuboring. Tizim uning metroga aloqadorligi, AI tahlili va dublikat holatini ko'rsatib beradi:",
        parse_mode="HTML",
        reply_markup=get_cancel_keyboard()
    )


@router.message(StateFilter(AdminStates.waiting_for_test_text))
async def process_test_text(message: Message, state: FSMContext) -> None:
    """Yuborilgan matnni filtr, AI va dublikat tahlilidan o'tkazish."""
    if not await _require_admin(message, state):
        return
    text = (message.text or "").strip()
    await state.clear()

    analysis = explain_filter(text, text)
    is_metro = analysis.get("is_metro", False)
    tags = analysis.get("tags", [])
    reason = html.escape(str(analysis.get("reason", "")), quote=False)
    matched = analysis.get("matched", [])

    is_dup, dup_source, sim = deduplicator.is_duplicate(text, text, "Manual")

    verdict_icon = "🟢 QABUL QILINADI (METROGA OID)" if is_metro else "🔴 RAD ETILADI (METROGA ALOQADOR EMAS)"
    tags_str = html.escape(" ".join(tags), quote=False) if tags else "Mavjud emas"
    matched_str = html.escape(", ".join(str(m) for m in matched), quote=False) if matched else "Mos keluvchi belgilar yo'q"
    dup_str = (
        f"⚠️ Ha! (Asl manba: {html.escape(str(dup_source or ''), quote=False)}, o'xshashlik: {sim*100:.1f}%)"
        if is_dup
        else f"✅ Yo'q (Maksimal o'xshashlik: {sim*100:.1f}%)"
    )

    result_text = (
        "🔍 <b>FILTR TAHLILI NATIJASI:</b>\n\n"
        f"<b>Qaror:</b> {verdict_icon}\n"
        f"🏷️ <b>Berilgan teglar:</b> <code>{tags_str}</code>\n"
        f"🔍 <b>Tahlil sababi:</b> {reason}\n"
        f"📌 <b>Aniqlangan belgilar:</b> <code>{matched_str}</code>\n\n"
        f"🧠 <b>Kross-dublikat tekshiruvi:</b>\n{dup_str}"
    )
    await message.answer(result_text, parse_mode="HTML", reply_markup=get_keywords_reply_keyboard())


@router.message(StateFilter("*"), Command("cache"))
@router.message(StateFilter("*"), F.text.in_(["🧹 Kesh", "🧹 Keshni tozalash"]))
async def cmd_cache_menu(message: Message, state: FSMContext) -> None:
    """Kesh bo'limi Reply klaviaturasini ochish."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    await message.answer(
        build_cache_text(),
        parse_mode="HTML",
        reply_markup=get_cache_reply_keyboard()
    )


@router.message(StateFilter("*"), F.text.in_(["🗑️ Postlar keshi", "🗑️ Ko'rilgan postlar keshini tozalash"]))
async def cmd_clear_seen_cache(message: Message, state: FSMContext) -> None:
    """Seen posts keshini tozalash."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    c = storage.clear()
    await message.answer(
        f"✅ <b>Ko'rilgan xabarlar keshi tozalandi ({c} ta element o'chirildi)!</b>",
        parse_mode="HTML",
        reply_markup=get_cache_reply_keyboard()
    )


@router.message(StateFilter("*"), F.text.in_(["🧠 Dublikat izlari", "🧠 Antidublikat xotirasini tozalash"]))
async def cmd_clear_dedup_cache(message: Message, state: FSMContext) -> None:
    """Antidublikat izlarini tozalash."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    c = deduplicator.clear_history()
    await message.answer(
        f"✅ <b>Antidublikat xotirasi tozalandi ({c} ta voqea o'chirildi)!</b>",
        parse_mode="HTML",
        reply_markup=get_cache_reply_keyboard()
    )


@router.message(StateFilter("*"), F.text.in_(["🧹 Barcha kesh", "🧹 BARCHA keshni tozalash"]))
async def cmd_clear_all_cache(message: Message, state: FSMContext) -> None:
    """Barcha keshni tozalash."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    c1 = storage.clear()
    c2 = deduplicator.clear_history()
    await message.answer(
        f"✅ <b>Barcha kesh to'liq tozalandi!</b>\n({c1} ta xabar ID, {c2} ta dublikat izi o'chirildi)",
        parse_mode="HTML",
        reply_markup=get_cache_reply_keyboard()
    )


@router.message(StateFilter("*"), Command("logs"))
@router.message(StateFilter("*"), F.text.in_(["📋 Loglar", "📋 Tizim loglari"]))
@router.message(StateFilter("*"), F.text.in_(["🔄 Yangilash", "🔄 Loglarni yangilash"]))
async def cmd_system_logs(message: Message, state: FSMContext) -> None:
    """Tizim loglarini ko'rsatish va yangilash."""
    if not await _require_admin(message, state):
        return
    await state.clear()
    logs_text = html.escape(get_recent_logs(lines=25))
    text = (
        "📋 <b>TIZIMNING SO'NGGI LOGLARI (OXIRGI 25 TA):</b>\n\n"
        f"<pre><code>{logs_text}</code></pre>"
    )
    await message.answer(text, parse_mode="HTML", reply_markup=get_logs_reply_keyboard())


@router.message(Command("id", "group_id", "getid"))
async def cmd_get_id(message: Message) -> None:
    """Joriy chat yoki guruh identifikatorini aniqlash."""
    chat = message.chat
    chat_type = html.escape(str(chat.type), quote=False)
    chat_id = chat.id
    chat_title = html.escape(str(chat.title or chat.full_name or "Chat"), quote=False)
    
    await message.answer(
        f"📋 <b>CHAT MA'LUMOTLARI:</b>\n\n"
        f"🏷️ <b>Nomi:</b> {chat_title}\n"
        f"📁 <b>Turi:</b> <code>{chat_type}</code>\n"
        f"🆔 <b>Chat ID:</b> <code>{chat_id}</code>\n\n"
        f"💡 <i>Guruhga xabarlar borishi uchun ushbu ID ni .env faylidagi <code>GROUP_ID={chat_id}</code> qatoriga qo'ying.</i>",
        parse_mode="HTML",
        reply_markup=_main_kb(message)
    )


# =========================================================================
# POST OSTIDAGI INLINE TUGMALAR HANDLERLARI
# =========================================================================

@router.callback_query(F.data == "btn_check_now")
async def cb_check_now(call: CallbackQuery) -> None:
    """Post ostidagi '🔄 Qayta tekshirish' tugmasi bosilganda."""
    uid = call.from_user.id if call.from_user else None
    if not is_admin_user(uid):
        await call.answer("⛔ Ushbu tugma faqat adminlar uchun!", show_alert=True)
        return
    if getattr(source_manager, "is_scanning", False):
        await call.answer("⏳ Tekshiruv allaqachon ketmoqda...", show_alert=True)
        return

    await call.answer("🔄 Manbalar tekshirilmoqda...")
    try:
        new_alerts, stats = await source_manager.scan_all_sources()
        for idx, item in enumerate(new_alerts, 1):
            await send_metro_alert(call.bot, item)
            if idx < len(new_alerts):
                await asyncio.sleep(0.5)
        if call.message:
            await call.message.answer(
                f"✅ <b>Tekshiruv yakunlandi!</b> ({stats['elapsed_seconds']}s)\n"
                f"🚨 Yangi metro xabarlari: <b>{stats['metro_alerts_found']} ta</b>",
                parse_mode="HTML"
            )
    except Exception as e:
        logger.error(f"Callback qayta tekshirishda xatolik: {e}")


@router.callback_query(F.data == "btn_status")
async def cb_status(call: CallbackQuery) -> None:
    """Post ostidagi '📊 Tizim holati' tugmasi bosilganda."""
    await call.answer()
    if call.message:
        await call.message.answer(build_status_text(), parse_mode="HTML")


@router.callback_query()
async def safe_fallback_callback(call: CallbackQuery) -> None:
    """Oldingi inline tugmalar bosilganda xato bermasdan xabar berish."""
    await call.answer("Iltimos, pastdagi asosiy klaviatura menyusidan foydalaning.")
