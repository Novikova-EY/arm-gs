"""Формы справочника типов групп оборудования."""

from flask_wtf import FlaskForm
from wtforms import HiddenField, SelectField, StringField
from wtforms.validators import DataRequired, Length, NumberRange, Optional


class EquipmentGroupTypeFilterForm(FlaskForm):
    csrf_token = HiddenField()
    equipment_group_ids = HiddenField("ID записей")
    name = StringField(
        "Тип группы оборудования",
        validators=[
            DataRequired(message="Поле «Тип группы оборудования» обязательно."),
            Length(min=2, max=80, message="Длина от 2 до 80 символов."),
        ],
    )
    station_type = SelectField(
        "Тип станции",
        choices=[],
        coerce=lambda value: int(value) if value else None,
        validators=[Optional()],
    )
    equipment_group_filter = StringField(
        "Фильтр по типу группы",
        validators=[Optional(), Length(max=100)],
    )
    station_type_filter = StringField(
        "Фильтр по типу станции",
        validators=[Optional(), Length(max=100)],
    )
    page = HiddenField(default=1)
    per_page = SelectField(
        "Количество строк на странице",
        choices=[(5, "5 строк"), (10, "10 строк"), (25, "25 строк"), (50, "50 строк")],
        coerce=int,
        validators=[Optional(), NumberRange(min=5, max=50)],
    )


class AddEquipmentGroupTypeForm(FlaskForm):
    csrf_token = HiddenField()
    name = SelectField(
        "Тип группы оборудования",
        choices=[],
        validators=[DataRequired(message="Выберите тип группы оборудования.")],
    )
    station_type = SelectField(
        "Тип станции",
        choices=[],
        coerce=lambda value: int(value) if value else None,
        validators=[Optional()],
    )
    tes_type = SelectField("Тип АЭС/ТЭС", choices=[], validators=[Optional()])
    technology_block_type = SelectField("Тип блочности", choices=[], validators=[Optional()])
    main_fuel_type = SelectField("Тип основного топлива", choices=[], validators=[Optional()])
    technology_availability = SelectField(
        "Доступность технологии",
        choices=[],
        coerce=lambda value: int(value) if value else None,
        validators=[Optional()],
    )
