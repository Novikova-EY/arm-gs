from decimal import Decimal, InvalidOperation

from openpyxl.cell.cell import Cell

from app.common.services.excel_numeric_cell import excel_number_format_trimmed
from app.common.services.help_services import parse_decimal_from_display


def parse_economics_excel_value(value: object) -> Decimal | None:
    try:
        number = parse_decimal_from_display(value)
    except InvalidOperation:
        return None
    return number if number is not None and number.is_finite() else None


def write_economics_excel_value(cell: Cell, value: Decimal, rounding_digits: int) -> None:
    # openpyxl formats Decimal via %.16g. Write the exact decimal literal as OOXML numeric data.
    cell.value = str(value)
    cell.data_type = "n"
    cell.number_format = excel_number_format_trimmed(rounding_digits)
