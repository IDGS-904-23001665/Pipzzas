from costo_utilidad import costo_utilidad_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db
from forms import FiltroFechasForm
from sqlalchemy import text
import datetime


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'COSTO_UTILIDAD',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@costo_utilidad_bp.route('/costo-utilidad')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    hoy           = datetime.date.today()
    inicio_semana = hoy - datetime.timedelta(days=hoy.weekday())
    fin_semana    = inicio_semana + datetime.timedelta(days=6)

    fecha_desde_raw = request.args.get('fecha_desde', '')
    fecha_hasta_raw = request.args.get('fecha_hasta', '')

    try:
        fecha_desde = datetime.date.fromisoformat(fecha_desde_raw) if fecha_desde_raw else inicio_semana
        fecha_hasta = datetime.date.fromisoformat(fecha_hasta_raw) if fecha_hasta_raw else fin_semana
    except ValueError:
        flash('Formato de fecha inválido. Usa YYYY-MM-DD.', 'danger')
        fecha_desde = inicio_semana
        fecha_hasta = fin_semana

    if fecha_hasta < fecha_desde:
        flash('La fecha final no puede ser menor a la inicial.', 'danger')
        fecha_hasta = fin_semana

    form = FiltroFechasForm(
        data={'fecha_desde': fecha_desde.isoformat(), 'fecha_hasta': fecha_hasta.isoformat()},
        meta={'csrf': False}
    )

    raw = db.session.execute(
        text('CALL sp_utilidad_por_rango(:desde, :hasta)'),
        {'desde': fecha_desde, 'hasta': fecha_hasta}
    ).mappings().all()

    productos = [
        {
            'nombre':            r['nombre'],
            'precio_venta':      r['total_ingresos'] / r['total_vendido'] if r['total_vendido'] else 0,
            'costo_produccion':  r['costo_unitario'],
            'utilidad_unitaria': (r['total_ingresos'] / r['total_vendido'] - r['costo_unitario']) if r['total_vendido'] else 0,
            'margen_porcentaje': r['margen_porcentaje'],
            'unidades_vendidas': r['total_vendido'],
            'utilidad_total':    r['utilidad_total'],
        }
        for r in raw
    ]

    registrar_bitacora('CONSULTA_COSTO_UTILIDAD', f'Rango: {fecha_desde} — {fecha_hasta}')

    return render_template(
        'costo_utilidad/listado.html',
        form=form,
        productos=productos,
        fecha_desde=fecha_desde.isoformat(),
        fecha_hasta=fecha_hasta.isoformat(),
    )