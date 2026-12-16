from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any

from keyboards import InlineKeyboard, ReplyMarkup


class TelegramError(RuntimeError):
    pass


class TelegramAPI:
    """Small Telegram Bot API client built only on the Python standard library."""

    def __init__(self, token: str):
        self.base_url = f"https://api.telegram.org/bot{token}/"

    def call(self, method: str, **params: Any) -> Any:
        values = {
            key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
            for key, value in params.items()
        }
        request = urllib.request.Request(
            self.base_url + method,
            data=urllib.parse.urlencode(values).encode("utf-8"),
            headers={"User-Agent": "SchoolPresentationBot/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", errors="replace")
            try:
                description = json.loads(raw).get("description") or raw
            except json.JSONDecodeError:
                description = raw or str(error)
            raise TelegramError(
                f"Telegram HTTP {error.code}: {description}"
            ) from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise TelegramError(f"Telegram network error: {error}") from error
        if not result.get("ok"):
            raise TelegramError(result.get("description", "Telegram API error"))
        return result["result"]

    @staticmethod
    def inline_markup(rows: InlineKeyboard) -> dict[str, Any]:
        return {
            "inline_keyboard": [
                [{"text": text, "callback_data": data} for text, data in row]
                for row in rows
            ]
        }

    def send(
        self,
        chat_id: int,
        text: str,
        inline_keyboard: InlineKeyboard | None = None,
        *,
        reply_markup: ReplyMarkup | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
        }
        if inline_keyboard and reply_markup:
            raise ValueError("Use either inline_keyboard or reply_markup, not both")
        if inline_keyboard:
            params["reply_markup"] = self.inline_markup(inline_keyboard)
        elif reply_markup:
            params["reply_markup"] = reply_markup
        return self.call("sendMessage", **params)

    def set_commands(self) -> None:
        self.call("setMyCommands", commands=[
            {"command": "start", "description": "Главное меню"},
            {"command": "create", "description": "Создать презентацию"},
            {"command": "history", "description": "Мои презентации"},
            {"command": "help", "description": "Помощь"},
            {"command": "cancel", "description": "Отменить заполнение"},
        ])

    def edit(self, chat_id: int, message_id: int, text: str) -> None:
        self.call(
            "editMessageText",
            chat_id=chat_id,
            message_id=message_id,
            text=text,
            parse_mode="HTML",
        )

    def answer_callback(self, callback_id: str, text: str = "") -> None:
        self.call("answerCallbackQuery", callback_query_id=callback_id, text=text)

    def send_pdf(self, chat_id: int, pdf: bytes, caption: str) -> None:
        boundary = "----SchoolBot" + uuid.uuid4().hex
        parts: list[bytes] = []

        def append_field(name: str, value: str) -> None:
            parts.extend([
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode("utf-8"),
                b"\r\n",
            ])

        append_field("chat_id", str(chat_id))
        append_field("caption", caption)
        append_field("parse_mode", "HTML")
        parts.extend([
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="document"; filename="presentation.pdf"\r\n',
            b"Content-Type: application/pdf\r\n\r\n",
            pdf,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ])
        request = urllib.request.Request(
            self.base_url + "sendDocument",
            data=b"".join(parts),
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": "SchoolPresentationBot/1.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8", errors="replace")
            try:
                description = json.loads(raw).get("description") or raw
            except json.JSONDecodeError:
                description = raw or str(error)
            raise TelegramError(
                f"Telegram HTTP {error.code}: {description}"
            ) from error
        except urllib.error.URLError as error:
            raise TelegramError(f"Could not send PDF: {error}") from error
        if not result.get("ok"):
            raise TelegramError(result.get("description", "Could not send PDF"))

