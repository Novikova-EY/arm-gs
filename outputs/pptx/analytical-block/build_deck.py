from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

HERE = Path(__file__).resolve().parent
LAYOUT_MAP = {}  # Индекс слайда (1–6): индекс макета из консоли.
# При необходимости замените на цвета вашей темы. Используются ссылки на тему.
COLOR_CODE_SLICE = TC.ACCENT_1
COLOR_MODEL = TC.ACCENT_4
COLOR_CAPTION = TC.TEXT_1
COLOR_BADGE_MODEL = TC.ACCENT_4
BODY_TYPES = {PP_PLACEHOLDER.BODY, PP_PLACEHOLDER.OBJECT}
TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.VERTICAL_TITLE}
TITLES = (
    '18 пакетов приложения работают на общей платформе',
    '54 направленные зависимости связывают модули',
    'До 108 000 значений мощности на один расчетный срез',
    '18 минут от загрузки данных до отчета',
    'p95 построения свода снижается с 8,0 до 3,2 с',
    'Один новый показатель: 7 компонентов и 12 рабочих дней',
)
EDGES = ((1, 3), (2, 3), (3, 4))  # Только три связи, заданные в примере.


def has_title(layout):
    return any(p.placeholder_format.type in TITLE_TYPES for p in layout.placeholders)


def choose_layout(prs, number, kind):
    layouts = prs.slide_layouts
    if number in LAYOUT_MAP:
        return layouts[LAYOUT_MAP[number]]
    # Сначала OOXML-тип, затем имена: тип не зависит от языка PowerPoint.
    # Blank подходит, только если его собственный макет имеет заголовок.
    types = {'text': ('obj', 'tx'), 'pair': ('twoObj', 'titleOnly'),
             'scheme': ('blank', 'titleOnly')}
    names = {'obj': {'title and content', 'заголовок и объект'},
             'twoObj': {'two content', 'два объекта'},
             'titleOnly': {'title only', 'только заголовок'},
             'blank': {'blank', 'пустой слайд'}}
    for key in (*types[kind], 'titleOnly'):
        for layout in layouts:
            if has_title(layout) and (
                layout._element.get('type') == key
                or layout.name.casefold() in names.get(key, set())
            ):
                return layout
    # TODO: если нет Title Only, добавьте «Только заголовок» в шаблон вручную.
    return next((l for l in layouts if has_title(l)), layouts[0])


def coords(prs, x, y, w, h):
    return tuple(round(n * s) for n, s in zip((x, y, w, h),
                 (prs.slide_width, prs.slide_height) * 2))


def write(tf, text, size=11, color=TC.TEXT_1, center=False, italic=False):
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Pt(3)
    tf.margin_top = tf.margin_bottom = Pt(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, line in enumerate(text.split('\n')):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_before = p.space_after = Pt(0)
        p.alignment = PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
        run = p.add_run()
        run.text = line
        run.font.size, run.font.italic = Pt(size), italic
        run.font.color.theme_color = color


def box(prs, slide, bounds, text, size=11, color=TC.TEXT_1, italic=False):
    shape = slide.shapes.add_textbox(*coords(prs, *bounds))
    write(shape.text_frame, text, size, color, italic=italic)
    return shape


def shape(prs, slide, kind, bounds, fill, text='', size=10):
    obj = slide.shapes.add_shape(kind, *coords(prs, *bounds))
    obj.fill.solid()
    obj.fill.fore_color.theme_color = fill
    obj.line.fill.background()
    if text:
        write(obj.text_frame, text, size, TC.BACKGROUND_1, center=True)
    return obj


def add_card(prs, slide, bounds, text, color=COLOR_CODE_SLICE):
    return shape(prs, slide, MSO_SHAPE.ROUNDED_RECTANGLE, bounds, color, text, 11)


def add_badge_model(prs, slide, x, y):
    return shape(prs, slide, MSO_SHAPE.ROUNDED_RECTANGLE,
                 (x, y, .103, .039), COLOR_BADGE_MODEL, 'МОДЕЛЬ', 10)


def add_source_caption(prs, slide, text):
    box(prs, slide, (.045, .878, .91, .05), text, 10, COLOR_CAPTION, italic=True)


def add_table(prs, slide, bounds, rows, size=10):
    table = slide.shapes.add_table(len(rows), len(rows[0]), *coords(prs, *bounds)).table
    table.first_row = table.horz_banding = False
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.margin_left = cell.margin_right = Pt(0)
            cell.margin_top = cell.margin_bottom = Pt(0)
            cell.fill.solid()
            cell.fill.fore_color.theme_color = COLOR_MODEL if r == 0 else TC.BACKGROUND_1
            write(cell.text_frame, value, size, TC.BACKGROUND_1 if r == 0 else TC.TEXT_1,
                  center=True)
            cell.text_frame.margin_left = cell.text_frame.margin_right = Pt(0)
    return table


def add_table_matrix(prs, slide):
    headers = ['→'] + [str(n) for n in range(1, 19)]
    table = add_table(prs, slide, (.045, .265, .49, .52),
                      [headers] + [[h] + [''] * 18 for h in headers[1:]], size=9)
    for i in range(1, 19):
        for cell in (table.cell(0, i), table.cell(i, 0)):
            cell.fill.fore_color.theme_color = COLOR_CODE_SLICE if i <= 11 else COLOR_MODEL
            cell.text_frame.word_wrap = False
    for r, c in EDGES:
        table.cell(r, c).fill.fore_color.theme_color = COLOR_MODEL
    return table


def arrow(prs, slide, x1, y1, x2, y2):
    conn = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,
                                     *coords(prs, x1, y1, x2, y2))
    conn.line.color.theme_color = COLOR_MODEL
    # tailEnd – наконечник в конечной точке линии в DrawingML.
    end = OxmlElement('a:tailEnd')
    end.set('type', 'triangle')
    conn._element.spPr.get_or_add_ln().append(end)


def add_timeline(prs, slide, bounds, durations, labels, highlight=()):
    x, y, width, height = bounds
    for i, (duration, label) in enumerate(zip(durations, labels)):
        w = width * duration / sum(durations)
        fill = COLOR_MODEL if i in highlight else TC.ACCENT_3
        shape(prs, slide, MSO_SHAPE.RECTANGLE, (x, y, w, height), fill, label)
        x += w


def add_bar_chart(prs, slide, bounds):
    data = CategoryChartData()
    data.categories = ('Список станций', 'Свод по ОЭС', 'XLSX')
    data.add_series('До', (2.4, 8.0, 12.0), '0.0')
    data.add_series('После', (1.5, 3.2, 9.0), '0.0')
    chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED,
                                   *coords(prs, *bounds), data).chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.font.size = Pt(10)
    chart.category_axis.reverse_order = True
    chart.category_axis.tick_labels.font.size = Pt(10)
    chart.value_axis.minimum_scale = 0
    chart.value_axis.tick_labels.font.size = Pt(10)
    for series, color in zip(chart.series, (TC.ACCENT_3, COLOR_MODEL)):
        series.format.fill.solid()
        series.format.fill.fore_color.theme_color = color


def make_slides(prs):
    kinds = ('text', 'pair', 'scheme', 'pair', 'pair', 'scheme')
    for n, (title, kind) in enumerate(zip(TITLES, kinds), 1):
        s = prs.slides.add_slide(choose_layout(prs, n, kind))
        if s.shapes.title is not None:
            s.shapes.title.text = title
        else:
            # TODO: добавьте заголовок в используемый макет шаблона вручную.
            box(prs, s, (.045, .035, .91, .13), title, 21)
        if n == 1:
            body = next((p for p in s.placeholders if p.placeholder_format.type in BODY_TYPES), None)
            if body is not None:
                body.left, body.top, body.width, body.height = coords(prs, .045, .22, .91, .09)
                body.text = 'Масштаб приложения'
            for i, text in enumerate(('18 пакетов\n11 предметных + 7 общих', '393 HTML-формы',
                                      '174 шаблона страниц', '40 реализаций XLSX-экспорта')):
                add_card(prs, s, (.045 + .23 * i, .33, .216, .155), text)
            add_badge_model(prs, s, .045, .52)
            add_card(prs, s, (.165, .50, .79, .14),
                     'Общие компоненты: справочники 9/11 · версии базы 8/11 · выгрузка 6/11\nГруппы пересекаются', COLOR_MODEL)
            add_badge_model(prs, s, .045, .675)
            add_card(prs, s, (.165, .655, .79, .112),
                     'Медианы: список станций 0,8 с · карточка 1,3 с · XLSX на 20 тыс. строк 9,6 с', COLOR_MODEL)
            takeaway = 'Изменение общего справочника требует проверки нескольких предметных разделов.'
            source = 'Кодовый срез: пакеты, формы, шаблоны и экспорты. Пересечения и время – модель, не замеры.'
        elif n == 2:
            add_badge_model(prs, s, .045, .22)
            box(prs, s, (.154, .215, .386, .045), 'Матрица: строки → столбцы; пусто = не задано', 10)
            add_table_matrix(prs, s)
            add_badge_model(prs, s, .56, .22)
            box(prs, s, (.56, .263, .395, .105), '54 связи · 3 исходящие на пакет\n17,6% плотности (54 из 306)\n20 из 48 сценариев (41,7%) затрагивают 4+ модуля')
            for a in ((.745,.414,.778,.478), (.745,.523,.778,.478), (.865,.531,.865,.553)):
                arrow(prs, s, *a)
            for x, y, t in ((.56,.374,'1 Генерация'), (.56,.483,'2 Нагрузки\nи спрос'),
                             (.778,.439,'3 Балансы'), (.778,.553,'4 Рациональная\nструктура')):
                add_card(prs, s, (x, y, .185 if x == .56 else .177, .087), t, COLOR_MODEL)
            box(prs, s, (.56, .658, .395, .12),
                'Медианы: справочник 60 мс, расчетный запрос 310 мс.\nРегрессия после изменения схемы: 2 рабочих дня.', 10)
            takeaway = 'Матрица: 1–11 предметные, 12–18 общие пакеты. Отмечены только связи из примера.'
            source = 'Кодовый срез: число пакетов. Карта, сценарии и время – модель, не замеры.'
        elif n == 3:
            add_card(prs, s, (.045,.225,.44,.095), '183 табличные ORM-модели')
            add_card(prs, s, (.515,.225,.44,.095), '2 296 полей схемы, включая служебные')
            add_badge_model(prs, s, .045, .35)
            box(prs, s, (.165,.335,.79,.092),
                '2 400 агрегатов × 15 лет × 3 вида мощности = до 108 000 значений\nАгрегаты сгруппированы по 620 станциям', 12)
            for i, label in enumerate(('Агрегат','Станция','Территория','Энергосистема','Свод')):
                x = .045 + .184 * i
                if i:
                    arrow(prs, s, x - .022, .502, x, .502)
                add_card(prs, s, (x,.452,.162,.10), label)
            add_badge_model(prs, s, .045, .592)
            box(prs, s, (.165,.583,.79,.06), 'Прогон 5 мин 20 с · на агрегацию приходится 59,4%')
            add_timeline(prs, s, (.045,.66,.91,.106), (80,190,50),
                         ('Проверка\n1 мин 20 с','Агрегация · 3 мин 10 с','Запись\n50 с'), (1,))
            takeaway = 'На каждом уровне сохраняется контекст: год, версия базы и вид мощности.'
            source = 'Кодовый срез: ORM-модели и поля. Объем и время прогона – модель, не замеры.'
        elif n == 4:
            add_badge_model(prs, s, .045, .225)
            box(prs, s, (.16,.215,.795,.061), '6 блоков · 4 контрольные точки · 2 результата: срез и XLSX')
            table = add_table(prs, s, (.045,.30,.43,.45), (
                ('Этап','Время','Доля'), ('Загрузка','3 мин','16,7%'),
                ('Сверка структуры','4 мин','22,2%'), ('Расчет и запись','7 мин','38,9%'),
                ('Сверка и XLSX','4 мин','22,2%'), ('Итого','18 мин','100%')))
            for col, w in zip(table.columns, (.215,.105,.11)):
                col.width = round(w * prs.slide_width)
            labels = ('Обмен','Справочники','Генерация','Нагрузки и спрос','Балансы','Экспорт')
            for i, (label, start, stop) in enumerate(zip(labels, (0,3,7,7,7,14), (3,7,14,14,14,18))):
                y = .305 + i * .057
                box(prs, s, (.49,y,.17,.05), label, 10)
                shape(prs, s, MSO_SHAPE.RECTANGLE,
                      (.666 + .264 * start / 18, y + .010, .264 * (stop-start) / 18, .029), COLOR_MODEL)
            for i, minute in enumerate((3,7,7,18)):
                shape(prs, s, MSO_SHAPE.DIAMOND,
                      (.657 + .264 * minute / 18, .312 + .057 * (0,1,3,5)[i], .019,.037), COLOR_CODE_SLICE)
            box(prs, s, (.49,.665,.465,.095), '◆ Формат · коды · полнота · согласованность итогов', 10)
            takeaway = '11 из 18 минут уходят на загрузку, проверки и выпуск отчета, а не на расчет и запись.'
            source = 'Условный прогон без ручного исправления ошибок; время и доли не измерялись.'
        elif n == 5:
            add_badge_model(prs, s, .045, .22)
            box(prs, s, (.16,.208,.795,.075),
                '30 одновременных пользователей · 10 тыс. запусков операции на вариант\nОдинаковые данные, настройки стенда и доля повторных запросов', 10)
            add_bar_chart(prs, s, (.045,.295,.48,.465))
            s.notes_slide.notes_text_frame.text = (
                'Свод переиспользуется при совпадении версии базы, периода и фильтров. '
                'p95 – время, в которое укладываются 95% запусков. CPU – медиана.'
            )
            add_table(prs, s, (.545,.30,.41,.225), (
                ('p95, с','До','После','Сокр.'), ('Список','2,4','1,5','37,5%'),
                ('Свод','8,0','3,2','60%'), ('XLSX','12,0','9,0','25%')))
            add_card(prs, s, (.545,.555,.41,.088), 'Запросы к БД: 24 → 9 (−62,5%)', COLOR_MODEL)
            add_card(prs, s, (.545,.662,.41,.088), 'CPU БД: 68% → 46% (−22 п. п.)', COLOR_MODEL)
            takeaway = 'Свод ускоряется в 2,5 раза, XLSX – в 1,33 раза: формирование файла сохраняется.'
            source = 'Условия и показатели «до / после» – модель, не нагрузочные замеры.'
        else:
            add_badge_model(prs, s, .045, .22)
            box(prs, s, (.16,.21,.795,.092),
                'Новый показатель электроемкости: 26 тестовых сценариев, из них 9 сквозных (34,6%)\n2 репетиции миграции на копии базы')
            for i, label in enumerate(('Импорт','Единицы','Схема БД','Формула','Форма','Свод','XLSX')):
                add_card(prs, s, (.045 + .132*i,.352,.118,.10), label, COLOR_MODEL)
            box(prs, s, (.045,.466,.91,.067),
                'Импорт и единицы → хранение → расчет → форма, свод и XLSX')
            add_badge_model(prs, s, .045, .543)
            box(prs, s, (.16,.535,.795,.059), '12 рабочих дней · проверки, приемка и выпуск: 6 дней (50%)')
            add_timeline(prs, s, (.045,.618,.91,.14), (2,4,4,2),
                         ('Анализ\n2 дня','Реализация и миграция\n4 дня',
                          'Регрессия и сверка\n4 дня','Приемка и\nвыпуск · 2 дня'), (2,3))
            takeaway = 'Значение сверяют в форме, своде и XLSX за тот же период и в той же версии базы.'
            source = 'Состав изменений, тесты и сроки – иллюстративная оценка, не статистика релизов.'
        box(prs, s, (.045, .797, .91, .07), takeaway, 11)
        add_source_caption(prs, s, source)


def main():
    try:
        with (HERE / 'template.pptx').open('rb') as template:
            prs = Presentation(template)
    except FileNotFoundError:
        print('Положите template.pptx рядом со скриптом. Используется стандартная тема.')
        prs = Presentation()
        prs.slide_height = round(prs.slide_width * 9 / 16)

    for i, layout in enumerate(prs.slide_layouts):
        placeholders = [(p.placeholder_format.idx, p.placeholder_format.type.name, p.name)
                        for p in layout.placeholders]
        print(f'{i}: {layout.name} | {placeholders}')

    # Убираем демонстрационные страницы только из выходной копии, сохраняя макеты.
    # У python-pptx нет публичного метода удаления слайда.
    slide_ids = prs.slides._sldIdLst
    for slide_id in list(slide_ids):
        prs.part.drop_rel(slide_id.get(qn('r:id')))
        slide_ids.remove(slide_id)
    make_slides(prs)
    output = HERE / 'analytical_block.pptx'
    prs.save(str(output))
    print(f'Сохранено: {output}')


if __name__ == '__main__':
    main()
