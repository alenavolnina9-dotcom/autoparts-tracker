from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app

from .constants import STATUS_LABELS

MOSCOW_FALLBACK = timezone(timedelta(hours=3))


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def utc_now_iso() -> str:
    return utc_now().astimezone(timezone.utc).replace(tzinfo=None).isoformat()


def parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def local_timezone() -> ZoneInfo | timezone:
    try:
        return ZoneInfo(current_app.config.get("APP_TIMEZONE", "Europe/Moscow"))
    except (ZoneInfoNotFoundError, ValueError):
        return MOSCOW_FALLBACK


def to_local(value: str | datetime | None) -> datetime | None:
    if isinstance(value, str):
        value = parse_utc(value)
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(local_timezone())


def format_datetime_ru(value: str | None, fmt: str = "%d.%m.%Y, %H:%M") -> str:
    local = to_local(value)
    return local.strftime(fmt) if local else "—"


def format_date_ru(value: str | None) -> str:
    if not value:
        return "—"
    try:
        return date.fromisoformat(value).strftime("%d.%m.%Y")
    except ValueError:
        return value


RU_MONTHS_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]
RU_MONTHS_NOMINATIVE = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]
RU_WEEKDAYS = [
    "понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье",
]


def human_date_ru(value: str | None = None) -> str:
    local = to_local(value) if value else utc_now().astimezone(local_timezone())
    if not local:
        return "—"
    return f"{local.day} {RU_MONTHS_GENITIVE[local.month - 1]}, {RU_WEEKDAYS[local.weekday()]}"


def greeting_ru(value: str | None = None) -> str:
    local = to_local(value) if value else utc_now().astimezone(local_timezone())
    hour = local.hour if local else 12
    if 5 <= hour < 12:
        return "Доброе утро"
    if 12 <= hour < 18:
        return "Добрый день"
    return "Добрый вечер"


def format_date_input(value: str | None) -> str:
    if not value:
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def format_datetime_local_input(value: str | None) -> str:
    local = to_local(value)
    return local.strftime("%Y-%m-%dT%H:%M") if local else ""


def relative_time_ru(value: str | None) -> str:
    parsed = parse_utc(value)
    if not parsed:
        return "—"
    seconds = int((utc_now() - parsed).total_seconds())
    if seconds < 0:
        seconds = 0
    if seconds < 60:
        return "только что"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} {plural_ru(minutes, 'минуту', 'минуты', 'минут')} назад"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} {plural_ru(hours, 'час', 'часа', 'часов')} назад"
    days = hours // 24
    if days < 7:
        return f"{days} {plural_ru(days, 'день', 'дня', 'дней')} назад"
    return format_datetime_ru(value, "%d.%m.%Y")


def local_day_bounds_utc(offset_days: int = 0) -> tuple[str, str]:
    tz = local_timezone()
    local_today = utc_now().astimezone(tz).date() + timedelta(days=offset_days)
    start_local = datetime.combine(local_today, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
    end_utc = end_local.astimezone(timezone.utc).replace(tzinfo=None).isoformat()
    return start_utc, end_utc


def local_week_start_utc() -> str:
    tz = local_timezone()
    now_local = utc_now().astimezone(tz)
    monday = now_local.date() - timedelta(days=now_local.weekday())
    start_local = datetime.combine(monday, time.min, tzinfo=tz)
    return start_local.astimezone(timezone.utc).replace(tzinfo=None).isoformat()


def local_date_bounds_utc(
    start_date: str | date | None, end_date: str | date | None
) -> tuple[str | None, str | None]:
    """Границы выбранных локальных дат (включительно) в UTC ISO."""

    def parse(value: str | date | None) -> date | None:
        if isinstance(value, date):
            return value
        if not value:
            return None
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            return None

    tz = local_timezone()
    start = parse(start_date)
    end = parse(end_date)
    start_utc = None
    end_utc = None
    if start:
        start_utc = (
            datetime.combine(start, time.min, tzinfo=tz)
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
            .isoformat()
        )
    if end:
        end_utc = (
            datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz)
            .astimezone(timezone.utc)
            .replace(tzinfo=None)
            .isoformat()
        )
    return start_utc, end_utc


def month_name_ru(month: int) -> str:
    if 1 <= month <= 12:
        return RU_MONTHS_NOMINATIVE[month - 1]
    return ""


def hours_ago_iso(hours: float) -> str:
    return (utc_now() - timedelta(hours=hours)).replace(tzinfo=None).isoformat()


def normalize_phone(raw: str) -> str:
    value = (raw or "").strip()
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    if not (10 <= len(digits) <= 15):
        raise ValueError("Введите корректный номер телефона")
    return "+" + digits


def format_phone(value: str | None) -> str:
    if not value:
        return "—"
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11 and digits.startswith("7"):
        return (
            f"+7 ({digits[1:4]}) {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"
        )
    return value if value.startswith("+") else f"+{digits}"


def phone_digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def format_money(value: float | int | str | None) -> str:
    if value is None or value == "":
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if math.isclose(number, round(number), abs_tol=0.005):
        formatted = f"{int(round(number)):,}".replace(",", " ")
    else:
        formatted = f"{number:,.2f}".replace(",", " ").replace(".", ",")
    return f"{formatted} ₽"


def money_input(value: float | int | str | None) -> str:
    if value is None or value == "":
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    return f"{number:.2f}".rstrip("0").rstrip(".")


def parse_money(raw: str | None, field_name: str = "Сумма") -> float:
    value = (raw or "").strip().replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if not value:
        return 0.0
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{field_name}: введите число") from exc
    if parsed < 0:
        raise ValueError(f"{field_name}: значение не может быть отрицательным")
    if parsed > 100_000_000:
        raise ValueError(f"{field_name}: слишком большое значение")
    return round(parsed, 2)


def plural_ru(number: int, one: str, few: str, many: str) -> str:
    abs_number = abs(number) % 100
    if 11 <= abs_number <= 19:
        return many
    last = abs_number % 10
    if last == 1:
        return one
    if 2 <= last <= 4:
        return few
    return many


def initials(name: str | None) -> str:
    parts = [part for part in (name or "").split() if part]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def status_label(value: str | None) -> str:
    return STATUS_LABELS.get(value or "", value or "—")


def is_safe_redirect(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and parsed.path.startswith("/") and not parsed.path.startswith("//")


def parse_iso_date(raw: str | None) -> str | None:
    value = (raw or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise ValueError("Некорректная дата") from exc


def truncate(value: str | None, limit: int = 80) -> str:
    text = (value or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
