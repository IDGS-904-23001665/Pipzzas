from flask import Blueprint

costo_utilidad_bp = Blueprint(
    'costo_utilidad',
    __name__,
    template_folder='../templates'
)

from costo_utilidad import routes