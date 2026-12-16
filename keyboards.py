from __future__ import annotations

from typing import Any, TypeAlias


Button: TypeAlias = tuple[str, str]
InlineKeyboard: TypeAlias = list[list[Button]]
ReplyMarkup: TypeAlias = dict[str, Any]

CREATE = "✨ Создать презентацию"
HISTORY = "📚 Мои презентации"
LIMIT = "📊 Мой лимит"
HELP = "ℹ️ Помощь"
ADMIN = "⚙️ Админ-панель"
BACK = "⬅️ Назад"
CANCEL = "❌ Отмена"


def main_menu(is_admin: bool = False) -> ReplyMarkup:
    rows = [
        [{"text": CREATE}],
        [{"text": HISTORY}, {"text": LIMIT}],
        [{"text": HELP}],
    ]
    if is_admin:
        rows.append([{"text": ADMIN}])
    return {
        "keyboard": rows,
        "resize_keyboard": True,
        "is_persistent": True,
        "input_field_placeholder": "Выберите действие",
    }


def wizard_controls(can_go_back: bool = True) -> ReplyMarkup:
    row = []
    if can_go_back:
        row.append({"text": BACK})
    row.append({"text": CANCEL})
    return {
        "keyboard": [row],
        "resize_keyboard": True,
        "is_persistent": True,
        "input_field_placeholder": "Введите ответ",
    }


def navigation() -> list[Button]:
    return [("⬅️ Назад", "nav:back"), ("❌ Отмена", "nav:cancel")]


def slides() -> InlineKeyboard:
    return [
        [("⭐ 6 (рекомендуется)", "slides:6")],
        [("5", "slides:5"), ("7", "slides:7"), ("10", "slides:10")],
        [("✏️ Ввести своё число", "slides:custom")],
        navigation(),
    ]


def languages() -> InlineKeyboard:
    return [
        [("🇷🇺 Русский", "lang:ru"), ("🇬🇧 English", "lang:en")],
        navigation(),
    ]


def subject_suggestion(subject: str) -> InlineKeyboard:
    return [
        [(f"✅ Да, {subject}", "subject:accept")],
        [("✏️ Ввести предмет заново", "subject:retry")],
        navigation(),
    ]


def styles() -> InlineKeyboard:
    return [
        [("✨ Автоматически", "style:auto")],
        [("🌃 Современный", "style:modern"), ("🏛 Исторический", "style:historical")],
        [("◻️ Минималистичный", "style:minimal")],
        navigation(),
    ]


def title_slide() -> InlineKeyboard:
    return [
        [("✅ Да", "title:yes"), ("Без титульного", "title:no")],
        navigation(),
    ]


def preview() -> InlineKeyboard:
    return [
        [("👀 Показать план", "preview:yes")],
        [("⏩ Продолжить без плана", "preview:no")],
        navigation(),
    ]


def extra() -> InlineKeyboard:
    return [
        [("✅ Всё устраивает", "extra:none")],
        navigation(),
    ]


def confirm() -> InlineKeyboard:
    return [
        [("🚀 Создать PDF", "confirm:create")],
        [("🔄 Заполнить заново", "confirm:restart")],
        [("❌ Отмена", "nav:cancel")],
    ]


def admin_panel() -> InlineKeyboard:
    return [
        [("📋 Последние заявки", "admin:history")],
        [("💎 Баланс Gamma", "admin:balance")],
        [("➕ Как открыть доступ", "admin:access")],
    ]
