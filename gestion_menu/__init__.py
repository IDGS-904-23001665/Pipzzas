from flask import Blueprint
gestion_menu_bp = Blueprint('gestion_menu', __name__)
from . import routes