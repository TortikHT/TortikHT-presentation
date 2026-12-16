from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class PresentationRequest:
    topic: str = ""
    subject: str = ""
    grade: str = ""
    student_name: str = ""
    slides: int = 6
    language: str = "ru"
    style: str = "auto"
    has_title: bool = True
    extra: str = ""

    LANGUAGE_NAMES = {"ru": "Русский", "en": "English"}
    STYLE_NAMES = {
        "auto": "Автоматически по теме",
        "modern": "Современный школьный",
        "historical": "Исторический",
        "minimal": "Минималистичный",
    }
    STYLE_PROMPTS = {
        "auto": "Choose a polished visual language that clearly matches the school topic.",
        "modern": (
            "Use a modern navy-blue photo-led school design: clean sans-serif type, large headings, "
            "split layouts, alternating light and dark cards, and relevant full-bleed photos."
        ),
        "historical": (
            "Use a historical heritage design: burgundy, warm ivory and muted gold, restrained "
            "traditional ornaments, serif headings, and sepia archival-style imagery."
        ),
        "minimal": (
            "Use a minimalist academic design with generous whitespace, neutral colors, high contrast, "
            "and one strong visual idea per card. Keep the composition balanced; whitespace must be "
            "intentional and must not look like missing content."
        ),
    }

    def outline(self) -> str:
        sections = {
            "ru": [
                "Введение и актуальность", "Определение и общая информация", "Ключевые факты",
                "Основные особенности или этапы", "Примеры", "Значение и влияние",
                "Интересные факты", "Вывод", "Источники",
            ],
            "en": [
                "Introduction and relevance", "Definition and background", "Key facts",
                "Main features or stages", "Examples", "Importance and impact",
                "Interesting facts", "Conclusion", "Sources",
            ],
        }[self.language][: self.slides - int(self.has_title)]
        if sections:
            sections[-1] = "Вывод и источники" if self.language == "ru" else "Conclusion and sources"
        title = []
        if self.has_title:
            title = [f"Титульный: «{self.topic}»" if self.language == "ru" else f'Title: "{self.topic}"']
        return "\n".join(f"{number}. {item}" for number, item in enumerate(title + sections, 1))

    def gamma_prompt(self) -> str:
        language = "Russian" if self.language == "ru" else "English"
        title_rule = (
            "The first card must be a title slide with the student's full name, class and subject."
            if self.has_title else "Do not create a separate title card."
        )
        extra_rule = f" Additional requirements: {self.extra}" if self.extra else ""
        return (
            f'Create a school presentation in {language} about "{self.topic}". '
            f"Subject: {self.subject}. Class: {self.grade}. Student: {self.student_name}. "
            f"Create exactly {self.slides} cards in total. {title_rule} {self.STYLE_PROMPTS[self.style]} "
            "Use 16:9 format and brief age-appropriate text. Prefer free stock photos or simple "
            "built-in graphics; do not generate AI images or video. Use readable headings. "
            "Do not fabricate facts or quotations. Finish with a conclusion and readable sources."
            f"{extra_rule}"
        )


@dataclass(slots=True)
class UserSession:
    state: str = "topic"
    request: PresentationRequest = field(default_factory=PresentationRequest)

