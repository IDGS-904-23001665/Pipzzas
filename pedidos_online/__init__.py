from flask import Blueprint
pedidos_online_bp = Blueprint('pedidos_online', __name__)
from . import routes