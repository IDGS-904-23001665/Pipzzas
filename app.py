import os

from flask import Flask, render_template, request, session as flask_session
from flask_wtf.csrf import CSRFProtect
from flask_login import LoginManager, current_user
from flask_migrate import Migrate
from config import DevelopmentConfig
from models import db, Usuario
from pymongo import MongoClient
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import atexit
from redmail import EmailSender
import datetime
import time as _time

from seguridad import seguridad_bp
from dashboard import dashboard_bp
from clientes import clientes_bp
from proveedores import proveedores_bp
from materias_primas import materias_primas_bp
from compras import compras_bp
from producto_terminado import producto_terminado_bp
from recetas import recetas_bp
from ordenes import ordenes_bp
from solicitudes import solicitudes_bp
from pedidos_online import pedidos_online_bp
from entregas import entregas_bp
from gestion_menu import gestion_menu_bp
from tienda import tienda_bp
from pedidos import pedidos_bp
from finanzas import finanzas_bp
from costo_utilidad import costo_utilidad_bp
from repartidores import repartidores_bp
from respaldos import respaldos_bp

app = Flask(__name__)
import json as _json
app.jinja_env.filters['from_json'] = lambda s: _json.loads(s) if s else []
app.config.from_object(DevelopmentConfig)

app.email_sender = EmailSender(
    host=app.config['EMAIL_HOST'],
    port=app.config['EMAIL_PORT'],
    username=app.config['EMAIL_USERNAME'],
    password=app.config['EMAIL_PASSWORD']
)

app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads', 'menu')
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024

db.init_app(app)
migrate = Migrate(app, db)
csrf = CSRFProtect(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'seguridad.login'
login_manager.login_message = 'Debes iniciar sesión para acceder.'
login_manager.login_message_category = 'warning'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Usuario, int(user_id))

mongo_client = MongoClient(app.config['MONGO_URI'])
mongo_db     = mongo_client.get_default_database()
app.mongo    = mongo_db

@app.before_request
def before_request():
    if current_user.is_authenticated:
        flask_session.permanent = True
        flask_session['last_activity'] = _time.time()
        from seguridad.routes import verificar_sesion_unica
        verificar_sesion_unica()

    if flask_session.get('cliente_id'):
        flask_session.permanent = True
        app.permanent_session_lifetime = datetime.timedelta(minutes=10)
        flask_session.modified = True

@app.after_request
def no_cache(response):
    if not request.path.startswith('/static'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma']        = 'no-cache'
        response.headers['Expires']       = '0'
    return response

@app.context_processor
def inject_globals():
    lifetime = app.config.get('PERMANENT_SESSION_LIFETIME')
    total    = int(lifetime.total_seconds()) if hasattr(lifetime, 'total_seconds') else 600

    last_activity = flask_session.get('last_activity')

    if current_user.is_authenticated and last_activity:
        transcurridos = int(_time.time() - last_activity)
        restantes     = max(total - transcurridos, 0)
    else:
        restantes = total

    badge_solicitudes_listas = 0
    if current_user.is_authenticated and getattr(current_user, 'rol', None):
        if current_user.rol.nombre in ('VENTAS', 'ADMINISTRADOR'):
            try:
                from sqlalchemy import text as _text
                resultado = db.session.execute(_text('''
                    SELECT COUNT(*) AS total
                    FROM solicitud_produccion s
                    JOIN orden_produccion o ON s.id_orden = o.id_orden
                    WHERE s.estado = 'PENDIENTE'
                      AND o.estado = 'COMPLETADA'
                ''')).mappings().first()
                badge_solicitudes_listas = int(resultado['total']) if resultado else 0
            except Exception:
                badge_solicitudes_listas = 0

    return {
        'now':                    datetime.datetime.now(),
        'session_seconds':        restantes,
        'badge_solicitudes_listas': badge_solicitudes_listas,
    }

app.register_blueprint(seguridad_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(clientes_bp)
app.register_blueprint(proveedores_bp)
app.register_blueprint(materias_primas_bp)
app.register_blueprint(compras_bp)
app.register_blueprint(producto_terminado_bp)
app.register_blueprint(recetas_bp)
app.register_blueprint(ordenes_bp)
app.register_blueprint(solicitudes_bp)
app.register_blueprint(pedidos_online_bp)
app.register_blueprint(entregas_bp)
app.register_blueprint(gestion_menu_bp)
app.register_blueprint(tienda_bp)
app.register_blueprint(pedidos_bp)
app.register_blueprint(finanzas_bp)
app.register_blueprint(costo_utilidad_bp)
app.register_blueprint(repartidores_bp)
app.register_blueprint(respaldos_bp)

@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html'), 404

@app.errorhandler(403)
def forbidden(e):
    return render_template('403.html'), 403

def backup_automatico_nocturno():
    """Ejecuta respaldo completo cada noche a las 2:00 AM."""
    with app.app_context():
        try:
            from respaldos.routes import _generar_backup_mysql, _generar_backup_mongo

            _, nombre_sql = _generar_backup_mysql(prefijo='auto')
            app.logger.info(f'[BACKUP-AUTO] MySQL OK: {nombre_sql}')

            _, nombre_mg = _generar_backup_mongo(prefijo='auto')
            app.logger.info(f'[BACKUP-AUTO] MongoDB OK: {nombre_mg}')

            app.mongo.bitacora.insert_one({
                'accion':      'BACKUP_AUTOMATICO',
                'descripcion': f'Respaldo nocturno — MySQL: {nombre_sql} | MongoDB: {nombre_mg}',
                'modulo':      'RESPALDOS',
                'severidad':   'INFO',
                'usuario':     'SISTEMA',
                'fecha_hora':  datetime.datetime.utcnow(),
            })

        except Exception as e:
            app.logger.error(f'[BACKUP-AUTO] Error: {e}')

if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
    scheduler = BackgroundScheduler(timezone='America/Mexico_City')
    scheduler.add_job(
        func=backup_automatico_nocturno,
        trigger=CronTrigger(hour=2, minute=8),
        id='backup_nocturno',
        name='Respaldo automático nocturno',
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.start()
    atexit.register(lambda: scheduler.shutdown())

if __name__ == '__main__':
    app.run(debug=True)