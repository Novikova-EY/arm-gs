"""Сервисный модуль: Common help services."""

import re
import pandas as pd
from typing import Optional, Any
from decimal import Decimal, InvalidOperation, localcontext, ROUND_HALF_UP
from jinja2 import Undefined
from datetime import datetime, date


def _dash(x):
    return x if x not in (None, "") else "–"


def _to_int_or_none(v, keep_zero=True):
    """
    Конвертирует значение в int или возвращает None.
    Безопасно обрабатывает: None, '', 'None', 'null', 'undefined',
    а также числа и числовые строки.
    Параметр keep_zero:
      - True  → 0 считается валидным значением и возвращается как 0
      - False → 0 конвертируется в None
    """
    if v is None:
        return None

    # Если передали список/кортеж (например, из request.values.getlist)
    if isinstance(v, (list, tuple)):
        if not v:
            return None
        v = v[0]

    s = str(v).strip()
    if s == "" or s.lower() in {"none", "null", "undefined"}:
        return None

    try:
        iv = int(s)
    except (TypeError, ValueError):
        return None

    if iv == 0 and not keep_zero:
        return None
    return iv


def _has_balanced_angle_quotes(text: str) -> bool:
    """True if text uses only «» quotes and nesting depth never goes negative / ends at 0."""
    if "«" not in text and "»" not in text:
        return False
    depth = 0
    for ch in text:
        if ch == "«":
            depth += 1
        elif ch == "»":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _replace_quotes_sequentially(text: str) -> str:
    # Already-correct елочки (incl. nested «…«…»…») must not be re-normalized.
    if _has_balanced_angle_quotes(text) and '"' not in text:
        return text

    result = list(text)
    quote_indices = []
    for i, ch in enumerate(text):
        if ch == '"':
            quote_indices.append(i)

    # Заменяем по очереди:
    for idx, pos in enumerate(quote_indices):
        if idx % 2 == 0:
            # нечетный индекс пары (с точки зрения человеческого счета) – «
            result[pos] = '«'
        else:
            # четный индекс пары – »
            result[pos] = '»'

    return ''.join(result)


def _clean_name(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return value
    
    # Проверка на строку 'nan', игнорируем ее
    if value.strip().lower() == "nan":
        return None
    
    # Очищаем строку
    name = value.strip()
    name = name.replace('\xa0', ' ')  # Заменяем неразрывные пробелы на обычные
    name = re.sub(r'\s+', ' ', name)  # Убираем лишние пробелы

    # Заменяем пробел-тире-пробел на пробел-длинное тире-пробел
    name = re.sub(r'\s-\s', ' – ', name)

    # Уже корректные «елочки» (в т.ч. вложенные) не трогаем – иначе ломается
    # «Группа «Илим»».
    if _has_balanced_angle_quotes(name) and '"' not in name:
        return name
    
    # Расстановка кавычек в зависимости от их положения
    name = re.sub(r'^"', r'«', name)  # Первая кавычка не может быть закрывающей
    name = re.sub(r'([(\[{])"', r'\1«', name)  # Открывающая кавычка после скобки
    name = re.sub(r'(?<=\s)"(\S)', r' «\1', name)  # Открывающая кавычка перед словом
    name = re.sub(r'(?<=\w)"(?=\w)', r' «', name)  # Открывающая кавычка внутри слова с пробелом перед ней
    name = re.sub(r'"(?=\s|$)', r'»', name)  # Закрывающая кавычка в конце слова
    name = re.sub(r'(?<!«)([^\s\(\[\{])"', r'\1»', name)  # Закрывающая, если перед ней нет открывающей
    name = re.sub(r'\s+', ' ', name)  # Убираем лишние пробелы
    
    return name


def _clean_multiline_text(value: Any) -> Optional[str]:
    """Сохраняет переносы строк, чистит каждый ряд отдельно."""
    if not isinstance(value, str):
        return value

    if value.strip().lower() == "nan":
        return None

    text = value.replace('\xa0', ' ')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    lines = text.split('\n')

    cleaned_lines = []
    for line in lines:
        cleaned_line = _clean_name(line)
        cleaned_lines.append(cleaned_line or "")

    # Убираем пустые строки только по краям
    while cleaned_lines and cleaned_lines[0] == "":
        cleaned_lines.pop(0)
    while cleaned_lines and cleaned_lines[-1] == "":
        cleaned_lines.pop()

    return "\n".join(cleaned_lines) if cleaned_lines else None


# Неразрывный пробел для экспорта в Excel (предотвращает перенос строки внутри ячейки)
NBSP = "\u00A0"

# Точечные шаблоны для СиПР/Excel: инициалы и сокращения, год, номер, единицы измерения.
_EXCEL_NBSP_PATTERNS = (
    # буква + точка + пробел + буква: «г. Москва», «пл. Ленина», «В.Ю. Орлов»
    (re.compile(r"([^\W\d_])\.\s+(?=[^\W\d_])"), rf"\1.{NBSP}"),
    # год: 2025 г. / 2025г.
    (re.compile(r"(?<=\d)\s+г\."), f"{NBSP}г."),
    # номер: № 12
    (re.compile(r"№\s+(?=\S)"), f"№{NBSP}"),
    # единицы: 110 кВ / 4,9 МВт
    (re.compile(r"(?<=[\d.,])\s+(кВ|МВт)\b"), rf"{NBSP}\1"),
)


def apply_excel_nbsp_patterns(text: str) -> str:
    """Ставит NBSP между инициалом или сокращением и следующим словом, а также в датах и единицах."""
    if not text:
        return text
    result = text
    for pattern, repl in _EXCEL_NBSP_PATTERNS:
        result = pattern.sub(repl, result)
    return result


def to_excel_nbsp(value: Any, *, patterns_only: bool = False) -> Any:
    """
    Преобразует значение для экспорта в Excel: в строках пробелы заменяются на неразрывные.
    None и числа возвращаются без изменений.

    patterns_only=True – только типовые сокращения и инициалы, год, номер и единицы измерения.
    """
    if value is None:
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    s = str(value)
    if not s:
        return value
    if patterns_only:
        return apply_excel_nbsp_patterns(s)
    # Сначала точечные шаблоны, затем оставшиеся обычные пробелы
    s = apply_excel_nbsp_patterns(s)
    return s.replace(" ", NBSP)


def apply_nbsp_to_row(row, *, patterns_only: bool = False) -> list:
    """Применяет неразрывные пробелы ко всем значениям строки для Excel."""
    return [to_excel_nbsp(v, patterns_only=patterns_only) for v in row]


def format_decimal_for_display(value, digits=None):
    if value is None or isinstance(value, Undefined):
        return "–"

    # Приводим к Decimal
    try:
        if isinstance(value, str):
            value = Decimal(value.replace(",", "."))
        elif isinstance(value, float):
            value = Decimal(str(value))
        elif not isinstance(value, Decimal):
            value = Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return ""

    # digits == -1 → округление до целого
    if digits == -1:
        value = value.to_integral_value(rounding=ROUND_HALF_UP)
        # Decimal('-0') → '-0'; для ячеек сводки нужен обычный «0».
        if value == 0:
            return "0"
        return apply_thousand_grouping_to_display(str(value).replace(".", ","))

    # digits is None → округляем до 1 знака по умолчанию
    if digits is None:
        digits = 1

    # digits == 0 → без округления: вся значащая дробная часть Decimal (без искусственного .20f)
    if digits == 0:
        s = format(value, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return apply_thousand_grouping_to_display(s.replace(".", ","))

    # digits > 0 → округление с нужной точностью
    with localcontext() as ctx:
        ctx.rounding = ROUND_HALF_UP
        quant = Decimal('1.' + '0' * digits)
        value = value.quantize(quant)
        return apply_thousand_grouping_to_display(
            format(value, f'.{digits}f').replace(".", ",")
        )


def strip_trailing_fraction_zeros_comma(s: str) -> str:
    """У дробной части после запятой убирает лишние нули (1,50 → 1,5; 3,00 → 3)."""
    if not s or s == "–" or "," not in s:
        return s
    int_part, frac = s.split(",", 1)
    frac = frac.rstrip("0")
    return int_part if frac == "" else f"{int_part},{frac}"


def apply_thousand_grouping_to_display(s: str) -> str:
    """Пробел между каждыми тремя цифрами целой части (как в Excel, ru-RU)."""
    if not s or s == "–":
        return s
    sign = ""
    if s.startswith("-"):
        sign = "-"
        s = s[1:]
    if "," in s:
        int_part, frac_part = s.split(",", 1)
    else:
        int_part, frac_part = s, None
    int_part = int_part.replace(" ", "").replace("\u00a0", "")
    if int_part:
        int_part = re.sub(r"(?<=\d)(?=(\d{3})+(?!\d))", " ", int_part)
    result = f"{int_part},{frac_part}" if frac_part is not None else int_part
    return sign + result


def format_decimal_trim_for_display(value, digits=None) -> str:
    """
    Как format_decimal_for_display, плюс без лишних нулей в дробной части (после округления).
    Для digits 0 и -1 результат совпадает с format_decimal_for_display.
    """
    s = format_decimal_for_display(value, digits=digits)
    if not s or s == "–":
        return s
    return strip_trailing_fraction_zeros_comma(s)


def parse_decimal_from_display(raw) -> Decimal | None:
    """
    Разбор числа из UI: пробелы/nbsp группировки тысяч, запятая или точка как десятичный разделитель.
    Пустое / «–» → None. Невалидная строка → InvalidOperation.
    """
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, bool):
        raise InvalidOperation("bool is not a decimal")
    if isinstance(raw, (int, float)):
        return Decimal(str(raw))
    s = str(raw).strip()
    if s == "" or s in ("–", "-", "–"):
        return None
    s = (
        s.replace("\u2212", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .replace("\u00a0", "")
        .replace("\u202f", "")
        .replace(" ", "")
        .replace(",", ".")
    )
    return Decimal(s)


def format_number_trim_trailing(value) -> str:
    """
    Показ числа со значащей дробной частью, без «хвоста» нулей (85; 85,5; 85,555),
    а не 85,000000. Разделитель – запятая. Всегда с digits=0 (без квантования к фикс. знакам);
    не читает rounding_digits из запроса (в отличие от шаблонного format_decimal_trim без аргумента).
    """
    if value is None or isinstance(value, Undefined):
        return "–"
    return format_decimal_trim_for_display(value, digits=0)


def rounded_decimal(value, digits=15):
    """
    Безопасное округление значения с сохранением точности. 
    Возвращает None, если value пустое или невалидное.
    """
    if value is None:
        return None
    try:
        return Decimal(str(value)).quantize(Decimal(f"1.{'0'*digits}"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def values_equal_by_display_precision(old_val, new_val, display_digits=6):
    """
    True, если ``new_val`` – то, что UI показал бы для ``old_val`` при округлении.

    «Округл» в шапке таблицы – только отображение. Нельзя сравнивать old и new
    допуском «полразряда»: при 1 знаке |1.045−1.0296|<0.05, и эталонный k
    молча не сохраняется. Сравниваем posted с округленным текстом ячейки.
    Не трогали поле (в POST пришло «1» из ячейки) – считаем равным, полный
    хвост в БД остается. Ввели другое число – это правка, даже если оно
    округляется так же.

    display_digits: знаки после запятой (1, 2, 3); -1 целые; 0 – без округления,
    строгое равенство. None и 0 считаются эквивалентными.
    """
    if old_val is None and new_val is None:
        return True
    if old_val is None or new_val is None:
        try:
            other = Decimal(str(old_val if new_val is None else new_val))
            if other == 0:
                return True
        except (InvalidOperation, ValueError, TypeError):
            pass
        return False
    try:
        o = Decimal(str(old_val))
        n = Decimal(str(new_val))
    except (InvalidOperation, ValueError, TypeError):
        return old_val == new_val

    # 0 в UI означает «Не округлять» (см. format_decimal_for_display), поэтому сравниваем строго.
    if display_digits == 0:
        return o == n

    shown = format_decimal_trim_for_display(o, digits=display_digits)
    if not shown or shown == "–":
        return n == 0
    try:
        shown_d = parse_decimal_from_display(shown)
    except (InvalidOperation, ValueError, TypeError):
        return o == n
    if shown_d is None:
        return n == 0
    return shown_d == n


def coalesce_posted_numeric_with_stored(stored, posted, display_digits):
    """Posted совпал с отображением stored → вернуть полный stored, иначе posted."""
    if values_equal_by_display_precision(stored, posted, display_digits):
        return stored
    return posted



def convert_to_date(value):
    """
    Универсально конвертирует значение в datetime.date:
    - '2021' → date(2021, 1, 1)
    - '01.01.2021' → date(2021, 1, 1)
    - '2021-01-01' → date(2021, 1, 1)
    - datetime, pd.Timestamp → date
    - пусто или некорректно → None
    """
    if not value or pd.isna(value):
        return None

    if isinstance(value, date):
        return value

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().date()

    if isinstance(value, str):
        value = value.strip()

        # Только год
        if re.fullmatch(r"\d{4}", value):
            return date(int(value), 1, 1)

        # dd.mm.yyyy
        try:
            return datetime.strptime(value, "%d.%m.%Y").date()
        except ValueError:
            pass

        # dd-mm-yyyy
        try:
            return datetime.strptime(value, "%d-%m-%Y").date()
        except ValueError:
            pass

        # yyyy-mm-dd
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            pass

    return None


def normalize_date_list(value: str) -> Optional[str]:
    """
    Нормализует список дат в строке к единому формату 'YYYY-MM-DD',
    разделенному запятыми.

    Примеры:
    - "01-10-2002, 01.10.2025" -> "2002-10-01, 2025-10-01"
    - "2020; 2021-02-05"        -> "2020-01-01, 2021-02-05"
    """
    if not value:
        return None

    parts = re.split(r"[;,]", str(value))
    normalized = []

    for raw in parts:
        token = raw.strip()
        if not token:
            continue

        dt = convert_to_date(token)
        if dt is None:
            # Если не смогли распарсить – сохраняем как есть,
            # чтобы не потерять ввод пользователя
            normalized.append(token)
        else:
            normalized.append(dt.strftime("%Y-%m-%d"))

    if not normalized:
        return None

    return ", ".join(normalized)