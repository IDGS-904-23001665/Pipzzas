from flask import Blueprint

seguridad_bp = Blueprint(
    'seguridad',
    __name__,
    static_folder='static',
    static_url_path='/seguridad/static'
)

from . import routes