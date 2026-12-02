from collections import Counter
from functools import lru_cache
from pathlib import Path
import ast
import hashlib
import json
import re

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import Image, ImageDraw

from page_descriptions import PAGES, ROUTES, SERVICES, MODELS, TEMPLATES

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).parent
TARGET = OUT / 'АРМ_Экология_Описание_для_госрегистрации.docx'
BASE = OUT / 'qa' / 'before_ecology.docx'
doc = Document(BASE)
first_module_heading = next(p for p in doc.paragraphs if p.text == '2. Назначение и архитектура модуля')
body = doc.element.body
for element in list(body)[list(body).index(first_module_heading._p):]:
    if element.tag != qn('w:sectPr'):
        body.remove(element)

# Cached TOC entries refer to the original module; keep a fresh field instead.
toc_entries = [p for p in doc.paragraphs if p.style.name.lower().startswith('toc ')]
toc = toc_entries[0]
toc.clear()
for kind in ['begin', 'separate', 'end']:
    field = OxmlElement('w:fldChar')
    field.set(qn('w:fldCharType'), kind)
    toc.add_run()._r.append(field)
    if kind == 'begin':
        instruction = OxmlElement('w:instrText')
        instruction.set(qn('xml:space'), 'preserve')
        instruction.text = ' TOC \\o "1-2" \\h \\z \\u '
        toc.add_run()._r.append(instruction)
for paragraph in toc_entries[1:]:
    body.remove(paragraph._p)
EXCERPTS = []
SOURCES = {}
FIGURES = []
CHANGES = []
BODY = '7.32 Основной текст'
TABLE = '7.32 Таблица. 13 Заголовки ГРАФ+основной части таблицы'
FIGURE = '7.32 Иллюстрация. Расположение иллюстрации'
CAPTION = '7.32 Иллюстрация. Подпись к иллюстрации'


def typography(value):
    return str(value).replace('\u0451', '\u0435').replace('\u0401', '\u0415').replace('\u2014', '\u2013')


@lru_cache(maxsize=None)
def source(path):
    raw = (ROOT / path).read_bytes()
    SOURCES[path] = hashlib.sha256(raw).hexdigest()
    return raw.decode('utf-8-sig').splitlines()


@lru_cache(maxsize=None)
def tree(path):
    return ast.parse('\n'.join(source(path)))


def node(path, name):
    return next(n for n in tree(path).body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == name)


def p(text='', style=BODY):
    return doc.add_paragraph(typography(text), style)


def h(text, level=1):
    paragraph = doc.add_heading(typography(text), level)
    paragraph._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
    return paragraph


def label(text):
    paragraph = p(text)
    paragraph.paragraph_format.keep_with_next = True
    for run in paragraph.runs:
        run.bold = True
    return paragraph


def table(headers, rows, weights=None):
    result = doc.add_table(rows=1, cols=len(headers))
    result.style = 'Table Grid'
    result.autofit = False
    available = doc.sections[-1].page_width - doc.sections[-1].left_margin - doc.sections[-1].right_margin
    weights = weights or [1] * len(headers)
    widths = [round(available * weight / sum(weights)) for weight in weights]
    for column, width in zip(result.columns, widths):
        column.width = width
    for cell, text in zip(result.rows[0].cells, headers):
        cell.text = typography(text)
    for values in rows:
        for cell, text in zip(result.add_row().cells, values):
            cell.text = typography(text)
    for row in result.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = width
            for paragraph in cell.paragraphs:
                paragraph.style = TABLE
    for cell in result.rows[0].cells:
        for run in cell.paragraphs[0].runs:
            run.bold = True
    repeated = OxmlElement('w:tblHeader')
    result.rows[0]._tr.get_or_add_trPr().append(repeated)
    p()
    return result


def excerpt(path, first, last, title):
    lines = source(path)
    assert 1 <= first <= last <= len(lines), (path, first, last)
    if path.endswith('.py'):
        for statement in ast.walk(tree(path)):
            if isinstance(statement, ast.stmt) and first <= statement.lineno <= last < statement.end_lineno:
                if statement.end_lineno - last <= 14 and not isinstance(statement, (ast.FunctionDef, ast.ClassDef, ast.If, ast.For, ast.Try, ast.With)):
                    last = statement.end_lineno
    if last - first + 1 > 10:
        last = first + 9
    paragraph = p(f'{title}. Источник: {path}, строки {first}–{last}.', 'Normal')
    paragraph.paragraph_format.keep_with_next = True
    for number in range(first, last + 1):
        paragraph = p(f'{number:>4}  {lines[number - 1]}', 'SourceCode')
        paragraph.paragraph_format.keep_with_next = number < last
        shade = OxmlElement('w:shd')
        shade.set(qn('w:fill'), 'F3F5F7')
        paragraph._p.get_or_add_pPr().append(shade)
    EXCERPTS.append(dict(path=path, first=first, last=last, label=title))


def excerpt_node(path, name, title, limit=22):
    selected = node(path, name)
    first = min([selected.lineno] + [d.lineno for d in getattr(selected, 'decorator_list', [])])
    last = first
    for statement in selected.body:
        if statement.end_lineno - first + 1 > limit and last > first:
            break
        last = statement.end_lineno
        if last - first + 1 >= limit:
            break
    excerpt(path, first, last, title)


def picture(filename, title):
    image = Image.open(OUT / 'screenshots' / filename).convert('RGB')
    bottom = image.height if filename == '01_hub.png' else min(image.height, 768)
    image = image.crop((0, 0, min(image.width, 1020), bottom))
    if image.width > 450 and image.height > 120:
        ImageDraw.Draw(image).rectangle((330, 0, 440, 130), fill='white')
    destination = OUT / 'screenshots' / ('document_' + filename)
    image.save(destination)
    paragraph = p(style=FIGURE)
    paragraph.add_run().add_picture(str(destination), width=Cm(min(16.5, 19 * image.width / image.height)))
    paragraph.paragraph_format.keep_with_next = True
    number = 1 + len(FIGURES)
    caption = p(f'Рисунок {number}. {title}.', CAPTION)
    caption._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 0
    FIGURES.append(dict(number=number, filename=filename, title=title))


def replace_paragraph(paragraph, text):
    CHANGES.append(dict(before=paragraph.text, after=typography(text)))
    paragraph.text = typography(text)


for paragraph in doc.paragraphs:
    if paragraph.text == 'АРМ\nМодуль «Справочники»':
        replace_paragraph(paragraph, 'АРМ\nМодуль «Экология»')
    elif paragraph.text.startswith('Адрес модуля:'):
        replace_paragraph(paragraph, 'Адрес модуля: http://msk-arm-gs01.ntcees.ru/ecology/')
    elif paragraph.text.startswith('Дата подготовки материалов:'):
        replace_paragraph(paragraph, 'Дата подготовки материалов: 26 ноября 2026 года')
    elif paragraph.text.startswith('Состав: главная страница, 25 страниц списков'):
        replace_paragraph(paragraph, 'В документ вошли 31 экранное представление: отчеты по ПГ и ЗВ, анализ, расчетные разделы ТЭС, итоговые таблицы, работа с топливными пакетами и подсказками формул. Еще 4 старые вкладки доступны по сохраненным ссылкам.')
    elif paragraph.text.startswith('Документ подготовлен как отдельный файл'):
        replace_paragraph(paragraph, 'Это самостоятельное описание модуля для регистрационных материалов. В листингах приведены отдельные участки исходников, а не полный текст программы.')
    elif paragraph.text.startswith('Основание описания:'):
        replace_paragraph(paragraph, 'Функции, листинги и экранные формы описывают модуль «Экология», развернутый на сервере.')

registration = doc.tables[0]
registration.cell(0, 2).text = 'Содержание для модуля «Экология»'
registration.cell(1, 2).text = 'Программа: АРМ (обозначение, предоставленное заявителем). Полное регистрационное наименование подлежит уточнению. Описываемая часть: модуль «Экология» (ecology).'
registration.cell(2, 2).text = 'Модуль «Экология» принимает и показывает отчетные данные ГИС ТЭК о парниковых газах и загрязняющих веществах. Пользователь может загрузить или выгрузить Excel, проверить параметры анализа и сопоставить их с топливными и генерационными показателями. Расчетные разделы используют принятые данные модуля «Топливо», характеристики топлива, коэффициенты и нормативы. Отдельно рассматриваются переданные топливные пакеты и редактируются пояснения к формулам. Работа ведется через веб-интерфейс с учетом прав и выбранной версии БД.'
registration.cell(3, 2).text = 'Клиент-серверная веб-система. Серверная часть размещена в инфраструктуре АРМ ГС; пользователи работают с программой через веб-браузер на клиентском компьютере.'
registration.cell(5, 2).text = 'Серверная часть работает под управлением Astra Linux 1.8.4. Пользователь работает с программой через веб-браузер.'
registration.cell(7, 2).text = 'Дату завершения программы указывает заявитель. 26.11.2026 – дата подготовки описания, а не дата завершения разработки.'
registration.cell(11, 2).text = 'В разделах 2–12 приведены выборочные фрагменты кода с путями и номерами строк. Экранные формы размещены рядом с их описанием. Полный исходный текст программы в документ не включен.'
for row in registration.rows:
    for cell in row.cells:
        for paragraph in cell.paragraphs:
            paragraph.style = TABLE
for run in registration.cell(0, 2).paragraphs[0].runs:
    run.bold = True

doc.core_properties.title = 'АРМ. Описание модуля «Экология» для государственной регистрации'
doc.core_properties.keywords = 'АРМ, Экология, ecology, государственная регистрация'

h('2. Модуль «Экология»: назначение и архитектура')
p('Модуль объединяет два разных вида работы. В отчетно-аналитическом разделе просматривают данные ГИС ТЭК, проверяют параметры и получают агрегированные суммы. В расчетном разделе используют принятые топливные данные, характеристики, коэффициенты и нормативы для действующих и новых ТЭС. Результаты этих контуров нельзя смешивать: агрегаты отчетов не являются расчетными выбросами ТЭС.')
p('Модуль «Экология» работает в составе АРМ ГС и доступен пользователям по адресу: http://msk-arm-gs01.ntcees.ru/ecology/.')
h('2.1. Страницы, вкладки и границы описания', 2)
p('Разделы 3–10 охватывают 31 пользовательское представление: главную страницу, два отчета, четыре листа анализа, десять вкладок действующих ТЭС, три вкладки новых ТЭС, пять сводных вкладок, четыре агрегированных листа, редактор подсказок и рассмотрение топливного пакета. Еще четыре старые вкладки работают по сохраненным ссылкам. При этом используется семь HTML-шаблонов с общими фрагментами; год, территория и другие фильтры меняют параметры одной страницы, а не создают новую. В разделе 12 перечислены все 35 маршрутов, включая служебные операции.')
p('Для каждого представления указаны адрес, назначение, используемые данные и основные элементы реализации. Если отдельной модели у страницы нет, это отмечено в тексте. Листинги выборочные: по ним можно найти соответствующий участок в исходниках, но они не заменяют полный код.')
h('2.2. Программные слои и модели данных', 2)
p('Flask Blueprint ecology_bp связывает маршруты с сервисами. ORM-модели SQLAlchemy хранят первичные и выверенные данные, а шаблоны Jinja и JavaScript выводят таблицы, фильтры, подсказки и интерактивный ввод. Для исходных числовых полей используется Numeric(36, 16); расчетные сервисы применяют Decimal и отдельные правила отображения. Округление для вывода не следует трактовать как изменение сохраненной точности.')
model_rows = []
for path in sorted((ROOT / 'app/ecology/models').rglob('*.py')):
    relative = path.relative_to(ROOT).as_posix()
    for selected in tree(relative).body:
        if not isinstance(selected, ast.ClassDef):
            continue
        assignments = {n.targets[0].id: n for n in selected.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
        table_name = ast.literal_eval(assignments['__tablename__'].value)
        keys = [key for key in ['database_version_id', 'sheet_slug', 'station_numb', 'equipment_group_id', 'year_number', 'territory_slug', 'affiliation', 'fuel_key', 'capacity_class', 'kind', 'row_key', 'scope', 'status', 'formula_key'] if key in assignments]
        model_rows.append((selected.name, table_name, ', '.join(keys)))
table(['Модель', 'Таблица', 'Ключи и разрезы'], model_rows, [1.1, 1.5, 1.5])
p('У модели PGReportGisTek ограничение уникальности задано по station_numb, year_number и database_version_id; equipment_group_id в этот ключ не входит и служит отдельной необязательной связью с группой из модуля «Топливо». Поэтому в одной версии и за один год две строки с одинаковым station_numb сохранить нельзя, даже если equipment_group_id различается. Поле numb в EquipmentGroup само по себе не уникально; связь через него доступна только для чтения и не заменяет прямой внешний ключ equipment_group_id. Параметры анализа разделены по sheet_slug, а год привязан к версии составным ключом. Топливный снимок определяется версией, годом и scope. Тексты подсказок формул хранятся отдельно от числовых данных и общие для выбранных версий БД.')
excerpt(MODELS+'pg_report_gis_tek_model.py', 19, 37, 'Модель отчетных ПГ: уникальность и составной ключ года')
excerpt(MODELS+'pg_report_gis_tek_model.py', 90, 106, 'Модель отчетных ПГ: исходные числовые поля')
excerpt(MODELS+'zv_param_calc_model.py', 76, 95, 'Выверенные параметры анализа ЗВ: хранимые компоненты')
excerpt_node(MODELS+'fuel_exchange_model.py', 'EcologyFuelSnapshot', 'Модель принятого топливного снимка')

h('2.3. Права, версия БД и журнал', 2)
p('Все внешние маршруты защищены login_required. Для записи can_edit_ecology требует аутентификацию и признак has_admin либо роль, имя которой содержит ecology. Отдельная проверка административной роли регулирует видимость служебных идентификационных столбцов. Недостаток прав блокирует импорт, PATCH, принятие пакета и сохранение текстов на сервере, независимо от того, показана ли кнопка в HTML.')
p('Выбор версии БД используется в запросах отчетов, параметров и снимков. Передача топлива без выбранной версии завершается ошибкой. Журнал «Экология» регистрирует посещения, импорт и выгрузки, изменение значений и решения по пакетам. Дата, пользователь и контекст действия фиксируются существующими сервисами приложения; настоящее описание не подменяет эти записи.')
excerpt_node(SERVICES+'gis_tek_page_services.py', 'can_edit_ecology', 'Проверка права изменения экологических данных')
excerpt_node(SERVICES+'ecology_logging_services.py', 'log_page_visit', 'Регистрация просмотра страницы')

h('2.4. Условия получения экранных форм', 2)
p('Экранные формы показывают страницы действующего сайта в авторизованном сеансе. Имя учетной записи закрыто белой маской; заголовки страниц и видимые данные сохранены. В двух заголовках сайта написано «ГИС ТЭС»; в тексте описания используется единое обозначение «ГИС ТЭК» по именам маршрутов и моделей. Кнопка выхода подтверждает авторизованный сеанс, а требования к правам приведены по маршрутам и операциям. GET некоторых страниц создает отсутствующие строки PGParamCalc/ZVParamCalc; при просмотре такие строки могли быть добавлены штатными обработчиками. Значения существующих показателей не редактировались, формы импорта, PATCH, сохранение подсказок и решения по пакетам не отправлялись. Посещения могут регистрироваться штатным журналом приложения.')
p('Снимки охватывают главную страницу, отчеты ПГ и ЗВ, фильтры, четыре листа анализа, страницы формул, принятых топливных показателей и коэффициентов. Для остальных расчетных вкладок интерфейс описан по маршрутам и шаблонам; отдельные снимки этих вкладок в документ не включены.')
excerpt(SERVICES+'operating_tes_page_services.py', 812, 818, 'Расчетный GET может сохранять недостающие значения по умолчанию')
excerpt(SERVICES+'new_tes_page_services.py', 275, 291, 'Разделение безопасного просмотра топлива и инициализации нормативов')
excerpt(SERVICES+'gis_tes_pg_from_fuel_services.py', 790, 810, 'Инициализация параметров анализа при формировании годовых строк')

GROUPS = {
    '3': '3. Главная страница и отчетные данные ГИС ТЭК',
    '4': '4. Анализ отчетных данных и сопоставление с модулем «Топливо»',
    '5': '5. Расчет по действующим ТЭС',
    '6': '6. Расчет по новым ТЭС',
    '7': '7. Сводные данные расчетов',
    '8': '8. Агрегированные суммы отчетно-аналитического контура',
    '9': '9. Тексты подсказок формул',
    '10': '10. Рассмотрение данных, переданных из модуля «Топливо»',
}
interaction_counts = Counter((item['section'].split('.')[0], item['interaction']) for item in PAGES)
shared_interactions = {}
for (group, interaction), count in interaction_counts.items():
    if count > 1:
        shared_interactions.setdefault(group, set()).add(interaction)
current_group = None
for record in PAGES:
    group = record['section'].split('.')[0]
    if group != current_group:
        h(GROUPS[group])
        for interaction in sorted(shared_interactions.get(group, [])):
            label('Связи с другими модулями')
            p(interaction)
        current_group = group
        if group == '5':
            p('Все десять листов используют одну выбранную версию БД и общий перечень территорий. В большинстве форм территории выведены в столбцы; на листе коэффициентов, наоборот, по столбцам идут годы. Для ТИТЭС Сибири, ТИТЭС Востока и децентрализованной зоны код хранит отдельные территориальные ключи.')
            excerpt(SERVICES+'operating_tes_constants.py', 20, 47, 'Каталоги территорий и принадлежностей')
        elif group == '6':
            p('Станции новых ТЭС приходят из модуля «Топливо»; отдельной формы для их добавления здесь нет. Пользователь может менять разрешенные нормативы. Категории пакета определяются заполненной мощностью блока n1: менее 100 МВт и 100 МВт или больше. Внутренние ключи le100/gt100 сохранились исторически. В коде есть и старый низкоуровневый помощник с порогом по Nуст, но он не определяет категории принимаемых пакетов.')
            excerpt(SERVICES+'fuel_summary_constants.py', 3, 14, 'Категории передачи и их сопоставление с capacity_class')
        elif group == '8':
            p('Сначала группируются исходные значения, затем по суммарной базе заново рассчитываются коэффициенты и удельные показатели. Складывать готовые удельные значения станций нельзя. Листы с котельными и без них используют разные выборки.')
            excerpt_node(SERVICES+'gis_tes_fuel_comparison_services.py', '_sum_filled_rows', 'Суммирование с повторным вычислением производных показателей', limit=25)
        h(f"{record['section']}. {record['title']}", 2)
    if group in {'4', '8'}:
        p('Граница данных: это анализ или сумма отчетных ПГ/ЗВ, а не расчет выбросов отдельной ТЭС. Расчетные результаты ТЭС приведены в разделах 5–7.')
    p('Адрес: ' + record['url'])
    label('Работа на странице')
    p(record['functionality'])
    if record['interaction'] not in shared_interactions.get(group, set()):
        label('Данные и связи')
        p(record['interaction'])
    for filename, title in record.get('screenshots', []):
        picture(filename, title)
    label('Реализация в коде')
    for model in record['models']:
        path = MODELS + model
        selected = next(n for n in tree(path).body if isinstance(n, ast.ClassDef))
        excerpt_node(path, selected.name, 'Модель «' + selected.name + '»', limit=18)
    if not record['models']:
        p('Собственной модели этой страницы нет: маршрут собирает навигацию и права, не создавая отдельную таблицу показателей.')
    excerpt_node(ROUTES+record['route'][0], record['route'][1], 'Маршрут страницы', limit=21)
    excerpt_node(SERVICES+record['service'][0], record['service'][1], 'Сервис и расчетная логика', limit=23)
    excerpt(TEMPLATES+record['html'][0], record['html'][1], record['html'][2], 'HTML-шаблон экранной формы')
    for title, path, first, last in record.get('extra_sources', []):
        excerpt(path, first, last, title)
    if record['section'] == '9.1':
        p('Таблица gs_eco_operating_tes_formula_texts хранит только formula_key и formula_text; formula_key уникален, поля database_version_id нет. Поэтому сохраненное пояснение формулы общее для всех версий БД. Вычисление показателей выполняют отдельные расчетные сервисы. Страница доступна вошедшим пользователям, а сохранение и сброс доступны роли can_edit_ecology; эти операции журналируются.')
        table(['Метод и маршрут', 'Обработчик и доступ'], [
            ('GET /ecology/formulas/', 'operating_tes_formulas; login_required'),
            ('POST /ecology/formulas/save', 'operating_tes_formulas_save; login_required + can_edit_ecology'),
            ('POST /ecology/formulas/reset', 'operating_tes_formulas_reset; login_required + can_edit_ecology'),
        ])
        excerpt_node(ROUTES+'ecology_routes.py', 'operating_tes_formulas_save', 'Сохранение подсказки и проверка права')
        excerpt_node(ROUTES+'ecology_routes.py', 'operating_tes_formulas_reset', 'Сброс переопределения подсказки')
        excerpt_node(SERVICES+'formula_text/operating_tes_formula_text_services.py', 'save_formula_text_override', 'Сервис сохранения текста по ключу')
    if record['section'] == '10.1':
        p('Статусы пакета: pending – ожидает решения; accepted – принят и записан в снимок; rejected – отклонен без замены снимка; superseded – заменен более новой отправкой того же разреза. Снимок уникален для database_version_id, year_number и scope. При принятии пакета действующих ТЭС удаляются старые ручные переопределения входных значений, чтобы они не перекрывали новые данные.')
        table(['Проверка или событие', 'Результат'], [
            ('Нет пакета в выбранной версии БД', '404 на странице рассмотрения'),
            ('Нет права принять или отклонить', '403; пакет остается pending'),
            ('Пакет уже обработан или заменен', '409; повторное решение не применяется'),
            ('Принятие / отклонение', 'Обновление снимка только при принятии; журналируются решение и изменение'),
        ])
        excerpt_node(MODELS+'fuel_exchange_model.py', 'EcologyFuelSubmission', 'Модель пакета и поля статуса')
        excerpt_node(ROUTES+'operating_tes_routes.py', 'operating_tes_fuel_review', 'Маршрут сравнения и решения по пакету')
        excerpt_node(SERVICES+'fuel_exchange_services.py', 'review_fuel_submission', 'Сервис проверки статуса и фиксации решения')

h('11. Сквозная логика и взаимодействие с другими модулями')
h('11.1. Отчет, выверенные параметры и агрегаты', 2)
p('Сначала выбирают версию БД и год, затем загружают отчет Excel. Импорт сверяет код группы и год, обновляет исходные строки и возвращает результат обработки. Для анализа добавляются только отсутствующие параметры. Их можно выверить отдельно; уже существующие значения при повторном просмотре отчета не заменяются. Лист анализа сопоставляет параметры с данными «Топлива» и «Генерации», а агрегированная форма заново считает производные показатели по суммарной базе.')
p('Загрузка ПГ дополнительно инициирует заполнение отсутствующих параметров анализа ПГ. Для ЗВ заполнение предусмотрено при построении аналитических строк. Импорт не является безусловной заменой всех выверенных параметров: существующие строки анализа сохраняются. Пропуск неизвестного года или кода станции и отсутствие найденной группы учитываются отдельными счетчиками; отсутствие группы не следует смешивать с отсутствием кода.')
excerpt(SERVICES+'gis_tek_import_services.py', 304, 332, 'Импорт: обязательные колонки, текущая версия и индекс существующих записей')
excerpt(SERVICES+'gis_tek_import_services.py', 435, 445, 'Первичное заполнение анализа ПГ после импорта отчета')
excerpt(SERVICES+'analysis_param_services.py', 64, 88, 'Отсутствующие параметры создаются без перезаписи существующих')
excerpt_node(SERVICES+'analysis_param_services.py', 'upsert_param_values', 'Отдельное хранилище выверенных параметров', limit=28)

h('11.2. Передача топлива и расчет выбросов ТЭС', 2)
p('Модуль «Топливо» отправляет сводку за выбранный год и категорию как пакет pending. Принятый снимок при этом не меняется; предыдущий ожидающий пакет того же разреза получает статус superseded. Специалист «Экологии» сравнивает данные и принимает или отклоняет их. Только принятый пакет обновляет снимок для соответствующей версии и категории. Расчетные сервисы используют этот снимок вместе с характеристиками топлива, коэффициентами очистки и нормативами для действующих и новых ТЭС.')
p('Объекты групп оборудования, их топливные параметры и дополнительные виды топлива принадлежат «Топливу». «Генерация» предоставляет связанные станции, мощность, выработку и сведения для проверки соответствия. «Справочники» задают годы, виды топлива, территориальную и энергетическую иерархию. Выбранная версия БД ограничивает предметный разрез. Журнал отражает изменения и решения, но не является источником расчетных значений.')
excerpt_node(SERVICES+'fuel_exchange_services.py', 'submit_fuel_year', 'Отправка пакета без замены принятой базы', limit=28)
excerpt_node(SERVICES+'fuel_exchange_services.py', 'review_fuel_submission', 'Акцепт или отклонение пакета', limit=30)
excerpt_node('app/fuel/routes/ecology_summary_routes.py', 'ecology_summary', 'Вход передачи из модуля «Топливо»', limit=24)

h('11.3. Формулы, единицы измерения и отсутствующие данные', 2)
p('Для действующих ТЭС перевод в натуральное топливо для золы, серы и CO использует В × 7000 / Qн. Прямой расчет CO2 использует В × KCO2; энергетический вариант дополнительно использует ТДж и т CO2/ТДж. Улавливание рассчитывается как Мотх × (1 − коэффициент). В новых ТЭС масса ЗВ = расход в тыс. т у.т. × норматив в кг/т у.т. дает тонны, а масса CO2 = расход × норматив в т/т у.т. дает тыс. т. Перед суммированием выполняется согласование единиц.')
p('Для удельных показателей важны единицы знаменателя. Расчетные ТЭС используют приведенную энергию (E + Q × 1,163) / 1000 в млрд кВт·ч; анализ отчетов использует свою функцию приведения W_en + Teplo / 859,8 × 1000 в млн кВт·ч. Эти выражения описывают текущую реализацию разных форм, а не замену одной формулы другой. Отсутствующее значение и нулевой знаменатель обрабатываются явно; знак отсутствия данных не является автоматически измеренным нулем. Документ не подтверждает научную аттестацию методики или полноту исходных данных.')
excerpt_node(SERVICES+'operating_tes_calc_services.py', 'to_natural_by_heat', 'Натуральный расход топлива по теплоте сгорания')
excerpt_node(SERVICES+'operating_tes_calc_services.py', 'apply_capture', 'Учет улавливания или подавления')
excerpt_node(SERVICES+'operating_tes_calc_services.py', 'equivalent_energy_billion_kwh', 'Приведенная энергия расчетных ТЭС')
excerpt_node(SERVICES+'gis_tes_fuel_comparison_services.py', '_brought_energy_mln_kwh', 'Приведенная энергия анализа отчетных данных')
excerpt_node(SERVICES+'gis_tes_fuel_comparison_services.py', '_safe_divide', 'Защита от отсутствующей или нулевой базы деления')
excerpt(SERVICES+'new_tes_calc_services.py', 12, 35, 'Единицы массы в расчетах новых ТЭС')

h('11.4. Обмен Excel и интерактивные действия', 2)
p('Отчеты ПГ/ЗВ имеют собственные маршруты импорта и выгрузки. Анализ экспортируется без ограничения текущей страницей (per_page=all). Выгрузка итоговых сумм учитывает выбранные уровни и период. Для действующих ТЭС и сводного расчета Excel формируется по вкладкам и годовым блокам. В текущем new_tes_routes.py отдельного маршрута выгрузки новых ТЭС нет; при описании этой страницы нельзя автоматически приписывать ей экспорт действующих ТЭС.')
p('Ввод в разрешенную числовую ячейку передает PATCH с годом, полем и ключами строки. Сервер проверяет пользователя, допустимый лист, вид поля и корректность числа; листы только для просмотра возвращают отказ. Формы решения по пакету и сохранения подсказок используют POST. Тексты подсказок не исполняются как программные формулы и не меняют расчетный алгоритм.')
excerpt_node(SERVICES+'tes_excel_export_services.py', 'build_tes_excel_stream', 'Excel: расчетные вкладки и годовые блоки', limit=33)
excerpt(TEMPLATES+'operating_tes/operating_tes_table.html', 1068, 1089, 'HTML/JavaScript: PATCH разрешенной числовой ячейки')
excerpt(TEMPLATES+'analysis/gis_tes_fuel_comparison.html', 1098, 1118, 'HTML/JavaScript: сохранение параметра анализа')
excerpt_node(ROUTES+'new_tes_routes.py', 'new_tes_update_value', 'Проверки сохранения норматива новых ТЭС', limit=29)
excerpt_node(ROUTES+'ecology_routes.py', 'operating_tes_formulas_reset', 'Сброс только текста подсказки', limit=24)

h('12. Полнота описания модуля «Экология» и источники')
h('12.1. Перечень экранных представлений', 2)
table(['Раздел', 'Представление', 'Адрес или пример'], [(x['section'], x['title'], x['url']) for x in PAGES], [.6, 1.3, 1.7])
h('12.2. Скрытые совместимые вкладки сводного расчета', 2)
legacy = [
    ('operating', 'Действующие ТЭС', 'Показывает расчет действующих ТЭС без добавления новых.'),
    ('new', 'Новые ТЭС: обе категории', 'Суммирует объемы новых ТЭС le100 и gt100 без действующих.'),
    ('new-le100', 'Новые ТЭС le100', 'Показывает отдельную категорию новых ТЭС, сопоставленную с new_lt100.'),
    ('new-gt100', 'Новые ТЭС gt100', 'Показывает отдельную категорию новых ТЭС, сопоставленную с new_ge100.'),
]
for index, (slug, title, description) in enumerate(legacy, 1):
    h(f'12.2.{index}. {title}', 3)
    p(f'Адрес: /ecology/calculation_summary/vsego/{slug}/. {description} Вкладка не выводится в основном списке CALCULATION_SUMMARY_TABS, но доступна по сохраненной ссылке. Общий маршрут calculation_summary, сервис build_calculation_summary_context и HTML operating_tes_table.html совпадают с разделом 7. Используются принятые топливные снимки, NewTesNorm и общие характеристики; отдельная модель скрытой вкладки не создается. Числовые результаты доступны для просмотра.')
excerpt(SERVICES+'calculation_summary_services.py', 16, 29, 'Основные и скрытые совместимые вкладки')
excerpt(SERVICES+'calculation_summary_services.py', 162, 196, 'Выбор источников совместимых сводных представлений')
h('12.3. Маршруты страниц и служебные операции', 2)
routes = []
for route_path in sorted((ROOT / 'app/ecology/routes').glob('*.py')):
    relative = route_path.relative_to(ROOT).as_posix()
    for selected in ast.parse('\n'.join(source(relative))).body:
        if not isinstance(selected, ast.FunctionDef):
            continue
        for decorator in selected.decorator_list:
            if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == 'route'):
                continue
            url = '/ecology' + ast.literal_eval(decorator.args[0])
            methods = next((ast.literal_eval(keyword.value) for keyword in decorator.keywords
                            if keyword.arg == 'methods'), ['GET'])
            routes.append({'methods': methods, 'url': url, 'function': selected.name})
routes.sort(key=lambda item: (item['url'], item['function']))
(OUT / 'routes.json').write_text(json.dumps(routes, ensure_ascii=False, indent=2), encoding='utf-8')
table(['Метод', 'Адрес', 'Обработчик'], [(', '.join(x['methods']), x['url'], x['function']) for x in routes], [.5, 1.7, 1.4])
p('Маршруты верхнего уровня operating_tes/, new_tes/, calculation_summary/ и totals_summary/ перенаправляют к исходному листу. Export, value, import, save и reset являются операциями существующих страниц, а не дополнительными экранными формами. Варианты totals_summary со слешем и без него ведут к одному представлению. Технические HEAD и OPTIONS Flask в число отдельных прикладных операций не включены.')
h('12.4. Проверка и ограничения', 2)
p('Описание отражает работу модуля «Экология» в составе АРМ ГС. В документе приведены его маршруты, модели, сервисы, HTML-шаблоны, JavaScript и экранные формы. Формы импорта, PATCH, сохранения подсказок и решения по пакетам при подготовке документа не отправлялись; данные рабочей БД не изменялись. Научная корректность расчетов отдельно не оценивалась. При подаче заявки заявитель подтверждает официальное название программы, авторов, правообладателя, объем и дату завершения.')

registry_section = doc.add_section(WD_SECTION_START.NEW_PAGE)
registry_section.orientation = WD_ORIENT.LANDSCAPE
registry_section.page_width = Cm(29.7)
registry_section.page_height = Cm(21)
registry_section.top_margin = Cm(1.2)
registry_section.bottom_margin = Cm(1.2)
registry_section.left_margin = Cm(1)
registry_section.right_margin = Cm(1)
registry_section.header_distance = Cm(.5)
registry_section.footer_distance = Cm(.5)
h('12.5. Сквозной реестр экранных представлений', 2)
p('Реестр связывает адрес страницы, обработчик и файл маршрута, модель и таблицу, сервис, HTML/JavaScript, экранное подтверждение и взаимодействие с другими модулями. Для 31 основного представления в отдельной строке указана фактическая связь; еще четыре совместимых адреса используют общий экран сводного расчета. В документ включено 12 снимков основных страниц; имя учетной записи на них замаскировано. Отсутствие номера рисунка означает, что отдельный снимок страницы не включен.')

screenshot_numbers = {item['filename']: item['number'] for item in FIGURES}

def registry_route(record):
    route_path, function_name = record['route']
    selected = node(ROUTES + route_path, function_name)
    route_templates = []
    protected = False
    for decorator in selected.decorator_list:
        if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute) and decorator.func.attr == 'route':
            methods = next((ast.literal_eval(keyword.value) for keyword in decorator.keywords if keyword.arg == 'methods'), ['GET'])
            route_templates.append(f"{', '.join(methods)} /ecology{ast.literal_eval(decorator.args[0])}")
        if getattr(decorator, 'id', None) == 'login_required' or getattr(getattr(decorator, 'func', None), 'id', None) == 'login_required':
            protected = True
    access = 'login_required' if protected else 'права указаны в разделе страницы'
    if record['section'] == '9.1':
        access += '; изменение – can_edit_ecology'
    routes = '; '.join(route_templates) or 'маршрут не найден'
    return f"Blueprint ecology_bp\nПример: {record['url']}\n{routes}\n{ROUTES + route_path}:{selected.lineno}; {function_name}; {access}"

def registry_model(record):
    values = []
    for filename in record['models']:
        path = MODELS + filename
        for model in tree(path).body:
            if not isinstance(model, ast.ClassDef):
                continue
            assignments = {item.targets[0].id: item for item in model.body
                           if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name)}
            if '__tablename__' not in assignments:
                continue
            table_name = ast.literal_eval(assignments['__tablename__'].value)
            values.append(f'{model.name}; {table_name}\n{path}:{model.lineno}')
    return '\n'.join(values) if values else 'Собственной модели нет'

def registry_assets(record):
    filename, first, last = record['html']
    path = TEMPLATES + filename
    content = '\n'.join(source(path))
    scripts = re.findall(r"(?:filename|src)\s*=\s*['\"]([^'\"]+\.js)['\"]", content)
    script_text = ', '.join(dict.fromkeys(scripts)) if scripts else 'отдельный скрипт не указан в шаблоне'
    return f'{path}:{first}–{last}\nJS: {script_text}'

def registry_modules(record):
    text = record.get('interaction', '').lower()
    modules = [name for name, marker in [
        ('Топливо', 'топлив'), ('Генерация', 'генерац'), ('Справочники', 'справочник'),
        ('Электропотребление', 'электропотреб'), ('Экономика', 'эконом'), ('журнал', 'журнал'),
    ] if marker in text]
    section = record['section'].split('.')[0]
    details = {'3': '11.1', '4': '11.1', '5': '11.2', '6': '11.2', '7': '11.2',
               '8': '11.1', '9': '9.1', '10': '10.1'}.get(section, '11')
    return f"{', '.join(modules) if modules else 'внутренняя навигация'}\nсм. раздел {details}"

def registry_row(record):
    figures = [screenshot_numbers[filename] for filename, _ in record.get('screenshots', [])
               if filename in screenshot_numbers]
    screenshot = ', '.join(f'Рисунок {number}' for number in figures) if figures else 'нет отдельного снимка'
    service_file, service_name = record['service']
    service_path = SERVICES + service_file
    service_node = node(service_path, service_name)
    service = f'{service_path}:{service_node.lineno}\n{service_name}()'
    return (f"{record['section']}\n{record['title']}\n{record['url']}", registry_route(record),
            registry_model(record), service, registry_assets(record), screenshot, registry_modules(record))

registry_rows = [registry_row(record) for record in PAGES]
legacy_methods = []
legacy_route_path = ROUTES + 'calculation_summary_routes.py'
legacy_handler = node(legacy_route_path, 'calculation_summary')
legacy_methods = next((ast.literal_eval(keyword.value) for decorator in legacy_handler.decorator_list
                       if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                       and decorator.func.attr == 'route' for keyword in decorator.keywords if keyword.arg == 'methods'), ['GET'])
for index, (slug, title, _) in enumerate(legacy, 1):
    registry_rows.append((f'12.2.{index}\n{title}\n/ecology/calculation_summary/vsego/{slug}/',
                          f"{', '.join(legacy_methods)} /ecology/calculation_summary/<territory_slug>/<sheet_slug>/\ncalculation_summary; login_required",
                          'EcologyFuelSnapshot; NewTesNorm', 'calculation_summary_services.py\nbuild_calculation_summary_context()',
                          'operating_tes_table.html\nобщие scripts шаблона', 'отдельного снимка нет', 'Топливо, Генерация, Справочники\nсм. раздел 11.2'))
registry = table(['ID, страница и URL', 'Методы, обработчик и доступ', 'Модель и таблица', 'Сервис', 'HTML и JavaScript', 'Снимок', 'Связи с модулями'], registry_rows, [2, 2.5, 2.1, 2.1, 2.5, 1.1, 2])
for row in registry.rows:
    for cell in row.cells:
        for paragraph in cell.paragraphs:
            paragraph.paragraph_format.space_after = Pt(0)
            for run in paragraph.runs:
                run.font.size = Pt(6.5)

h('13. Глоссарий', 1)
table(['Термин', 'Значение в документе'], [
    ('АРМ ГС', 'Обозначение программного комплекса в проекте; официальное регистрационное наименование подтверждает заявитель.'),
    ('ГИС ТЭК', 'Государственная информационная система топливно-энергетического комплекса; источник отчетных показателей ПГ и ЗВ.'),
    ('ТЭК', 'Топливно-энергетический комплекс.'),
    ('ТЭС', 'Тепловая электростанция.'),
    ('ПГ / ЗВ', 'Парниковые газы / загрязняющие вещества.'),
    ('Версия БД', 'Выбранный контекст данных; в моделях задается database_version_id.'),
    ('scope', 'Разрез топливного пакета: operating, new_lt100 или new_ge100.'),
    ('Выверенные параметры', 'Параметры анализа, которые пользователь проверяет и корректирует отдельно от исходных строк отчета.'),
    ('ref_uuid', 'Стабильный идентификатор записи справочника для сопоставления логически одинаковых записей между версиями БД.'),
])

doc.save(TARGET)
manifest = dict(document=TARGET.name, base_sha256=hashlib.sha256(BASE.read_bytes()).hexdigest(),
                pages=PAGES, legacy_pages=[item[0] for item in legacy], routes=routes,
                figures=FIGURES, excerpts=EXCERPTS, source_sha256=SOURCES, front_matter_changes=CHANGES)
(OUT / 'verification_manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
print(TARGET)
print('Ecology pages:', len(PAGES), 'legacy:', len(legacy), 'routes:', len(routes), 'figures:', len(FIGURES), 'excerpts:', len(EXCERPTS))
