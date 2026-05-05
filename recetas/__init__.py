from flask import Blueprint

recetas_bp = Blueprint('recetas', __name__)

from . import routes