"""Формы для справочника «Типы групп оборудования (EquipmentGroupType)».
"""

from flask_wtf import FlaskForm
from wtforms import StringField, HiddenField, SelectField
from wtforms.validators import DataRequired, Optional, Length, NumberRange


class EquipmentGroupTypeFilterForm(FlaskForm):
    csrf_token = HiddenField()

    # Пакетное обновление
    equipment_group_ids = HiddenField("ID записей")
    
    name = StringField(
        "Тип группы оборудования",
        validators=[
            DataRequired(message="Поле «Тип группы оборудования» обязательно."),
            Length(min=2, max=255, message="Длина от 2 до 255 символов."),
        ],
    )
    
    station_type = SelectField(
        "Тип станции",
        choices=[],  # Наполняется в контроллере
        coerce=lambda value: int(value) if value else None,
        validators=[Optional()],
    )
    
    technology_availability = SelectField(
        "Доступность технологии",
        choices=[],  # Наполняется в контроллере
        coerce=int,
        validators=[Optional()],
    )


    technology_block_type = SelectField(
        "Тип блочности",
        choices=[("", "–")],
        validators=[Optional()],
    )
    
    delete = HiddenField("Удалить")

    # Фильтры
    equipment_group_filter = StringField(
        "Фильтр по наименованию",
        validators=[Optional(), Length(max=100)],
        render_kw={"placeholder": "Поиск по типам групп оборудования"},
    )
    
    station_type_filter = StringField(
        "Фильтр по типу станции",
        validators=[Optional(), Length(max=100)],
        render_kw={"placeholder": "Поиск по типам станций"},
    )
    
    technology_availability_filter = StringField(
        "Фильтр по доступности технологии",
        validators=[Optional(), Length(max=100)],
        render_kw={"placeholder": "Поиск по доступности технологии"},
    )

    # Пагинация
    page = HiddenField(default=1)
    per_page = SelectField(
        "Количество строк на странице",
        choices=[(5, '5 строк'), (10, '10 строк'), (25, '25 строк'), (50, '50 строк')],
        coerce=int,
        validators=[Optional(), NumberRange(min=5, max=50)],
    )


class AddEquipmentGroupTypeForm(FlaskForm):
    csrf_token = HiddenField()

    name = StringField(
        "Тип группы оборудования",
        validators=[
            DataRequired(message="Поле «Тип группы оборудования» обязательно."),
            Length(min=2, max=255, message="Длина от 2 до 255 символов."),
        ],
    )
    
    station_type = SelectField(
        "Тип станции",
        choices=[],  # Наполняется в контроллере
        coerce=lambda value: int(value) if value else None,
        validators=[Optional()],
    )
    
    technology_availability = SelectField(
        "Доступность технологии",
        choices=[],  # Наполняется в контроллере
        coerce=int,
        validators=[Optional()],
    )


    technology_block_type = SelectField(
        "Тип блочности",
        choices=[("", "–")],
        validators=[Optional()],
    )


