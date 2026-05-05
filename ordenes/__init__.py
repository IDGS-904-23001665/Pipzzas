from flask import Blueprint

ordenes_bp = Blueprint('ordenes', __name__)

from . import routes