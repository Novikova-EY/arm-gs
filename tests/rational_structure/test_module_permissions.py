import pytest

from app.auth.models.role_model import Role
from app.auth.models.user_model import User
from app.auth.role_codes import (
    RATIONAL_STRUCTURE_ADMIN, RATIONAL_STRUCTURE_EDITOR, RATIONAL_STRUCTURE_READER,
)
from app.generation.routes.rational_structure import rational_structure_bp
from app.rational_structure.services.technical_characteristic_import_services import (
    import_technical_characteristics,
)
from test_technical_characteristics import database, http_client, workbook_bytes


@pytest.mark.parametrize("role", [None, RATIONAL_STRUCTURE_READER, "generation-admin", "generation-editor", "admin"])
def test_read_only_users_cannot_call_any_write_endpoint(http_client, role):
    client, user = http_client
    user.role_names = [role] if role else []
    client.application.register_blueprint(rational_structure_bp, url_prefix="/rational_structure")
    assert client.get("/rational_structure/").status_code == 200

    for path in (
        "calculation_parameters", "calculation_parameters/new", "territory_inputs",
        "equipment_runtime/import", "marginal_price/import", "technical_characteristics/import",
        "api/upload_and_update_machines",
    ):
        assert client.post(f"/rational_structure/{path}", json={}).status_code == 403, path
    for path in ("territory_inputs/cell",):
        assert client.patch(f"/rational_structure/{path}", json={}).status_code == 403, path


@pytest.mark.parametrize("role", ["generation-admin", "generation-editor"])
def test_generation_roles_can_edit_machine_ids_and_inspection_codes_only(http_client, role):
    client, user = http_client
    user.role_names = [role]
    client.application.register_blueprint(rational_structure_bp, url_prefix="/rational_structure")
    import_technical_characteristics(workbook_bytes(), 1, "tester", report_year=2023)
    page = client.get("/rational_structure/technical_characteristics")
    assert page.status_code == 200
    assert b'class="form-control form-control-sm machine-id-input"' in page.data
    assert b'id="rsImportForm"' not in page.data

    response = client.patch(
        "/rational_structure/technical_characteristics/save_technical_inspection_code",
        json={},
    )
    assert response.status_code == 400  # Authenticated and rejected only by payload validation.
    response = client.patch(
        "/rational_structure/technical_characteristics/save_machine_id", json={},
    )
    assert response.status_code == 400  # Authenticated and rejected only by payload validation.
    assert client.post(
        "/rational_structure/technical_characteristics/import", json={},
    ).status_code == 403


@pytest.mark.parametrize("role", [None, RATIONAL_STRUCTURE_READER, "admin"])
def test_non_edit_roles_cannot_edit_machine_ids_or_inspection_codes(http_client, role):
    client, user = http_client
    user.role_names = [role] if role else []
    client.application.register_blueprint(rational_structure_bp, url_prefix="/rational_structure")

    for field in ("save_machine_id", "save_technical_inspection_code"):
        response = client.patch(
            f"/rational_structure/technical_characteristics/{field}", json={},
        )
        assert response.status_code == 403, field


@pytest.mark.parametrize("role", [RATIONAL_STRUCTURE_EDITOR, RATIONAL_STRUCTURE_ADMIN, "superadmin"])
def test_write_roles_can_see_import_and_pass_the_server_guard(http_client, role):
    client, user = http_client
    user.role_names = [role]
    page = client.get("/rational_structure/technical_characteristics")
    assert page.status_code == 200
    assert b'id="rsImportForm"' in page.data

    response = client.patch("/rational_structure/technical_characteristics/save_machine_id", data="invalid")
    assert response.status_code == 400  # Input validation after the permission check.


def test_module_admin_does_not_get_admin_privileges_in_other_modules():
    user = User(roles=[Role(name=RATIONAL_STRUCTURE_ADMIN)])
    assert not user.has_admin
    assert not user.is_admin
    user.roles.append(Role(name="generation-admin"))
    assert user.has_admin  # Existing role keeps its previous behavior.


def test_superadmin_is_the_exact_global_admin_role():
    superadmin = User(roles=[Role(name="superadmin")])
    assert superadmin.is_admin
    assert superadmin.has_admin

    generation_admin = User(roles=[Role(name="generation-admin")])
    assert not generation_admin.is_admin
    assert generation_admin.has_admin
