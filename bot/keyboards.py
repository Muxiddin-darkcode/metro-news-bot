from typing import List, Dict
from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from config import settings

def get_main_keyboard(is_admin: bool = True) -> ReplyKeyboardMarkup:
    """
    Asosiy Reply klaviatura menyusi (ekranning pastida doimiy turuvchi).
    Adminlar uchun to'liq boshqaruv, oddiy yo'lovchilar uchun ommaviy bo'limlar ko'rsatiladi.
    """
    if is_admin:
        kb = [
            [
                KeyboardButton(text="🔍 Tekshirish", style="success"),
                KeyboardButton(text="📅 Bugungi xabarlar", style="primary")
            ],
            [
                KeyboardButton(text="📰 So'nggi xabarlar", style="primary"),
                KeyboardButton(text="🔎 Qidirish", style="primary")
            ],
            [
                KeyboardButton(text="🗺️ Metro xaritasi", style="primary"),
                KeyboardButton(text="⏰ Ish vaqti va tariflar", style="primary")
            ],
            [
                KeyboardButton(text="🌐 Manbalar", style="primary"),
                KeyboardButton(text="⚙️ Sozlamalar", style="primary")
            ],
            [
                KeyboardButton(text="📊 Tizim holati", style="primary"),
                KeyboardButton(text="❌ Panelni yig'ish", style="danger")
            ]
        ]
    else:
        kb = [
            [
                KeyboardButton(text="📅 Bugungi xabarlar", style="primary"),
                KeyboardButton(text="📰 So'nggi xabarlar", style="primary")
            ],
            [
                KeyboardButton(text="🔎 Qidirish", style="primary"),
                KeyboardButton(text="🗺️ Metro xaritasi", style="primary")
            ],
            [
                KeyboardButton(text="⏰ Ish vaqti va tariflar", style="primary"),
                KeyboardButton(text="📊 Tizim holati", style="primary")
            ],
            [
                KeyboardButton(text="❌ Panelni yig'ish", style="danger")
            ]
        ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def get_cancel_search_keyboard() -> ReplyKeyboardMarkup:
    """Qidiruv rejimida bekor qilish tugmasi."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="◀️ Asosiy menyu", style="danger")]
        ],
        resize_keyboard=True,
        is_persistent=False
    )


def get_metro_map_inline_keyboard() -> InlineKeyboardMarkup:
    """Metro xaritasi va interaktiv marshrut havolalari."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🗺️ Tashmetro Interaktiv Xaritasi",
                    url="https://tashmetro.uz/uz/interactive-map"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📱 Yandex Metro (Toshkent sxemasi)",
                    url="https://yandex.uz/metro/tashkent"
                )
            ]
        ]
    )


def get_metro_info_inline_keyboard() -> InlineKeyboardMarkup:
    """Tariflar va rasmiy portal havolalari."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💳 ATTO Portali",
                    url="https://atto.uz"
                ),
                InlineKeyboardButton(
                    text="🚇 Tashmetro Rasmiy Sayti",
                    url="https://tashmetro.uz"
                )
            ]
        ]
    )


def get_collapsed_keyboard() -> ReplyKeyboardMarkup:
    """
    Yopilgan (yig'ilgan) holatdagi bittagina ixcham tugma.
    Foydalanuvchi klaviaturani butunlay yo'qotmasdan, bitta bosish bilan qayta ochishi mumkin.
    """
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🎛 Panelni ochish", style="success")]
        ],
        resize_keyboard=True,
        is_persistent=False
    )


def get_settings_reply_keyboard(is_paused: bool = False) -> ReplyKeyboardMarkup:
    """Sozlamalar Reply klaviaturasi (qisqa va unikal nomlar bilan)."""
    if is_paused:
        toggle_btn = KeyboardButton(text="▶️ Kuzatuvni yoqish", style="success")
    else:
        toggle_btn = KeyboardButton(text="⏸️ Kuzatuvni to'xtatish", style="danger")

    kb = [
        [
            toggle_btn,
            KeyboardButton(text="🩺 Diagnostika", style="primary")
        ],
        [
            KeyboardButton(text="⏱️ 30s", style="primary"),
            KeyboardButton(text="⏱️ 60s", style="primary"),
            KeyboardButton(text="⏱️ 90s", style="primary"),
            KeyboardButton(text="⏱️ 120s", style="primary")
        ],
        [
            KeyboardButton(text="⏱️ 3 min", style="primary"),
            KeyboardButton(text="⏱️ 5 min", style="primary"),
            KeyboardButton(text="⏱️ 10 min", style="primary")
        ],
        [
            KeyboardButton(text="🏷️ Kalit so'zlar", style="primary"),
            KeyboardButton(text="🧹 Kesh", style="danger")
        ],
        [
            KeyboardButton(text="◀️ Asosiy menyu", style="primary")
        ]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def get_sources_reply_keyboard(tg_count: int = 0, web_count: int = 0) -> ReplyKeyboardMarkup:
    """Manbalar Reply klaviaturasi (qisqa va unikal nomlar bilan)."""
    tg_label = f"📱 Telegram ({tg_count})" if tg_count else "📱 Telegram"
    web_label = f"💻 Saytlar ({web_count})" if web_count else "💻 Saytlar"
    kb = [
        [
            KeyboardButton(text=tg_label, style="primary"),
            KeyboardButton(text=web_label, style="primary")
        ],
        [
            KeyboardButton(text="➕ Kanal", style="success"),
            KeyboardButton(text="➕ Sayt", style="success")
        ],
        [
            KeyboardButton(text="🔍 Manbani tekshirish", style="primary"),
            KeyboardButton(text="◀️ Asosiy menyu", style="primary")
        ]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def get_logs_reply_keyboard() -> ReplyKeyboardMarkup:
    """Loglar Reply klaviaturasi (qisqa nomlar bilan)."""
    kb = [
        [
            KeyboardButton(text="🔄 Loglarni yangilash", style="success"),
            KeyboardButton(text="◀️ Asosiy menyu", style="primary")
        ]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def get_cache_reply_keyboard() -> ReplyKeyboardMarkup:
    """Kesh Reply klaviaturasi (bir qatorga sig'adigan ixcham nomlar bilan)."""
    kb = [
        [
            KeyboardButton(text="🗑️ Postlar keshi", style="danger"),
            KeyboardButton(text="🧠 Dublikat izlari", style="danger")
        ],
        [
            KeyboardButton(text="🧹 Barcha kesh", style="danger"),
            KeyboardButton(text="◀️ Asosiy menyu", style="primary")
        ]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def get_keywords_reply_keyboard() -> ReplyKeyboardMarkup:
    """Kalit so'zlar Reply klaviaturasi (qisqa va unikal nomlar bilan)."""
    kb = [
        [
            KeyboardButton(text="➕ So'z qo'shish", style="success"),
            KeyboardButton(text="🔍 Matnni tekshirish", style="primary")
        ],
        [
            KeyboardButton(text="◀️ Asosiy menyu", style="primary")
        ]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def get_cancel_keyboard() -> ReplyKeyboardMarkup:
    """Bekor qilish Reply klaviaturasi."""
    kb = [
        [
            KeyboardButton(text="❌ Bekor qilish", style="danger")
        ]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, is_persistent=False)


def post_source_url_kb(url: str) -> InlineKeyboardMarkup:
    """
    Xabar ostidagi yagona inline tugma: faqatgina asl manbani ochish uchun.
    Barcha boshqa boshqaruv tugmalari pastki Reply Keyboard menyusida joylashgan.
    """
    clean_url = url.strip() if url else "https://tashmetro.uz"
    if not clean_url.startswith("http"):
        clean_url = f"https://{clean_url}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔗 Asl manbani ochish", url=clean_url)
            ]
        ]
    )
