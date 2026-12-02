from flask_login import current_user

from app.auth.role_codes import RATIONAL_STRUCTURE_WRITE_ROLES
from app.auth.routes.decorators import roles_required


GENERATION_EDIT_ROLES = frozenset({"generation-admin", "generation-editor"})
TECHNICAL_INSPECTION_CODE_EDIT_ROLES = RATIONAL_STRUCTURE_WRITE_ROLES | GENERATION_EDIT_ROLES
MACHINE_ID_EDIT_ROLES = RATIONAL_STRUCTURE_WRITE_ROLES | GENERATION_EDIT_ROLES

rational_structure_edit_required = roles_required(RATIONAL_STRUCTURE_WRITE_ROLES)
technical_inspection_code_edit_required = roles_required(
    TECHNICAL_INSPECTION_CODE_EDIT_ROLES
)
machine_id_edit_required = roles_required(MACHINE_ID_EDIT_ROLES)


def can_edit_rational_structure():
    return current_user.is_authenticated and not RATIONAL_STRUCTURE_WRITE_ROLES.isdisjoint(current_user.role_names)


def can_edit_technical_inspection_codes():
    return current_user.is_authenticated and not TECHNICAL_INSPECTION_CODE_EDIT_ROLES.isdisjoint(
        current_user.role_names
    )


def can_edit_machine_ids():
    return current_user.is_authenticated and not MACHINE_ID_EDIT_ROLES.isdisjoint(
        current_user.role_names
    )
