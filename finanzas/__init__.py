from flask import Blueprint

finanzas_bp = Blueprint('finanzas', __name__, template_folder='templates')

from finanzas import routes  