from flask import Blueprint

from app.rational_structure.access import (
    can_edit_rational_structure,
    can_edit_technical_inspection_codes,
)

rational_structure_module_bp = Blueprint("rational_structure_module_bp", __name__)

@rational_structure_module_bp.app_context_processor
def rational_structure_permissions():
    return {
        "can_edit_rational_structure": can_edit_rational_structure,
        "can_edit_technical_inspection_codes": can_edit_technical_inspection_codes,
    }


from . import daily_graph_routes  # noqa: E402, F401
from . import technical_characteristic_routes  # noqa: E402, F401
from . import territory_data_routes  # noqa: E402, F401
from . import territory_cell_routes  # noqa: E402, F401
from . import equipment_runtime_routes  # noqa: E402, F401
from . import marginal_price_routes  # noqa: E402, F401
from . import calculation_parameters_routes  # noqa: E402, F401
from . import calculated_values_routes  # noqa: E402, F401
