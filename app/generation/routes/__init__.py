from flask import Blueprint

generation_bp = Blueprint('generation_bp', __name__)

# Импортируем модули с маршрутами
from .generation_routes import *
from .lcoe_routes import *
from .lcoe_calculation_parameters_routes import *

