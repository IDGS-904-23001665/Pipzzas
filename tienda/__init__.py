from flask import Blueprint

tienda_bp = Blueprint('tienda', __name__)

from . import routes