from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import get_close_matches


SCHOOL_SUBJECTS = (
    "Алгебра", "Английский язык", "Астрономия", "Биология", "География",
    "Геометрия", "Информатика", "История", "Литература", "Математика",
    "Музыка", "Немецкий язык", "Обществознание", "ОБЖ", "Окружающий мир",
    "Осетинский язык", "Родной язык", "Русский язык", "Технология", "Физика",
    "Физическая культура", "Французский язык", "Химия", "Черчение", "Экология",
)

SUBJECT_BY_CASEFOLD = {subject.casefold(): subject for subject in SCHOOL_SUBJECTS}


@dataclass(frozen=True, slots=True)
class SubjectResult:
    value: str
    needs_confirmation: bool = False


def clean_spaces(value: str) -> str:
    return " ".join(value.strip().split())


def normalize_topic(value: str) -> str:
    value = clean_spaces(value)
    return value[:1].upper() + value[1:] if value else value


def normalize_subject(value: str) -> SubjectResult:
    value = clean_spaces(value)
    folded = value.casefold()
    exact = SUBJECT_BY_CASEFOLD.get(folded)
    if exact:
        return SubjectResult(exact)

    match = get_close_matches(folded, SUBJECT_BY_CASEFOLD, n=1, cutoff=0.72)
    if match:
        return SubjectResult(SUBJECT_BY_CASEFOLD[match[0]], needs_confirmation=True)

    normalized = value[:1].upper() + value[1:].lower() if value else value
    return SubjectResult(normalized)


def normalize_grade(value: str) -> tuple[str | None, str | None]:
    value = clean_spaces(value).replace("-", "")
    match = re.fullmatch(
        r"(1[01]|[1-9])\s*([A-Za-zА-Яа-яЁё])?\s*(?:класс)?",
        value,
        flags=re.IGNORECASE,
    )
    if not match:
        return None, "Укажите класс в формате 9А, 9 А или 9 класс."

    number, letter = match.groups()
    if not letter:
        return number, None

    latin_to_cyrillic = {
        "A": "А", "B": "Б", "V": "В", "G": "Г", "D": "Д",
        "E": "Е", "K": "К", "M": "М",
    }
    upper = letter.upper()
    upper = latin_to_cyrillic.get(upper, upper)
    return f"{number}{upper}", None


def normalize_full_name(value: str) -> tuple[str | None, str | None]:
    value = clean_spaces(value).replace("’", "'")
    words = value.split()
    if not 2 <= len(words) <= 4:
        return None, "Введите имя и фамилию, например: Иван Иванов."
    if any(not all(char.isalpha() or char in "-'" for char in word) for word in words):
        return None, "Имя и фамилия могут содержать только буквы, дефис и апостроф."
    return " ".join(word.title() for word in words), None
