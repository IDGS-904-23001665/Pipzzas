from flask import Blueprint

producto_terminado_bp = Blueprint('producto_terminado', __name__)

from . import routes