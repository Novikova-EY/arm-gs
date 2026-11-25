# Порядок соответствует бизнес-колонкам листа технологий.
TECHNOLOGY_COLUMNS = (
    ("unit_power", "Ред., МВт"),
    ("minimum_power", "Pmin, о.е."),
    ("capacity_factor_1", "КИУМ / I"),
    ("capacity_factor_2", "КИУМ / II"),
    ("capacity_factor_3", "КИУМ / III"),
    ("capacity_factor_4", "КИУМ / IV"),
    ("standard_deviation", "СКО"),
    ("capital_cost", "Кап. затраты, млн руб./МВт"),
    ("modernization_cost", "Затраты на мод., млн руб./МВт"),
    ("fuel_cost_winter", "Топл. затраты / ОЗП, руб./кВт·ч"),
    ("fuel_cost_summer", "Топл. затраты / ВЛП, руб./кВт·ч"),
    ("fixed_cost", "Усл. пост. затраты, млн руб./МВт·год"),
    ("transmission_cost", "Затраты на передачу ЕНЭС, руб./кВт·ч"),
    ("outage_probability_winter", "Вероятность простоя / ОЗП"),
    ("outage_probability_summer", "Вероятность простоя / ВЛП"),
    ("co2_per_fuel", "Эмиссия CO₂, кг/тут"),
    ("co2_per_energy", "Эмиссия CO₂, г/кВт·ч"),
    ("quantity_min", "Количество единиц или МВт на {year} год / мин."),
    ("quantity_mod", "Количество единиц или МВт на {year} год / мод."),
    ("quantity_max", "Количество единиц или МВт на {year} год / макс."),
)

# Default visible decimal places from the most common number formats in the input workbook.
# Fields not listed use General precision without rounding.
TECHNOLOGY_DISPLAY_DIGITS = {
    "unit_power": -1,
    "capacity_factor_1": 2,
    "capacity_factor_2": 2,
    "capacity_factor_3": 2,
    "capacity_factor_4": 2,
    "capital_cost": 1,
    "modernization_cost": 1,
    "fuel_cost_winter": 2,
    "fuel_cost_summer": 2,
    "fixed_cost": 2,
    "transmission_cost": 2,
    "quantity_min": 1,
    "quantity_mod": 1,
    "quantity_max": 1,
}

FUEL_CATEGORIES = {"gas": "Газ", "coal": "Уголь", "other": "Прочее"}
