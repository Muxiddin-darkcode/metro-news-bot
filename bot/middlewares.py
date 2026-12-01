from typing import Callable, Dict, Any, Awaitable, Optional
from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery, TelegramObject
from config import settings


def is_admin_user(user_id: Optional[int]) -> bool:
    """Foydalanuvchi tizim administratori ekanligini tekshirish."""
    if not user_id:
        return False
    return int(user_id) in set(settings.admin_id_list)


class AdminOnlyMiddleware(BaseMiddleware):
    """
    Xavfsizlik va guruh filtratsiyasi:
    - Shaxsiy chatda (private): Ommaviy yo'lovchi funksiyalari hamma uchun ochiq,
      admin boshqaruvi esa handlerlarda is_admin_user() bilan himoyalanadi.
    - Guruhda (group/supergroup): Faqat slash buyruqlariga javob beradi,
      oddiy suhbatlarga aralashmaydi.
    """
    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any]
    ) -> Any:
        user = getattr(event, "from_user", None)
        data["is_admin"] = is_admin_user(user.id if user else None)

        if isinstance(event, CallbackQuery):
            return await handler(event, data)

        if isinstance(event, Message):
            chat = event.chat
            if chat and chat.type in ("group", "supergroup"):
                if event.text and event.text.startswith("/"):
                    return await handler(event, data)
                return None
            return await handler(event, data)

        return await handler(event, data)
