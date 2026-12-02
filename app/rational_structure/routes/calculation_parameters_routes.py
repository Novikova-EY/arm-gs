from decimal import Decimal, InvalidOperation

from flask import abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from sqlalchemy.exc import SQLAlchemyError

from app.common.services.database_version_filter import get_current_db_version_id
from app.common.services.help_services import format_decimal_for_display
from app.extensions import db
from app.logs.services.logging_service import log_to_db
from app.rational_structure.access import can_edit_rational_structure, rational_structure_edit_required
from app.rational_structure.routes import rational_structure_module_bp
from app.rational_structure.services.calculation_parameters_services import (
    PARAMETERS,
    TECHNOLOGY_COST_FACTORS,
    build_calculation_parameters_context,
    create_calculation,
    populate_calculation_technology_field,
    save_calculation_parameter,
    save_calculation_parameters,
    save_calculation_table_cell,
    _technology_modernization_cost_for_row,
)
from app.rational_structure.services.calculation_technology_export_services import (
    export_calculation_technologies_to_excel,
)
from app.rational_structure.services.calculation_technology_columns import TECHNOLOGY_DISPLAY_DIGITS


FUNCTIONAL_FIELD_LABELS = {
    "maximum": "Предельное значение",
    "status": "Статус",
}
ZONE_FIELD_LABELS = {
    "damage_price": "Цена ущерба",
    "slope": "Кнакл.",
    "forward_limit": "МДП(пр)",
    "reverse_limit": "МДП(обр)",
}


def _normalized_value(value):
    if value is None or value == "":
        return ""
    try:
        return format(Decimal(str(value).strip().replace(",", ".")).normalize(), "f")
    except (InvalidOperation, ValueError):
        return str(value).strip()


def _audit_cell_info(context, payload):
    table = payload.get("table")
    field = payload.get("field")
    try:
        row_id = int(payload.get("row_id"))
    except (TypeError, ValueError):
        return None

    if table == "functional":
        row = next((item for item in context["functional_rows"] if item["id"] == row_id), None)
        if row is None or field not in FUNCTIONAL_FIELD_LABELS:
            return None
        return (
            FUNCTIONAL_FIELD_LABELS[field],
            row.get(field),
            f"функционал №{row['number']} ({row['name']})",
            "Функционалы",
        )

    if table == "zone":
        row = next((item for item in context["zone_rows"] if item["id"] == row_id), None)
        if row is None or field not in ZONE_FIELD_LABELS:
            return None
        return ZONE_FIELD_LABELS[field], row.get(field), f"энергозона {row['number']}", "Энергозоны"

    if table == "transfer_cell":
        for section in context["transfer_rows"]:
            for zone_id, cell in section["cells"].items():
                if cell["id"] == row_id and field == "membership":
                    zone = next((item for item in context["energy_zones"] if item.id == zone_id), None)
                    zone_number = zone.number if zone else str(zone_id)
                    return (
                        "Принадлежность к МСК",
                        cell["membership"],
                        f"сечение {section['name']}, энергозона {zone_number}",
                        "Матрица МСК и МДП",
                    )
        return None

    if table == "technology":
        row = next((item for item in context["technology_rows"] if item["id"] == row_id), None)
        if row is None:
            return None
        if field == "technology_number":
            return "Тип №", row["technology_number"], f"технология {row['name']}, энергозона {row['zone_number']}", "Технологии"
        column_label = dict(context["technology_columns"]).get(field)
        if column_label is None:
            return None
        return (
            column_label,
            row["audit_numeric_values"].get(field, ""),
            f"технология {row['name']}, энергозона {row['zone_number']}",
            "Технологии",
        )

    return None


def _log_calculation_change(context, label, old_value, new_value, *, location=None, table_name=None):
    if _normalized_value(old_value) == _normalized_value(new_value):
        return
    calculation = context["calculation"]
    details = [f"расчет №{calculation.number} (id={calculation.id})"]
    if table_name:
        details.append(f"таблица={table_name}")
    if location:
        details.append(f"строка={location}")
    details.extend((f"поле={label}", f"было={old_value}", f"стало={new_value}"))
    if context.get("version_id") is not None:
        details.append(f"версия БД id={context['version_id']}")
    log_to_db(
        current_user.username,
        f"Изменено значение расчета: {label}",
        "; ".join(details),
        entity_type="rational_structure",
        entity_id=calculation.id,
    )


def _render_parameters(context, *, form, can_edit, status=200):
    return render_template(
        "rational_structure/calculation_parameters.html",
        **context,
        form=form,
        can_edit=can_edit,
    ), status


def _check_database_version(version_id):
    if request.form.get("database_version_id", "") != ("" if version_id is None else str(version_id)):
        flash("Версия базы данных изменилась. Обновите страницу и повторите действие.", "danger")
        return False
    return True


@rational_structure_module_bp.route("/calculation_parameters/technology_export", methods=["GET"])
@login_required
def export_calculation_technologies():
    version_id = get_current_db_version_id()
    selected_id = request.args.get("calculation_id", type=int)
    if "calculation_id" in request.args and selected_id is None:
        abort(400, "Некорректный номер расчета.")
    try:
        context = build_calculation_parameters_context(version_id, selected_id)
    except ValueError as exc:
        abort(404, str(exc))
    if selected_id is not None and context["calculation"].id != selected_id:
        return redirect(url_for(
            "rational_structure_module_bp.export_calculation_technologies",
            calculation_id=context["calculation"].id,
        ))

    excel_file = export_calculation_technologies_to_excel(context)
    return send_file(
        excel_file,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"Технологии_расчет_{context['calculation'].number}.xlsx",
    )


@rational_structure_module_bp.route("/calculation_parameters", methods=["GET", "POST"])
@login_required
def calculation_parameters():
    can_edit = can_edit_rational_structure()
    if request.method == "POST" and not can_edit:
        if request.is_json:
            return jsonify(ok=False, error="Недостаточно прав для редактирования параметров."), 403
        abort(403)
    version_id = get_current_db_version_id()
    selected_id = request.args.get("calculation_id", type=int)
    if "calculation_id" in request.args and selected_id is None:
        abort(400, "Некорректный номер расчета.")
    try:
        context = build_calculation_parameters_context(
            version_id, selected_id, refresh_automatic_values=not request.is_json,
        )
    except ValueError as exc:
        abort(404, str(exc))

    if selected_id is not None and context["calculation"].id != selected_id:
        if request.method == "GET":
            return redirect(url_for(
                "rational_structure_module_bp.calculation_parameters",
                calculation_id=context["calculation"].id,
            ))
        if request.is_json:
            return jsonify(ok=False, error="Расчет не найден для текущей версии базы данных."), 409
        abort(404, "Расчет не найден для текущей версии базы данных.")

    form = FlaskForm()
    if request.method == "POST" and request.is_json:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(ok=False, error="Некорректные данные параметра."), 400
        expected_version = "" if version_id is None else str(version_id)
        if str(payload.get("database_version_id", "")) != expected_version:
            return jsonify(ok=False, error="Версия базы данных изменилась. Обновите страницу."), 409
        if payload.get("action") == "populate_technology_field":
            field = payload.get("field")
            try:
                values = populate_calculation_technology_field(
                    version_id,
                    context["calculation"].id,
                    field,
                    current_user.username,
                )
            except ValueError as exc:
                return jsonify(ok=False, error=str(exc)), 400
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Не удалось сформировать значения колонки технологий")
                return jsonify(ok=False, error="Не удалось сформировать значения. Повторите попытку."), 500
            log_to_db(
                current_user.username,
                "Автоматически заполнена колонка таблицы технологий",
                f"расчет №{context['calculation'].number}; поле {field}; ячеек: {len(values)}",
                entity_type="rational_structure",
                entity_id=context["calculation"].id,
            )
            return jsonify(ok=True, values=values, count=len(values))

        audit_info = (
            _audit_cell_info(context, payload)
            if "table" in payload
            else next((
                (
                    definition["label"],
                    (context["values"] if definition in PARAMETERS else context["coefficient_values"]).get(definition["key"]),
                    "параметры оптимизации" if definition in PARAMETERS else "Коэффициент удорожания",
                    "Параметры оптимизации" if definition in PARAMETERS else "Коэффициент удорожания",
                )
                for definition in (*PARAMETERS, *TECHNOLOGY_COST_FACTORS)
                if definition["key"] == payload.get("parameter_key")
            ), None)
        )
        try:
            if "table" in payload:
                value = save_calculation_table_cell(
                    version_id,
                    context["calculation"].id,
                    payload.get("table"),
                    payload.get("row_id"),
                    payload.get("field"),
                    payload.get("value"),
                    current_user.username,
                )
            else:
                value = save_calculation_parameter(
                    version_id,
                    context["calculation"].id,
                    payload.get("parameter_key"),
                    payload.get("value"),
                    current_user.username,
                )
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Ошибка автосохранения параметра расчета рациональной структуры")
            return jsonify(ok=False, error="Не удалось сохранить параметр. Повторите попытку."), 500
        if audit_info:
            label, old_value, location, table_name = audit_info
            _log_calculation_change(
                context,
                label,
                old_value,
                value,
                location=location,
                table_name=table_name,
            )
        response = {"ok": True, "value": value}
        if payload.get("table") == "technology" and payload.get("field") == "capital_cost":
            technology = next(
                (
                    row for row in context["calculation"].technologies
                    if row.id == int(payload.get("row_id"))
                ),
                None,
            )
            if technology and not (technology.numeric_values or {}).get("modernization_cost_manual"):
                modernization_cost = _technology_modernization_cost_for_row(version_id, technology)
                display_value = "" if modernization_cost is None else format_decimal_for_display(
                    modernization_cost,
                    digits=0 if modernization_cost == 0 else TECHNOLOGY_DISPLAY_DIGITS["modernization_cost"],
                ).replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
                response["updates"] = {"modernization_cost": display_value}
        return jsonify(response)

    if request.method == "POST":
        if not form.validate_on_submit():
            flash("Не удалось проверить форму. Обновите страницу и повторите сохранение.", "danger")
            return _render_parameters(context, form=form, can_edit=can_edit, status=400)
        if not _check_database_version(version_id):
            return redirect(url_for("rational_structure_module_bp.calculation_parameters",
                                    calculation_id=context["calculation"].id))
        try:
            calculation = save_calculation_parameters(
                version_id, context["calculation"].id, request.form, current_user.username,
            )
        except ValueError as exc:
            flash(str(exc), "danger")
            context["values"] = {
                definition["key"]: request.form.get(f"parameter_{definition['key']}", "")
                for definition in PARAMETERS
            }
            for row in context["rows"]:
                row["value"] = context["values"][row["key"]]
            return _render_parameters(context, form=form, can_edit=can_edit, status=400)
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Ошибка сохранения параметров расчета рациональной структуры")
            flash("Данные не сохранены из-за ошибки базы данных. Повторите попытку позже.", "danger")
            return _render_parameters(context, form=form, can_edit=can_edit, status=500)
        for definition in PARAMETERS:
            key = definition["key"]
            _log_calculation_change(
                context,
                definition["label"],
                context["values"].get(key),
                request.form.get(f"parameter_{key}"),
                location="параметры оптимизации",
                table_name="Параметры оптимизации",
            )
        flash("Параметры расчета сохранены.", "success")
        return redirect(url_for("rational_structure_module_bp.calculation_parameters",
                                calculation_id=calculation.id))

    return _render_parameters(context, form=form, can_edit=can_edit)


@rational_structure_module_bp.route("/calculation_parameters/new", methods=["POST"])
@login_required
@rational_structure_edit_required
def create_calculation_parameters():
    form = FlaskForm()
    if not form.validate_on_submit():
        flash("Не удалось проверить форму. Обновите страницу и повторите действие.", "danger")
        return redirect(url_for("rational_structure_module_bp.calculation_parameters"))

    version_id = get_current_db_version_id()
    if not _check_database_version(version_id):
        return redirect(url_for("rational_structure_module_bp.calculation_parameters"))
    try:
        calculation = create_calculation(version_id, current_user.username)
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Ошибка создания расчета рациональной структуры")
        flash("Не удалось создать расчет из-за ошибки базы данных.", "danger")
        return redirect(url_for("rational_structure_module_bp.calculation_parameters"))

    log_to_db(
        current_user.username,
        "Создан расчет рациональной структуры",
        f"расчет №{calculation.number} (id={calculation.id}); на основе расчета №{calculation.number - 1}; версия БД id={version_id}",
        entity_type="rational_structure",
        entity_id=calculation.id,
    )
    flash(
        f"Создан расчет №{calculation.number} на основе предыдущего расчета. "
        "Строки таблицы «Технологии» сформируются из справочников при открытии расчета; "
        "сейчас автоматически заполняются названия и энергозоны.",
        "success",
    )
    return redirect(url_for("rational_structure_module_bp.calculation_parameters",
                            calculation_id=calculation.id))
