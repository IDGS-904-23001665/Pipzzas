from flask import Blueprint

repartidores_bp = Blueprint('repartidores', __name__)

from . import routes