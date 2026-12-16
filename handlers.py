from __future__ import annotations

import html
import logging
import threading
import time
from typing import Any

import keyboards
from config import Config
from database import Database
from gamma_api import GammaAPI
from models import PresentationRequest, UserSession
from telegram_api import TelegramAPI, TelegramError
from validators import (
    clean_spaces,
    normalize_full_name,
    normalize_grade,
    normalize_subject,
    normalize_topic,
)


class PresentationBot:
    """Telegram UI, navigation and application orchestration."""

    BACK_STATES = {
        "subject": "topic",
        "subject_confirm": "subject",
        "grade": "subject",
        "student_name": "grade",
        "slides": "student_name",
        "custom_slides": "slides",
        "language": "slides",
        "style": "language",
        "title": "style",
        "preview": "title",
        "extra": "preview",
        "confirm": "extra",
    }

    def __init__(
        self,
        config: Config,
        database: Database,
        telegram: TelegramAPI,
        gamma: GammaAPI,
    ):
        self.config = config
        self.database = database
        self.telegram = telegram
        self.gamma = gamma
        self.sessions: dict[int, UserSession] = {}
        self.offset = 0

    def run(self) -> None:
        self.telegram.set_commands()
        logging.info("Bot started")
        while True:
            try:
                updates = self.telegram.call(
                    "getUpdates",
                    offset=self.offset,
                    timeout=30,
                    allowed_updates=["message", "callback_query"],
                )
                for update in updates:
                    self.offset = update["update_id"] + 1
                    self.dispatch(update)
            except KeyboardInterrupt:
                logging.info("Bot stopped")
                return
            except Exception:
                logging.exception("Polling error")
                time.sleep(3)

    def dispatch(self, update: dict[str, Any]) -> None:
        callback = update.get("callback_query")
        message = update.get("message")
        user = (callback or message or {}).get("from")
        if not user:
            return

        user_id = int(user["id"])
        source_message = callback.get("message") if callback else message
        chat_id = int(source_message["chat"]["id"])

        if not self.has_access(user_id):
            if callback:
                self.telegram.answer_callback(callback["id"], "Нет доступа")
            self.telegram.send(
                chat_id,
                "🔒 <b>Доступ пока не открыт</b>\n\n"
                "Передайте администратору ваш Telegram ID:\n"
                f"<code>{user_id}</code>",
            )
            return

        if callback:
            self.telegram.answer_callback(callback["id"])
            self.handle_callback(user_id, chat_id, callback["data"])
        elif message and message.get("text"):
            self.handle_message(user_id, chat_id, message["text"].strip())

    def has_access(self, user_id: int) -> bool:
        if (
            user_id in self.config.admin_ids
            or user_id in self.config.allowed_user_ids
            or self.database.is_allowed(user_id)
        ):
            return True
        for group_id in self.config.allowed_group_ids:
            try:
                member = self.telegram.call(
                    "getChatMember",
                    chat_id=group_id,
                    user_id=user_id,
                )
                if member.get("status") not in {"left", "kicked"}:
                    return True
            except TelegramError:
                logging.exception("Could not check membership in group %s", group_id)
        return False

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.config.admin_ids

    def show_main_menu(self, user_id: int, chat_id: int, *, welcome: bool = False) -> None:
        self.sessions.pop(user_id, None)
        heading = "👋 <b>Привет!</b>\n\n" if welcome else "🏠 <b>Главное меню</b>\n\n"
        self.telegram.send(
            chat_id,
            heading
            + "Я помогу собрать школьную презентацию и пришлю готовый PDF.\n\n"
              "Выберите действие кнопкой ниже 👇",
            reply_markup=keyboards.main_menu(self.is_admin(user_id)),
        )

    def start_wizard(self, user_id: int, chat_id: int) -> None:
        self.sessions[user_id] = UserSession()
        self.prompt_state(user_id, chat_id)

    def handle_message(self, user_id: int, chat_id: int, text: str) -> None:
        if text.startswith("/"):
            self.handle_command(user_id, chat_id, text)
            return

        menu_actions = {
            keyboards.CREATE: lambda: self.start_wizard(user_id, chat_id),
            keyboards.HISTORY: lambda: self.send_history(user_id, chat_id),
            keyboards.LIMIT: lambda: self.send_limit(user_id, chat_id),
            keyboards.HELP: lambda: self.send_help(user_id, chat_id),
            keyboards.ADMIN: lambda: self.show_admin_panel(user_id, chat_id),
            keyboards.CANCEL: lambda: self.cancel_wizard(user_id, chat_id),
            keyboards.BACK: lambda: self.go_back(user_id, chat_id),
        }
        action = menu_actions.get(text)
        if action:
            action()
            return

        session = self.sessions.get(user_id)
        if not session:
            self.show_main_menu(user_id, chat_id)
            return

        request = session.request
        if session.state == "topic":
            value = normalize_topic(text)
            if not value or len(value) > 300:
                self.send_validation_error(chat_id, "Введите тему длиной до 300 символов.", False)
                return
            request.topic = value
            session.state = "subject"
            self.prompt_state(user_id, chat_id)
            return

        if session.state == "subject":
            value = clean_spaces(text)
            if not value or len(value) > 100:
                self.send_validation_error(chat_id, "Введите предмет длиной до 100 символов.")
                return
            result = normalize_subject(value)
            request.subject = result.value
            if result.needs_confirmation:
                session.state = "subject_confirm"
                self.telegram.send(
                    chat_id,
                    "🔎 Похоже, в названии предмета есть опечатка.\n\n"
                    f"Вы имели в виду <b>{html.escape(result.value)}</b>?",
                    keyboards.subject_suggestion(result.value),
                )
            else:
                session.state = "grade"
                self.prompt_state(user_id, chat_id)
            return

        if session.state == "grade":
            value, error = normalize_grade(text)
            if error:
                self.send_validation_error(chat_id, error)
                return
            request.grade = value or ""
            session.state = "student_name"
            self.prompt_state(user_id, chat_id)
            return

        if session.state == "student_name":
            value, error = normalize_full_name(text)
            if error:
                self.send_validation_error(chat_id, error)
                return
            request.student_name = value or ""
            session.state = "slides"
            self.prompt_state(user_id, chat_id)
            return

        if session.state == "custom_slides":
            if not text.isdigit() or not 2 <= int(text) <= 10:
                self.telegram.send(
                    chat_id,
                    "⚠️ Введите целое число от 2 до 10.",
                    reply_markup=keyboards.wizard_controls(),
                )
                return
            request.slides = int(text)
            session.state = "language"
            self.prompt_state(user_id, chat_id)
            return

        if session.state == "extra":
            request.extra = text[:1000]
            self.show_summary(user_id, chat_id, session)

    def send_validation_error(
        self,
        chat_id: int,
        message: str,
        can_go_back: bool = True,
    ) -> None:
        self.telegram.send(
            chat_id,
            f"⚠️ {html.escape(message)}",
            reply_markup=keyboards.wizard_controls(can_go_back),
        )

    def handle_command(self, user_id: int, chat_id: int, text: str) -> None:
        command, *args = text.split(maxsplit=1)
        command = command.split("@", 1)[0].lower()
        if command == "/start":
            self.show_main_menu(user_id, chat_id, welcome=True)
        elif command == "/create":
            self.start_wizard(user_id, chat_id)
        elif command == "/cancel":
            self.cancel_wizard(user_id, chat_id)
        elif command == "/history":
            self.send_history(user_id, chat_id)
        elif command == "/help":
            self.send_help(user_id, chat_id)
        elif command == "/id":
            self.telegram.send(
                chat_id,
                f"👤 Ваш ID: <code>{user_id}</code>\n"
                f"💬 ID чата: <code>{chat_id}</code>",
                reply_markup=keyboards.main_menu(self.is_admin(user_id)),
            )
        elif command in {"/admin", "/allow", "/deny", "/balance"}:
            self.handle_admin_command(
                user_id,
                chat_id,
                command,
                args[0] if args else "",
            )
        else:
            self.send_help(user_id, chat_id)

    def prompt_state(self, user_id: int, chat_id: int) -> None:
        session = self.sessions[user_id]
        state = session.state
        if state == "topic":
            self.telegram.send(
                chat_id,
                "✨ <b>Новая презентация</b>\n\n"
                "<b>Шаг 1 из 9</b> · Тема\n"
                "Напишите тему презентации.\n\n"
                "Например: <i>Порты Тихоокеанского бассейна России</i>",
                reply_markup=keyboards.wizard_controls(False),
            )
        elif state == "subject":
            self.telegram.send(
                chat_id,
                "<b>Шаг 2 из 9</b> · Предмет\n"
                "Напишите школьный предмет.\n\n"
                "Например: <i>География</i>",
                reply_markup=keyboards.wizard_controls(),
            )
        elif state == "grade":
            self.telegram.send(
                chat_id,
                "<b>Шаг 3 из 9</b> · Класс\n"
                "Укажите класс.\n\nНапример: <i>9А</i>",
                reply_markup=keyboards.wizard_controls(),
            )
        elif state == "student_name":
            self.telegram.send(
                chat_id,
                "<b>Шаг 4 из 9</b> · Автор\n"
                "Введите имя и фамилию ученика.",
                reply_markup=keyboards.wizard_controls(),
            )
        elif state == "slides":
            self.telegram.send(
                chat_id,
                "<b>Шаг 5 из 9</b> · Количество слайдов\n"
                "Титульный входит в общее число. Максимум — 10.",
                keyboards.slides(),
            )
        elif state == "custom_slides":
            self.telegram.send(
                chat_id,
                "<b>Шаг 5 из 9</b> · Своё количество\n"
                "Введите число от 2 до 10.",
                reply_markup=keyboards.wizard_controls(),
            )
        elif state == "language":
            self.telegram.send(
                chat_id,
                "<b>Шаг 6 из 9</b> · Язык\nВыберите язык презентации.",
                keyboards.languages(),
            )
        elif state == "style":
            self.telegram.send(
                chat_id,
                "<b>Шаг 7 из 9</b> · Оформление\nВыберите визуальный стиль.",
                keyboards.styles(),
            )
        elif state == "title":
            self.telegram.send(
                chat_id,
                "<b>Шаг 8 из 9</b> · Титульный слайд\n"
                "Добавить отдельный титульный слайд?",
                keyboards.title_slide(),
            )
        elif state == "preview":
            self.telegram.send(
                chat_id,
                "<b>Шаг 9 из 9</b> · План\n"
                "Хотите посмотреть предварительную структуру?",
                keyboards.preview(),
            )
        elif state == "extra":
            self.telegram.send(
                chat_id,
                "✏️ <b>Последние пожелания</b>\n\n"
                "Напишите, что нужно учесть, или нажмите «Всё устраивает».\n"
                "Например: <i>добавить больше карт и меньше текста</i>",
                keyboards.extra(),
            )

    def go_back(self, user_id: int, chat_id: int) -> None:
        session = self.sessions.get(user_id)
        if not session:
            self.show_main_menu(user_id, chat_id)
            return
        previous = self.BACK_STATES.get(session.state)
        if previous is None:
            self.cancel_wizard(user_id, chat_id)
            return
        session.state = previous
        self.prompt_state(user_id, chat_id)

    def cancel_wizard(self, user_id: int, chat_id: int) -> None:
        self.sessions.pop(user_id, None)
        self.telegram.send(
            chat_id,
            "❌ Создание презентации отменено.",
            reply_markup=keyboards.main_menu(self.is_admin(user_id)),
        )

    def send_history(self, user_id: int, chat_id: int) -> None:
        rows = self.database.history(user_id)
        if not rows:
            text = "📚 <b>Мои презентации</b>\n\nЗдесь пока пусто. Создадим первую?"
        else:
            icons = {"completed": "✅", "failed": "❌", "processing": "⏳"}
            lines = ["📚 <b>Последние презентации</b>", ""]
            for row in rows:
                icon = icons.get(row["status"], "•")
                cost = (
                    f' · 💎 {row["credits_used"]}'
                    if row["credits_used"] is not None else ""
                )
                lines.append(
                    f'{icon} {html.escape(row["topic"])} · {row["slides"]} сл.{cost}'
                )
            text = "\n".join(lines)
        self.telegram.send(
            chat_id,
            text,
            reply_markup=keyboards.main_menu(self.is_admin(user_id)),
        )

    def send_limit(self, user_id: int, chat_id: int) -> None:
        used = self.database.usage(user_id)
        remaining = max(0, self.config.daily_limit - used)
        self.telegram.send(
            chat_id,
            "📊 <b>Дневной лимит</b>\n\n"
            f"Использовано сегодня: <b>{used} из {self.config.daily_limit}</b>\n"
            f"Осталось: <b>{remaining}</b>",
            reply_markup=keyboards.main_menu(self.is_admin(user_id)),
        )

    def send_help(self, user_id: int, chat_id: int) -> None:
        self.telegram.send(
            chat_id,
            "ℹ️ <b>Как это работает</b>\n\n"
            "1. Нажмите «Создать презентацию».\n"
            "2. Ответьте на несколько вопросов.\n"
            "3. Проверьте параметры и запустите создание.\n"
            "4. Бот пришлёт готовый PDF.\n\n"
            f"Доступно: <b>{self.config.daily_limit} презентации в сутки</b>.\n"
            "Максимум: <b>10 слайдов</b>.\n\n"
            "Экономичный режим Gamma включён. Брендинг в PDF зависит от тарифа Gamma.",
            reply_markup=keyboards.main_menu(self.is_admin(user_id)),
        )

    def show_admin_panel(self, user_id: int, chat_id: int) -> None:
        if not self.is_admin(user_id):
            self.telegram.send(chat_id, "Эта кнопка доступна только администратору.")
            return
        self.telegram.send(
            chat_id,
            "⚙️ <b>Админ-панель</b>\n\nВыберите действие:",
            keyboards.admin_panel(),
        )

    def handle_admin_callback(self, user_id: int, chat_id: int, value: str) -> None:
        if not self.is_admin(user_id):
            return
        if value == "history":
            rows = self.database.history(None, 8)
            lines = ["📋 <b>Последние заявки</b>", ""]
            lines.extend(
                f'#{row["id"]} · <code>{row["telegram_id"]}</code> · '
                f'{html.escape(row["topic"])} · {row["status"]}'
                for row in rows
            )
            self.telegram.send(chat_id, "\n".join(lines) if rows else "Заявок пока нет.")
        elif value == "balance":
            try:
                credits = self.gamma.account().get("creditsRemaining", "неизвестно")
                self.telegram.send(chat_id, f"💎 Кредиты Gamma: <b>{credits}</b>")
            except Exception as error:
                self.telegram.send(chat_id, f"❌ Не удалось проверить баланс:\n{html.escape(str(error))}")
        elif value == "access":
            self.telegram.send(
                chat_id,
                "➕ <b>Управление доступом</b>\n\n"
                "Открыть доступ:\n<code>/allow TELEGRAM_ID</code>\n\n"
                "Закрыть доступ:\n<code>/deny TELEGRAM_ID</code>",
            )

    def handle_admin_command(
        self, user_id: int, chat_id: int, command: str, argument: str
    ) -> None:
        if not self.is_admin(user_id):
            self.telegram.send(chat_id, "Команда доступна только администратору.")
            return
        if command == "/admin":
            self.show_admin_panel(user_id, chat_id)
            return
        if command == "/balance":
            self.handle_admin_callback(user_id, chat_id, "balance")
            return
        try:
            target_id = int(argument.strip())
        except ValueError:
            self.telegram.send(chat_id, f"Использование: <code>{command} TELEGRAM_ID</code>")
            return
        if command == "/allow":
            self.database.allow(target_id, user_id)
            self.telegram.send(chat_id, f"✅ Доступ открыт: <code>{target_id}</code>")
        else:
            removed = self.database.deny(target_id)
            result = "✅ Доступ закрыт" if removed else "ℹ️ ID не найден"
            self.telegram.send(chat_id, f"{result}: <code>{target_id}</code>")

    def handle_callback(self, user_id: int, chat_id: int, data: str) -> None:
        action, value = data.split(":", 1)
        if action == "nav":
            if value == "back":
                self.go_back(user_id, chat_id)
            else:
                self.cancel_wizard(user_id, chat_id)
            return
        if action == "admin":
            self.handle_admin_callback(user_id, chat_id, value)
            return

        session = self.sessions.get(user_id)
        if not session:
            self.telegram.send(chat_id, "Эта кнопка устарела. Начните заново из главного меню.")
            return
        request = session.request
        expected = {
            "subject": {"subject_confirm"},
            "slides": {"slides"},
            "lang": {"language"},
            "style": {"style"},
            "title": {"title"},
            "preview": {"preview"},
            "extra": {"extra"},
            "confirm": {"confirm"},
        }
        if action not in expected or session.state not in expected[action]:
            self.telegram.send(chat_id, "Эта кнопка уже неактуальна. Используйте последний вопрос.")
            return

        if action == "subject":
            session.state = "grade" if value == "accept" else "subject"
            self.prompt_state(user_id, chat_id)
        elif action == "slides":
            if value == "custom":
                session.state = "custom_slides"
            else:
                request.slides = int(value)
                session.state = "language"
            self.prompt_state(user_id, chat_id)
        elif action == "lang":
            request.language = value
            session.state = "style"
            self.prompt_state(user_id, chat_id)
        elif action == "style":
            request.style = value
            session.state = "title"
            self.prompt_state(user_id, chat_id)
        elif action == "title":
            request.has_title = value == "yes"
            session.state = "preview"
            self.prompt_state(user_id, chat_id)
        elif action == "preview":
            if value == "yes":
                self.telegram.send(
                    chat_id,
                    "👀 <b>Предварительный план</b>\n\n"
                    f"{html.escape(request.outline())}",
                )
            session.state = "extra"
            self.prompt_state(user_id, chat_id)
        elif action == "extra":
            request.extra = ""
            self.show_summary(user_id, chat_id, session)
        elif action == "confirm":
            if value == "restart":
                self.start_wizard(user_id, chat_id)
            else:
                self.start_generation(user_id, chat_id, session)

    def show_summary(self, user_id: int, chat_id: int, session: UserSession) -> None:
        request = session.request
        session.state = "confirm"
        self.telegram.send(
            chat_id,
            "🧾 <b>Проверьте заявку</b>\n\n"
            f"📌 <b>Тема:</b> {html.escape(request.topic)}\n"
            f"📚 <b>Предмет:</b> {html.escape(request.subject)}\n"
            f"🎓 <b>Класс:</b> {html.escape(request.grade)}\n"
            f"👤 <b>Автор:</b> {html.escape(request.student_name)}\n"
            f"📄 <b>Слайдов:</b> {request.slides}\n"
            f"🌐 <b>Язык:</b> {request.LANGUAGE_NAMES[request.language]}\n"
            f"🎨 <b>Стиль:</b> {request.STYLE_NAMES[request.style]}\n"
            f"🏷 <b>Титульный:</b> {'да' if request.has_title else 'нет'}\n\n"
            f"📊 Сегодня: {self.database.usage(user_id)}/{self.config.daily_limit}",
            keyboards.confirm(),
        )

    def start_generation(self, user_id: int, chat_id: int, session: UserSession) -> None:
        request = session.request
        row_id = self.database.reserve(user_id, request, self.config.daily_limit)
        if row_id is None:
            self.telegram.send(
                chat_id,
                "⛔ <b>Дневной лимит исчерпан</b>\n\nПопробуйте снова завтра.",
                reply_markup=keyboards.main_menu(self.is_admin(user_id)),
            )
            return
        self.sessions.pop(user_id, None)
        status = self.telegram.send(
            chat_id,
            "⏳ <b>Создаю презентацию…</b>\n\n"
            "Gamma подбирает структуру, текст и оформление. Обычно это занимает несколько минут.",
            reply_markup=keyboards.main_menu(self.is_admin(user_id)),
        )
        threading.Thread(
            target=self.generate_worker,
            args=(user_id, chat_id, status["message_id"], row_id, request),
            daemon=True,
        ).start()

    def generate_worker(
        self,
        user_id: int,
        chat_id: int,
        message_id: int,
        row_id: int,
        request: PresentationRequest,
    ) -> None:
        try:
            pdf, gamma_url, credits, credits_used = self.gamma.generate(
                request,
                lambda generation_id: self.database.set_gamma_id(row_id, generation_id),
            )
            self.telegram.send_pdf(
                chat_id,
                pdf,
                f"✅ Готово: «{html.escape(request.topic)}»",
            )
            self.database.finish(row_id, gamma_url, credits_used)
            suffix = ""
            if self.is_admin(user_id):
                if credits_used is not None:
                    suffix += f"\nСписано кредитов Gamma: {credits_used}."
                if credits is not None:
                    suffix += f"\nОсталось кредитов Gamma: {credits}."
            self.update_status(
                user_id,
                chat_id,
                message_id,
                "✅ <b>Презентация готова!</b>\nPDF отправлен следующим сообщением." + suffix,
            )
        except Exception as error:
            logging.exception("Generation failed")
            self.database.fail(row_id, str(error))
            self.update_status(
                user_id,
                chat_id,
                message_id,
                "❌ <b>Не удалось создать презентацию</b>\n\n"
                "Попытка не засчитана в дневной лимит.\n"
                f"Причина: {html.escape(str(error))}",
            )

    def update_status(
        self,
        user_id: int,
        chat_id: int,
        message_id: int,
        text: str,
    ) -> None:
        """Edit the progress message, or send a new one if Telegram rejects editing."""
        try:
            self.telegram.edit(chat_id, message_id, text)
        except TelegramError as error:
            logging.warning("Could not edit status message: %s", error)
            try:
                self.telegram.send(
                    chat_id,
                    text,
                    reply_markup=keyboards.main_menu(self.is_admin(user_id)),
                )
            except TelegramError:
                logging.exception("Could not deliver status message")
