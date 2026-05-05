from respaldos import respaldos_bp
from decorators import roles_required
from flask import (
    render_template, redirect, url_for, flash,
    current_app, send_file, jsonify
)
from flask_login import login_required, current_user
from models import db
import subprocess
import os
import json
import datetime
import shutil


def _carpeta_backups():
    base = os.path.join(current_app.root_path, 'backups')
    for sub in ('mysql', 'mongo'):
        os.makedirs(os.path.join(base, sub), exist_ok=True)
    return base


def _parsear_db_uri(uri):
    sin_driver = uri.split('://', 1)[1]
    credenciales, resto = sin_driver.split('@', 1)
    usuario, password   = credenciales.split(':', 1)
    host_port, dbname   = resto.split('/', 1)

    if ':' in host_port:
        host, port = host_port.split(':', 1)
    else:
        host, port = host_port, '3306'

    return usuario, password, host, port, dbname


def _nombre_archivo_mysql(prefijo='backup'):
    ts = datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    return f'pipzzas_mysql_{prefijo}_{ts}.sql'


def _nombre_archivo_mongo(prefijo='backup'):
    ts = datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    return f'pipzzas_mongo_{prefijo}_{ts}.json'


def _generar_backup_mysql(prefijo='manual'):
    uri    = current_app.config['SQLALCHEMY_DATABASE_URI']
    usuario, password, host, port, dbname = _parsear_db_uri(uri)

    carpeta    = os.path.join(_carpeta_backups(), 'mysql')
    nombre     = _nombre_archivo_mysql(prefijo)
    ruta_final = os.path.join(carpeta, nombre)

    mysqldump_cmd = shutil.which('mysqldump')
    if not mysqldump_cmd:
        posibles = [
            r'C:\Program Files\MySQL\MySQL Server 8.0\bin\mysqldump.exe',
            r'C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqldump.exe',
            r'C:\Program Files (x86)\MySQL\MySQL Server 8.0\bin\mysqldump.exe',
        ]
        for p in posibles:
            if os.path.exists(p):
                mysqldump_cmd = p
                break

    if not mysqldump_cmd:
        raise FileNotFoundError(
            'No se encontró mysqldump. Agrega '
            'C:\\Program Files\\MySQL\\MySQL Server 8.0\\bin a tu PATH de Windows.'
        )

    cmd = [
        mysqldump_cmd,
        f'--host={host}',
        f'--port={port}',
        f'--user={usuario}',
        f'--password={password}',
        '--single-transaction',
        '--routines',
        '--triggers',
        '--add-drop-table',
        dbname,
    ]

    resultado = subprocess.run(
        cmd,
        capture_output=True,
        timeout=120
    )

    if resultado.returncode != 0:
        error = resultado.stderr.decode('utf-8', errors='replace')
        raise RuntimeError(f'mysqldump falló: {error}')

    with open(ruta_final, 'wb') as f:
        f.write(resultado.stdout)

    _limpiar_backups_antiguos(carpeta, max_archivos=30)
    return ruta_final, nombre

def _generar_backup_mongo(prefijo='manual'):
    carpeta    = os.path.join(_carpeta_backups(), 'mongo')
    nombre     = _nombre_archivo_mongo(prefijo)
    ruta_final = os.path.join(carpeta, nombre)

    mongo = current_app.mongo
    datos = {}

    for nombre_col in mongo.list_collection_names():
        col      = mongo[nombre_col]
        documentos = list(col.find({}, {'_id': 0}))
        for doc in documentos:
            for k, v in doc.items():
                if isinstance(v, datetime.datetime):
                    doc[k] = v.isoformat()
        datos[nombre_col] = documentos

    contenido = json.dumps(datos, ensure_ascii=False, indent=2).encode('utf-8')

    with open(ruta_final, 'wb') as f:
        f.write(contenido)

    _limpiar_backups_antiguos(carpeta, max_archivos=30)
    return ruta_final, nombre


def _limpiar_backups_antiguos(carpeta, max_archivos=30):
    archivos = sorted(
        [os.path.join(carpeta, f) for f in os.listdir(carpeta)],
        key=os.path.getmtime
    )
    while len(archivos) > max_archivos:
        os.remove(archivos.pop(0))


def _listar_backups():
    base     = os.path.join(current_app.root_path, 'backups')
    resultado = {'mysql': [], 'mongo': []}

    for tipo in ('mysql', 'mongo'):
        carpeta = os.path.join(base, tipo)
        if not os.path.exists(carpeta):
            continue
        for nombre in sorted(os.listdir(carpeta), reverse=True):
            ruta   = os.path.join(carpeta, nombre)
            stat   = os.stat(ruta)
            tam_kb = round(stat.st_size / 1024, 1)
            fecha  = datetime.datetime.fromtimestamp(stat.st_mtime)
            resultado[tipo].append({
                'nombre': nombre,
                'tamano': f'{tam_kb} KB',
                'fecha':  fecha.strftime('%d/%m/%Y %H:%M:%S'),
                'tipo':   tipo,
            })

    return resultado


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'RESPALDOS',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
        })
    except Exception:
        pass


@respaldos_bp.route('/respaldos')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    backups = _listar_backups()
    return render_template('respaldos/listado.html', backups=backups)


@respaldos_bp.route('/respaldos/mysql/generar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def generar_mysql():
    try:
        ruta, nombre = _generar_backup_mysql(prefijo='manual')
        registrar_bitacora('BACKUP_MYSQL', f'Respaldo MySQL generado: {nombre}')
        flash(f'Respaldo MySQL generado: {nombre}', 'success')
    except FileNotFoundError as e:
        flash(str(e), 'danger')
    except Exception as e:
        current_app.logger.error(f'Error backup MySQL: {e}')
        flash(f'Error al generar el respaldo MySQL: {str(e)}', 'danger')
    return redirect(url_for('respaldos.listado'))


@respaldos_bp.route('/respaldos/mongo/generar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def generar_mongo():
    try:
        ruta, nombre = _generar_backup_mongo(prefijo='manual')
        registrar_bitacora('BACKUP_MONGO', f'Respaldo MongoDB generado: {nombre}')
        flash(f'Respaldo MongoDB (bitácora) generado: {nombre}', 'success')
    except Exception as e:
        current_app.logger.error(f'Error backup MongoDB: {e}')
        flash(f'Error al generar el respaldo MongoDB: {str(e)}', 'danger')
    return redirect(url_for('respaldos.listado'))


@respaldos_bp.route('/respaldos/descargar/<tipo>/<nombre>')
@login_required
@roles_required('ADMINISTRADOR')
def descargar(tipo, nombre):
    if tipo not in ('mysql', 'mongo'):
        flash('Tipo de respaldo no válido.', 'danger')
        return redirect(url_for('respaldos.listado'))

    nombre = os.path.basename(nombre)
    ruta   = os.path.join(current_app.root_path, 'backups', tipo, nombre)

    if not os.path.exists(ruta):
        flash('El archivo de respaldo no existe.', 'danger')
        return redirect(url_for('respaldos.listado'))

    registrar_bitacora('BACKUP_DESCARGADO', f'Descargado: {nombre}')
    return send_file(ruta, as_attachment=True, download_name=nombre)


@respaldos_bp.route('/respaldos/eliminar/<tipo>/<nombre>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def eliminar(tipo, nombre):
    if tipo not in ('mysql', 'mongo'):
        flash('Tipo de respaldo no válido.', 'danger')
        return redirect(url_for('respaldos.listado'))

    nombre = os.path.basename(nombre)
    ruta   = os.path.join(current_app.root_path, 'backups', tipo, nombre)

    if os.path.exists(ruta):
        os.remove(ruta)
        registrar_bitacora('BACKUP_ELIMINADO', f'Respaldo eliminado: {nombre}', 'WARNING')
        flash(f'Respaldo {nombre} eliminado.', 'success')
    else:
        flash('El archivo no existe.', 'danger')

    return redirect(url_for('respaldos.listado'))