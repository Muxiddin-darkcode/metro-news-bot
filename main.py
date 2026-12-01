import os
import sys
import asyncio
import logging
import httpx
from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode

from config import settings, logger, log_buffer, uz_now, format_uz_time
from core.storage import storage
from core.deduplicator import deduplicator
from parsers.manager import source_manager
from bot.middlewares import AdminOnlyMiddleware
from bot.handlers import router as admin_router
from bot.notifier import send_metro_alert

health_runner = None

async def daily_cache_cleaner_loop(bot: Bot):
    """
    Har kuni ertalab soat 07:00 da (O'zbekiston vaqti UTC+5)
    kesh ma'lumotlarini (seen_posts va dublikat izlarini) avtomatik tozalaydi
    va barcha adminlarga hisobot xabarini yuboradi.
    """
    logger.info("Har kungi 07:00 da keshni tozalash va adminlarga xabar berish xizmati faollashtirildi.")
    last_cleaned_day = None

    while True:
        try:
            now = uz_now()
            today_str = now.strftime("%Y-%m-%d")

            # Ertalab soat 07:00 (07:00 dan 07:02 gacha) va bugun hali tozalanmagan bo'lsa
            if now.hour == 7 and now.minute <= 2 and last_cleaned_day != today_str:
                logger.info("🕒 Rejaviy vaqt keldi: Ertalabki soat 07:00 kesh tozalash boshlanmoqda...")
                last_cleaned_day = today_str

                cleared_posts = storage.clear()
                cleared_dedup = deduplicator.clear_history()

                time_str = format_uz_time(now, "%H:%M | %d.%m.%Y")
                report_text = (
                    "🧹 <b>KESH AVTOMATIK TOZALANDI (07:00)</b>\n\n"
                    f"🕒 <b>Vaqt:</b> {time_str} (O'zbekiston vaqti)\n"
                    f"🗑️ <b>Tozalangan ko'rilgan postlar:</b> <b>{cleared_posts} ta</b>\n"
                    f"🧠 <b>Yangilangan dublikat xotirasi:</b> <b>{cleared_dedup} ta</b>\n\n"
                    "⚡ <i>Bugungi yangi kun uchun barcha axborot manbalari yangitdan toza monitoring qilinadi.</i>"
                )

                admin_ids = settings.admin_id_list
                for admin_id in admin_ids:
                    try:
                        await bot.send_message(
                            chat_id=admin_id,
                            text=report_text,
                            parse_mode=ParseMode.HTML
                        )
                    except Exception as err:
                        logger.warning(f"Admin {admin_id} ga 07:00 kesh hisoboti yetkazilmadi: {err}")

                logger.info(f"07:00 kesh tozalash muvaffaqiyatli yakunlandi. {cleared_posts} ta post tozalandi.")

        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"07:00 kesh tozalash tsiklida xatolik: {e}", exc_info=True)

        # Har 20 soniyada vaqtni tekshirib turadi
        await asyncio.sleep(20)

async def monitor_background_loop(bot: Bot):
    """
    24/7 orqa fonda ishlovchi asinxron kuzatuvchi.
    Har CHECK_INTERVAL_SECONDS (masalan 60s) vaqtda barcha manbalarni
    tekshirib, yangi metro xabarlarini darhol adminlar va guruhga yetkazadi.
    """
    logger.info("Asinxron monitoring tsikli ishga tushirildi...")
    await asyncio.sleep(3)

    while True:
        try:
            if getattr(source_manager, "is_paused", False):
                logger.info("Monitoring vaqtincha to'xtatilgan (Paused). Keyingi tekshiruvgacha kutilmoqda...")
                await asyncio.sleep(settings.CHECK_INTERVAL_SECONDS)
                continue

            logger.info("Manbalar bo'yicha navbatdagi tekshiruv boshlanmoqda...")
            new_alerts, stats = await source_manager.scan_all_sources()

            if new_alerts:
                logger.info(f"🚨 {len(new_alerts)} ta yangi metro xabari topildi! Xabarlar darhol formatlanib yetkazilmoqda...")
                for idx, item in enumerate(new_alerts, 1):
                    logger.info(f"[{idx}/{len(new_alerts)}] Yangilik yetkazilmoqda: {item.title[:60]}...")
                    await send_metro_alert(bot, item)
                    if idx < len(new_alerts):
                        await asyncio.sleep(0.3)
            else:
                logger.info("Yangi metro xabarlari aniqlanmadi.")

        except asyncio.CancelledError:
            logger.info("Monitoring tsikli to'xtatildi.")
            break
        except Exception as e:
            logger.error(f"Monitoring tsiklida kutilmagan xatolik: {e}", exc_info=True)

        await asyncio.sleep(settings.CHECK_INTERVAL_SECONDS)


async def start_health_server():
    """Render va boshqa bulutli serverlar uchun bepul HTTP port eshituvchisi va holat/log tekshiruvi."""
    global health_runner
    port = int(os.environ.get("PORT", 8080))
    app = web.Application()

    def _is_http_authorized(req: web.Request) -> bool:
        token = (settings.HEALTH_AUTH_TOKEN or "").strip()
        if not token:
            return False
        auth_header = req.headers.get("Authorization", "")
        query_token = req.query.get("token", "")
        return auth_header == f"Bearer {token}" or query_token == token

    async def handle_root(req):
        return web.Response(text="🚇 Metro News Monitoring Bot is Running 24/7!")

    async def handle_health(req):
        return web.Response(text="OK")

    async def handle_logs(req):
        if not _is_http_authorized(req):
            return web.Response(status=403, text="Forbidden: HEALTH_AUTH_TOKEN talab qilinadi.")
        return web.Response(
            text="\n".join(log_buffer) if log_buffer else "Hali loglar yo'q.",
            content_type="text/plain",
            charset="utf-8"
        )

    async def handle_status(req):
        base_lines = [
            f"Bot Token bor: {bool(settings.BOT_TOKEN and 'YOUR' not in settings.BOT_TOKEN)}",
            f"Manbalar soni: {len(source_manager.telegram_channels) + len(source_manager.web_sources)}",
            f"Manbalar tekshiruvi: {source_manager.last_check_duration:.2f}s ketdi",
        ]
        if _is_http_authorized(req):
            base_lines.extend([
                f"Adminlar: {settings.admin_id_list}",
                f"Guruhlar: {settings.group_id_list}",
                f"Jami yuboriladigan chatlar: {settings.target_chat_ids}",
            ])
        return web.Response(
            text="\n".join(base_lines) + "\n",
            content_type="text/plain",
            charset="utf-8"
        )

    app.router.add_get("/", handle_root)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/logs", handle_logs)
    app.router.add_get("/status", handle_status)

    health_runner = web.AppRunner(app)
    await health_runner.setup()
    site = web.TCPSite(health_runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"Health-check veb server {port}-portda ishga tushirildi. (/health, /logs, /status faol)")


async def keep_alive_loop():
    """
    Render Free Web Service 15 daqiqada uxlab (spin down) qolmasligi uchun
    har 7 daqiqada serverning /health manziliga so'rov yuborib, uyg'oq ushlab turadi.
    """
    await asyncio.sleep(60)  # Server to'liq ko'tarilishini kutish
    external_url = (
        os.environ.get("RENDER_EXTERNAL_URL") or 
        os.environ.get("SELF_PING_URL") or 
        "https://metro-news-bot.onrender.com"
    ).rstrip("/")
    health_url = f"{external_url}/health"
    logger.info(f"Keep-alive self-ping xizmati ishga tushdi: {health_url}")

    while True:
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                resp = await client.get(health_url)
                if resp.status_code == 200:
                    logger.info("Keep-alive ping muvaffaqiyatli: Server 24/7 faol holatda.")
                else:
                    logger.warning(f"Keep-alive ping status: {resp.status_code}")
        except Exception as e:
            logger.debug(f"Keep-alive ping xatosi (qayta uriniladi): {e}")

        # Har 7 daqiqada (420 soniya) ping yuborish (Render 15 daqiqada uxlaydi)
        await asyncio.sleep(420)

async def run_bot():
    """Asosiy bot va monitoringni ishga tushirish funksiyasi."""
    # Render yoki bulutli serverlarda (Docker, Railway, VPS) HTTP health server ochish
    try:
        await start_health_server()
    except Exception as he:
        logger.warning(f"Health-check serverni ochishda ogohlantirish: {he}")
    token = settings.BOT_TOKEN
    
    if not token or token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        logger.warning(
            "\n" + "="*70 + "\n"
            "DIQQAT: .env faylida BOT_TOKEN ko'rsatilmagan!\n"
            "Iltimos, Telegram @BotFather dan olgan bot tokeningizni .env fayliga kiriting.\n"
            "Admin ID laringizni ham ADMIN_IDS qatoriga yozing.\n"
            "="*70
        )
        # Agar bot token hali kiritilmagan bo'lsa, monitoring tizimini konsol test rejimida sinab ko'ramiz
        logger.info("Sinov (Test-Scan) rejimida 80 ta manbani bir marta to'liq skanerlab ko'ramiz...")
        alerts, stats = await source_manager.scan_all_sources()
        print("\n--- TEKSHIRUV STATISTIKASI ---")
        for k, v in stats.items():
            print(f"{k}: {v}")
        if alerts:
            print(f"\nTopilgan metro xabarlari ({len(alerts)} ta):")
            for a in alerts:
                print(f"[{a.source_name}] {a.title} ({a.url})")
        else:
            print("\nUshbu so'nggi xabarlar orasida metroga oid yangilik topilmadi.")
        return

    # aiogram Bot va Dispatcher yaratish
    bot = Bot(token=token)
    dp = Dispatcher()

    # Xavfsizlik: Begonalarni cheklovchi middleware (Xabarlar va Callback tugmalar uchun)
    admin_middleware = AdminOnlyMiddleware()
    dp.message.middleware(admin_middleware)
    dp.callback_query.middleware(admin_middleware)
    dp.include_router(admin_router)


    # Avvalgi webhook va qolib ketgan xabarlarni tozalash (polling xatosiz boshlanishi uchun)
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Webhook tozalandi va kutayotgan eski yangilanishlar olib tashlandi.")
    except Exception as e:
        logger.warning(f"Webhook tozalashda xatolik: {e}")

    # Orqa fondagi monitoring vazifasini ishga tushirish
    monitor_task = asyncio.create_task(monitor_background_loop(bot))
    # Render uxlamasligi uchun keep-alive vazifasi
    keep_alive_task = asyncio.create_task(keep_alive_loop())
    # Har kuni ertalab soat 07:00 da keshni avtomatik tozalash va hisobot yuborish
    cleaner_task = asyncio.create_task(daily_cache_cleaner_loop(bot))

    logger.info(
        f"Metro Monitoring Bot muvaffaqiyatli ishga tushdi! "
        f"Adminlar: {settings.admin_id_list}"
    )

    try:
        # Bot pollingni uzluksiz, avtomatik qayta tiklanuvchi rejimda boshlash
        while True:
            try:
                await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types(), handle_signals=False)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error(f"Telegram pollingda kutilmagan uzilish: {exc}. 5 soniyadan so'ng qayta ulanadi...")
                await asyncio.sleep(5)
    finally:
        monitor_task.cancel()
        keep_alive_task.cancel()
        cleaner_task.cancel()
        await source_manager.close_http_client()
        if health_runner:
            await health_runner.cleanup()
        await bot.session.close()
        logger.info("Bot to'xtatildi.")

if __name__ == "__main__":
    try:
        asyncio.run(run_bot())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Dastur to'xtatildi.")

