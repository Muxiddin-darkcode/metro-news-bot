import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.filter import is_metro_related
from core.deduplicator import CrossSourceDeduplicator

class TestStrictMetroMonitoring(unittest.TestCase):
    def test_uzbek_metro_news(self):
        # 1. Rasmiy metro kanali xabari (O'zbekcha)
        title_1 = "1,2 MILLIONINCHI YO‘LOVCHINI ANIQLASH ARAFASIDAMIZ!"
        content_1 = "Yangi o‘quv yili boshlanishi bilan Toshkent metropolitenida yo'lovchilar oqimi oshdi."
        is_rel_1, tags_1 = is_metro_related(title_1, content_1)
        self.assertTrue(is_rel_1)
        self.assertIn("#metro", tags_1)

        # 2. Daryo / Kun.uz o'zbekcha xabari
        title_2 = "Toshkent metrosining Chilonzor yo'lida harakat vaqtincha to'xtatildi"
        content_2 = "Texnik nosozlik sababli vagonlar harakatida kechikish kuzatildi."
        is_rel_2, tags_2 = is_metro_related(title_2, content_2)
        self.assertTrue(is_rel_2)
        self.assertIn("#chilonzor", tags_2)

        # 3. O'zbekcha bekat xabari
        title_3 = "Paxtakor bekatida ta'mirlash ishlari o'tkazilmoqda"
        content_3 = "Yo'lovchilar uchun eskalator harakati vaqtincha cheklandi."
        is_rel_3, tags_3 = is_metro_related(title_3, content_3)
        self.assertTrue(is_rel_3)

    def test_russian_tashkent_metro_news(self):
        # Mahalliy Toshkent narx oshishi xabari (Kurbanoff.net)
        title = "С 1 октября предлагается повысить стоимость одной поездки в автобусах и метро"
        content = "В Ташкенте тариф при электронной оплате составит 2500 сум."
        is_rel, tags = is_metro_related(title, content)
        self.assertTrue(is_rel)
        self.assertIn("#metro", tags)

    def test_foreign_and_fake_metro_rejections(self):
        # 1. Tokio/Yaponiya mushuklari xabari (chet el metrosi)
        is_cat, _ = is_metro_related(
            "Кошки спасаются от жары в дренажных тоннелях",
            "В японском метро животные нашли настоящее укрытие от ветра и холода."
        )
        self.assertFalse(is_cat, "Yaponiya metrosi haqidagi mushuklar xabari o'tmasligi shart!")

        # 2. Rossiya Interfax umumiy xabari
        is_interfax, _ = is_metro_related(
            "Что произошло за день: понедельник, 28 сентября",
            "В Москве произошел пожар возле торгового центра Metro Cash and Carry."
        )
        self.assertFalse(is_interfax, "Rossiya va savdo markazi xabari o'tmasligi shart!")

        # 3. Basketbol va Samarqand chempionati
        is_bb, _ = is_metro_related(
            "O'zbekiston basketbol chempionati Samarqandda yakunlandi",
            "G'oliblarga diplom va sovg'alar topshirildi."
        )
        self.assertFalse(is_bb)

        # 4. Ko'chmas mulk / Uy-joy reklamasi
        is_ad, _ = is_metro_related(
            "Chilonzorda metroga yaqin 3 xonali kvartira sotiladi",
            "Yangi ta'mirdan chiqqan, narxi 55000$, telefon: +998901234567"
        )
        self.assertFalse(is_ad, "Metro yaqinidagi kvartira reklamasi o'tmasligi shart!")

        # 5. Sport va yengil atletika masofasi (200 metr yugurish / medal)
        is_sport, _ = is_metro_related(
            "31 медаль за неделю: как Узбекистан выступает на Азиатских играх-2026",
            "на дистанции 200 метров Шохсанам Шерзодова опередила соперниц"
        )
        self.assertFalse(is_sport, "Sportdagi 200 metr masofa metro deb qabul qilinmasligi shart!")

        # 6. Elektr podstansiyasi ("подстанция")
        is_substation, _ = is_metro_related(
            "На подстанции произошла авария",
            "В части района временно отключили электричество из-за ремонта на подстанции."
        )
        self.assertFalse(is_substation, "Elektr podstansiyasi xabari metro deb o'tmasligi kerak!")

        # 7. Avtomobil halqa yo'li YTH ("Kichik halqa yo'li")
        is_ring_road, _ = is_metro_related(
            "Toshkentda Kichik halqa yo'li bo'yida YTH sodir bo'ldi",
            "Ikki avtomobil to'qnashuvi oqibatida yo'lda tirbandlik yuzaga keldi."
        )
        self.assertFalse(is_ring_road, "Avtomobil halqa yo'li xabari metro deb o'tmasligi kerak!")

        # 8. Chet el metrosida O'zbekiston eslatilganda ham rad etilishi
        is_foreign_uz, _ = is_metro_related(
            "O'zbekistonlik sayyohlar Moskva metrosida adashib qoldi",
            "В Москве туристы из Узбекистана рассказали о поездке в московском метро."
        )
        self.assertFalse(is_foreign_uz, "Chet el metrosi haqidagi xabar rad etilishi kerak!")

        # 9. Metro yaqinidagi ofis/kvartira ijarasi (ruscha va o'zbekcha)
        is_office_ad, _ = is_metro_related(
            "Сдается офис рядом со станцией метро",
            "Свежий ремонт, в шаговой доступности от метро, цена 800$"
        )
        self.assertFalse(is_office_ad, "Metro yonidagi ofis ijarasi rad etilishi kerak!")

        # 10. Homiylik reklamasi
        is_sponsored, _ = is_metro_related(
            "Toshkent metrosida tezkor internet",
            "#reklama\nYangi tariflarga ulaning!"
        )
        self.assertFalse(is_sponsored, "Reklama postlari rad etilishi kerak!")


    def test_cross_source_deduplication(self):
        test_cache_file = Path("data/test_fingerprints.json")
        if test_cache_file.exists():
            test_cache_file.unlink()

        dedup = CrossSourceDeduplicator(filepath=test_cache_file, threshold=0.60)

        # 1-Manba (Daryo O'zbekcha)
        title_1 = "Toshkent metrosining Chilonzor yo'lida poyezd to'xtab qoldi"
        content_1 = "Texnik nosozlik sababli vagonlar harakatida 15 daqiqalik kechikish yuzaga keldi."
        is_dup_1, _, _ = dedup.is_duplicate(title_1, content_1, "Telegram / @daryo")
        self.assertFalse(is_dup_1)
        dedup.register_event(title_1, content_1, "Telegram / @daryo", "https://t.me/daryo/101")

        # 2-Manba (Kun.uz O'zbekcha ayni voqea)
        title_2 = "Chilonzor metro yo'lida poyezd to'xtab qoldi: rasmiy ma'lumot"
        content_2 = "Toshkent metrosida texnik nosozlik sababli vagonlar harakati vaqtincha to'xtab qoldi."
        is_dup_2, orig_2, _ = dedup.is_duplicate(title_2, content_2, "Kun.uz")
        self.assertTrue(is_dup_2, "Ayni voqea takrori to'xtatilishi shart!")
        self.assertEqual(orig_2, "Telegram / @daryo")

        if test_cache_file.exists():
            test_cache_file.unlink()

    def test_group_id_and_target_chats(self):
        from config import Settings
        s = Settings(_env_file=None, ADMIN_IDS="111,222", GROUP_ID="-100987654321")
        self.assertEqual(s.admin_id_list, [111, 222])
        self.assertEqual(s.group_id_list, [-100987654321])
        self.assertEqual(s.target_chat_ids, [111, 222, -100987654321])

        # 3 ta alohida admin o'zgaruvchisi testi
        s_3vars = Settings(_env_file=None, ADMIN_ID_1="111", ADMIN_ID_2="222", ADMIN_ID_3="333")
        self.assertEqual(s_3vars.admin_id_list, [111, 222, 333])

        # Test empty group ID
        s_empty = Settings(_env_file=None, ADMIN_IDS="111,222", GROUP_ID="")
        self.assertEqual(s_empty.target_chat_ids, [111, 222])

    def test_custom_keywords_and_explain_filter(self):
        from core.filter import (
            add_custom_keyword,
            remove_custom_keyword,
            get_custom_keywords,
            explain_filter,
            is_metro_related
        )
        test_kw = "yangi toshkent bekati"
        add_custom_keyword(test_kw)
        self.assertIn(test_kw, get_custom_keywords())

        # Test filter detection with custom keyword
        title = "Yangi Toshkent bekatida ta'mirlash ishlari boshlandi"
        is_rel, tags = is_metro_related(title, "")
        self.assertTrue(is_rel)

        # Test explain_filter
        res = explain_filter(title, "")
        self.assertTrue(res["is_metro"])
        self.assertTrue(any("Maxsus kalit so'z" in m for m in res["matched"]))

        # Cleanup
        remove_custom_keyword(test_kw)
        self.assertNotIn(test_kw, get_custom_keywords())

    def test_storage_and_deduplicator_cache_control(self):
        from core.storage import StorageManager
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            local_storage = StorageManager(filepath=tmp_path / "seen_posts.json", max_size=100)
            local_dedup = CrossSourceDeduplicator(filepath=tmp_path / "seen_fps.json", threshold=0.65)

            local_storage.mark_seen("http://test.url/1")
            self.assertEqual(local_storage.count, 1)
            c = local_storage.clear()
            self.assertEqual(c, 1)
            self.assertEqual(local_storage.count, 0)

            # Deduplicator threshold & history
            local_dedup.set_threshold(0.75)
            self.assertEqual(local_dedup.threshold, 0.75)
            local_dedup.register_event("Test Metro Sarlavhasi", "Detallar", "Test Manba", "http://test.url/2")
            self.assertEqual(len(local_dedup.get_recent_events()), 1)
            c2 = local_dedup.clear_history()
            self.assertEqual(c2, 1)
            self.assertEqual(len(local_dedup.get_recent_events()), 0)

    def test_source_manager_admin_features(self):
        from parsers.manager import SourceManager
        import tempfile
        import json

        with tempfile.NamedTemporaryFile("w+", delete=False, suffix=".json", encoding="utf-8") as f:
            json.dump({"telegram_channels": [{"username": "initial_channel", "name": "Init"}], "web_sources": []}, f)
            temp_path = Path(f.name)

        mgr = SourceManager(sources_file=temp_path)
        # Test pause/resume
        self.assertFalse(mgr.is_paused)
        mgr.pause()
        self.assertTrue(mgr.is_paused)
        mgr.resume()
        self.assertFalse(mgr.is_paused)
        mgr.toggle_pause()
        self.assertTrue(mgr.is_paused)

        # Test add/remove telegram
        ok, _ = mgr.add_telegram_channel("test_channel_123", name="Test Channel")
        self.assertTrue(ok)
        self.assertTrue(any(c["username"] == "test_channel_123" for c in mgr.telegram_channels))

        # Test remove telegram
        ok2, _ = mgr.remove_telegram_channel("test_channel_123")
        self.assertTrue(ok2)
        self.assertFalse(any(c["username"] == "test_channel_123" for c in mgr.telegram_channels))

        # Test add/remove web source
        ok_w, _ = mgr.add_web_source("Test Sayt", "https://test.uz", "https://test.uz/rss")
        self.assertTrue(ok_w)
        self.assertTrue(any(w["name"] == "Test Sayt" for w in mgr.web_sources))

        ok_w2, _ = mgr.remove_web_source("Test Sayt")
        self.assertTrue(ok_w2)
        self.assertFalse(any(w["name"] == "Test Sayt" for w in mgr.web_sources))

        if temp_path.exists():
            temp_path.unlink()

    def test_ai_analyzer_and_transliteration(self):
        from core.ai_analyzer import cyrillic_to_latin, contains_cyrillic, normalize_model_name, ai_analyzer
        from parsers.base import NewsItem

        # Test Cyrillic detection
        self.assertTrue(contains_cyrillic("Метро хабари"))
        self.assertFalse(contains_cyrillic("Metro xabari"))

        # Test Transliteration
        lat = cyrillic_to_latin("Метро Ташкента")
        self.assertEqual(lat, "Metro Tashkenta")

        # Test model normalizer
        self.assertEqual(normalize_model_name("llama-3.3-70b-versatile", ""), "meta-llama/llama-3.3-70b-instruct")
        self.assertEqual(normalize_model_name("gemini-3.5-flash-lite", "gemini-1.5-flash"), "gemini-1.5-flash")

        # Test Fallback guarantees Latin output
        item = NewsItem(
            title="Метрода янги поездлар ҳаракати бошланди",
            content="Тошкент метросида янги замонавий таркиблар синовдан ўтказилмоқда.",
            source_name="Spot.uz",
            url="https://spot.uz/1"
        )
        fallback = ai_analyzer._build_fallback_result(item)
        self.assertFalse(contains_cyrillic(fallback.title), "Fallback sarlavhasida krill harflari qolmasligi shart!")
        self.assertFalse(contains_cyrillic(fallback.summary), "Fallback xulosasida krill harflari qolmasligi shart!")

    def test_original_news_formatting_preserves_text(self):
        from core.ai_analyzer import format_original_news_html, format_original_news_caption
        from parsers.base import NewsItem

        item = NewsItem(
            title="Toshkent metrosida 5 vagonli poyezdlar sinovdan o'tkazildi",
            content="Metropoliten mutaxassislari yangi vagonlarning harakat xavfsizligini tekshirdi.",
            source_name="Gazeta.uz",
            url="https://gazeta.uz/metro1",
            tags=["#metro", "#vagon"]
        )

        html_text = format_original_news_html(item, badge="🟢 METRO YANGILIGI")
        caption_text = format_original_news_caption(item, badge="🟢 METRO YANGILIGI")

        # Asl sarlavha va matn buzilmasdan saqlanishi kerak
        self.assertIn("Toshkent metrosida 5 vagonli poyezdlar sinovdan o'tkazildi", html_text)
        self.assertIn("Metropoliten mutaxassislari yangi vagonlarning harakat xavfsizligini tekshirdi.", html_text)
        self.assertIn("Gazeta.uz", html_text)
        self.assertIn("METRO YANGILIK / MONITORING XABARI", html_text)
        self.assertIn("Sarlavha:", html_text)
        self.assertIn("Tafsilot:", html_text)

        self.assertIn("Toshkent metrosida 5 vagonli poyezdlar sinovdan o'tkazildi", caption_text)
        self.assertIn("Gazeta.uz", caption_text)

    def test_line_and_station_detection(self):
        from core.filter import detect_line_and_station, detect_metro_topic, is_disruption_text, is_resolution_text

        # 1. Chilonzor yo'li & Novza bekati
        l1, s1 = detect_line_and_station("Novza bekatida poyezd to'xtab qoldi")
        self.assertEqual(l1, "🔴 Chilonzor yo'li")
        self.assertEqual(s1, "📌 Novza bekati")
        self.assertTrue(is_disruption_text("Novza bekatida poyezd to'xtab qoldi"))

        # 2. O'zbekiston yo'li & Beruniy bekati
        l2, s2 = detect_line_and_station("Beruniy bekatida yangi turniketlar o'rnatildi")
        self.assertEqual(l2, "🔵 O'zbekiston yo'li")
        self.assertEqual(s2, "📌 Beruniy bekati")

        # 3. Yunusobod yo'li & Minor bekati
        l3, s3 = detect_line_and_station("Minor bekatida eskalator ta'mirlanmoqda")
        self.assertEqual(l3, "🟢 Yunusobod yo'li")
        self.assertEqual(s3, "📌 Minor bekati")

        # 4. Yerusti halqa yo'li & Texnopark bekati
        l4, s4 = detect_line_and_station("Texnopark bekatidan poyezdlar harakati qayta tiklandi")
        self.assertEqual(l4, "🟣 Yerusti halqa yo'li")
        self.assertEqual(s4, "📌 Texnopark (1-bekat) bekati")
        self.assertTrue(is_resolution_text("Texnopark bekatidan poyezdlar harakati qayta tiklandi"))

        # 5. Mavzu aniqlash (Tarif)
        topic = detect_metro_topic("Metroda ATTO kartasi bilan yurish tarifi 1700 so'm")
        self.assertIn("To'lov", topic)

    def test_resolution_bypasses_deduplication_and_search(self):
        test_cache = Path("data/test_resolution_dedup.json")
        if test_cache.exists():
            test_cache.unlink()

        dedup = CrossSourceDeduplicator(filepath=test_cache, threshold=0.60)

        # 1. Nosozlik xabari (Disruption)
        t1 = "Chilonzor yo'lida poyezd to'xtab qoldi"
        c1 = "Novza bekatida texnik nosozlik tufayli harakat vaqtincha to'xtatildi."
        is_dup_1, _, _ = dedup.is_duplicate(t1, c1, "Daryo")
        self.assertFalse(is_dup_1)
        dedup.register_event(t1, c1, "Daryo", "https://daryo.uz/1", line="🔴 Chilonzor yo'li", station="📌 Novza bekati")

        # 2. Ayni nosozlik takrori boshqa manbadan (Duplicate)
        t2 = "Chilonzor yo'nalishida poyezdlar to'xtab qoldi: nosozlik"
        c2 = "Toshkent metrosining Novza bekatida poyezd harakati to'xtab qoldi."
        is_dup_2, orig_2, _ = dedup.is_duplicate(t2, c2, "Kun.uz")
        self.assertTrue(is_dup_2, "Takroriy xabar dublikat sifatida tutilishi shart!")

        # 3. Harakat tiklangani haqidagi xabar (Resolution)
        t3 = "Chilonzor yo'lida poyezdlar harakati to'liq tiklandi"
        c3 = "Novza bekatidagi texnik nosozlik bartaraf etildi, poyezdlar odatiy rejimda yurmoqda."
        is_dup_3, _, _ = dedup.is_duplicate(t3, c3, "Gazeta.uz")
        self.assertFalse(is_dup_3, "Tiklanish xabari dublikat filtridan o'tib ketishi shart!")

        # 4. Qidiruv testi (Search)
        search_res = dedup.search_events("Novza")
        self.assertGreaterEqual(len(search_res), 1)
        self.assertIn("Novza", search_res[0].get("station", "") or search_res[0].get("content", ""))

        if test_cache.exists():
            test_cache.unlink()

    def test_formatter_instant_engine(self):
        from core.formatter import format_metro_alert
        from parsers.base import NewsItem

        # 1. To'xtash hodisasi
        item_1 = NewsItem(
            title="Novza bekatida poyezd to'xtab qoldi",
            content="Texnik nosozlik sababli oraliq intervallar uzaydi.",
            source_name="Daryo.uz",
            url="https://daryo.uz/n1"
        )
        alert_1 = format_metro_alert(item_1)
        self.assertEqual(alert_1.line, "🔴 Chilonzor yo'li")
        self.assertEqual(alert_1.station, "📌 Novza bekati")
        self.assertFalse(alert_1.is_resolution)
        self.assertIn("Novza bekatida poyezd to'xtab qoldi", alert_1.html_text)
        self.assertIn("🔴 Chilonzor yo'li", alert_1.html_text)

        # 2. Tiklanish hodisasi
        item_2 = NewsItem(
            title="Novza bekatida harakat qayta tiklandi",
            content="Nosozlik to'liq bartaraf etildi.",
            source_name="Kun.uz",
            url="https://kun.uz/n2"
        )
        alert_2 = format_metro_alert(item_2)
        self.assertTrue(alert_2.is_resolution)
        self.assertEqual(alert_2.badge, "🟢 HARAKAT QAYTA TIKLANDI")
        self.assertIn("HARAKAT QAYTA TIKLANDI | MONITORING XABARI", alert_2.html_text)
        self.assertLessEqual(len(alert_2.caption_text), 1024)

    def test_ai_json_parsing_and_formatting_dedup(self):
        from core.ai_analyzer import AIAnalyzer
        from core.formatter import format_metro_alert, parse_published_datetime
        from parsers.telegram_channels import _parse_telegram_html
        from parsers.base import NewsItem
        import json

        # 1. RFC-2822 RSS va ISO sanalarni parse qilish
        self.assertIsNotNone(parse_published_datetime("Mon, 01 Dec 2026 10:00:00 +0500"))
        self.assertIsNotNone(parse_published_datetime("2026-12-01T10:00:00Z"))

        # 2. Telegram parser sarlavha va matnni takrorlamasligi va so'zni uzmasligi
        sample_html = (
            '<div class="tgme_widget_message" data-post="ch/123">'
            '<div class="tgme_widget_message_text">#tezkor<br>'
            'Toshkent metrosida poyezdlar jadvali yangilandi.<br>'
            'Bugundan boshlab Chilonzor yo‘lida oraliq vaqt qisqartirildi. 👉 @testkanal</div>'
            '<a class="tgme_widget_message_date" href="https://t.me/ch/123"><time datetime="2026-12-01T10:00:00+00:00"></time></a>'
            '</div>'
        )
        items = _parse_telegram_html(sample_html, "ch", "Test", 5)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].title, "Toshkent metrosida poyezdlar jadvali yangilandi.")
        self.assertNotIn("#tezkor", items[0].title)

        # 3. AI JSON javobini o'qish va formatlash
        analyzer = AIAnalyzer()
        item = NewsItem(
            title="В метро Ташкента сократили интервалы",
            content="На Чиланзарской линии поезда теперь ходят каждые 2 минуты. Подписывайтесь @ch",
            source_name="Gazeta.uz",
            url="https://gazeta.uz/1",
        )
        raw_ai_json = json.dumps({
            "is_metro": True,
            "confidence": 0.97,
            "category": "NEWS",
            "line": "🔴 Chilonzor yo'li",
            "station": "",
            "topic": "Harakat va oraliq intervallar",
            "is_resolution": False,
            "clean_title": "Toshkent metrosining Chilonzor yo'lida intervallar qisqartirildi",
            "clean_summary": "Chilonzor yo'lida poyezdlar endi har 2 daqiqada qatnaydi.",
            "reason": "Toshkent metrosi harakat jadvali haqida xabar."
        }, ensure_ascii=False)

        ai_res = analyzer._parse_json_response(raw_ai_json, item)
        self.assertTrue(ai_res.is_metro)
        self.assertEqual(ai_res.title, "Toshkent metrosining Chilonzor yo'lida intervallar qisqartirildi")
        alert = format_metro_alert(item, ai_result=ai_res)
        self.assertIn("Toshkent metrosining Chilonzor yo'lida intervallar qisqartirildi", alert.html_text)
        self.assertIn("har 2 daqiqada qatnaydi", alert.html_text)
        self.assertLessEqual(len(alert.caption_text), 1024)

        # 4. AI non-metro rad etishi
        reject_json = json.dumps({
            "is_metro": False,
            "confidence": 0.95,
            "category": "INFO",
            "reason": "Kvartira ijarasi reklamasi"
        })
        rej_res = analyzer._parse_json_response(reject_json, item)
        self.assertFalse(rej_res.is_metro)

    def test_ai_provider_fallback_async(self):
        import asyncio
        from unittest.mock import AsyncMock, patch
        from core.ai_analyzer import AIAnalyzer, AIAnalysisResult
        from parsers.base import NewsItem

        analyzer = AIAnalyzer()
        analyzer.enabled = True
        analyzer.gemini_api_key = "fake-gemini"
        analyzer.openrouter_api_key = "fake-openrouter"

        item = NewsItem(
            title="Chilonzor yo'lida nosozlik",
            content="Novza bekatida poyezd to'xtadi",
            source_name="Daryo",
            url="https://daryo.uz/2"
        )

        with patch.object(analyzer, "_sync_config", return_value=None), \
             patch.object(analyzer, "_call_gemini", new=AsyncMock(side_effect=RuntimeError("Gemini 429"))), \
             patch.object(analyzer, "_call_openrouter", new=AsyncMock(return_value=AIAnalysisResult(
                 is_metro=True, confidence=0.95, title="Toza sarlavha", summary="Toza xulosa"
             ))):
            res = asyncio.run(analyzer.analyze_news(item))
            self.assertTrue(res.is_metro)
            self.assertEqual(res.provider_used, "OpenRouter")
            self.assertEqual(res.title, "Toza sarlavha")

    def test_handlers_import_and_admin_check(self):
        import bot.handlers  # re import xatosi yo'qligini tekshiradi
        from bot.middlewares import is_admin_user
        from config import settings

        self.assertTrue(hasattr(bot.handlers, "re"))
        if settings.admin_id_list:
            self.assertTrue(is_admin_user(settings.admin_id_list[0]))
        self.assertFalse(is_admin_user(999999999999))

    def test_send_metro_alert_is_text_only_with_buttons(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock
        from bot.notifier import send_metro_alert
        from parsers.base import NewsItem

        mock_bot = MagicMock()
        mock_bot.send_message = AsyncMock()
        mock_bot.send_photo = AsyncMock()

        item = NewsItem(
            title="Toshkent metrosida poyezdlar jadvali yangilandi",
            content="Bugundan boshlab Chilonzor yo'lida oraliq vaqt qisqartirildi.",
            source_name="Telegram / @Toshkent_metropoliteni_rasmiy",
            url="https://t.me/Toshkent_metropoliteni_rasmiy/100",
            image_url="https://example.com/photo.jpg",
            tags=["#metro"]
        )
        sent = asyncio.run(send_metro_alert(mock_bot, item, chat_ids=[12345]))
        self.assertEqual(sent, 1)
        mock_bot.send_photo.assert_not_called()
        mock_bot.send_message.assert_awaited_once()
        kwargs = mock_bot.send_message.call_args.kwargs
        self.assertTrue(kwargs["disable_web_page_preview"])
        self.assertIn("METRO YANGILIK / MONITORING XABARI", kwargs["text"])
        btn_texts = [b.text for row in kwargs["reply_markup"].inline_keyboard for b in row]
        self.assertIn("🔗 Asl manbani ochish", btn_texts)
        self.assertIn("🔄 Qayta tekshirish", btn_texts)
        self.assertIn("📊 Tizim holati", btn_texts)

if __name__ == "__main__":
    unittest.main()


