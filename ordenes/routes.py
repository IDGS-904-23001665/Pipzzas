from ordenes import ordenes_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db
from sqlalchemy import text
import datetime


def _call_view(view_name, filters=None):
    try:
        if filters:
            where_clause = ' AND '.join([f"{k} = :{k}" for k in filters.keys()])
            result = db.session.execute(
                text(f'SELECT * FROM {view_name} WHERE {where_clause}'), filters
            )
        else:
            result = db.session.execute(text(f'SELECT * FROM {view_name}'))
        rows = result.fetchall()
        if rows:
            keys = result.keys()
            return [dict(zip(keys, row)) for row in rows]
        return []
    except Exception as e:
        current_app.logger.warning(f'Vista fallida {view_name}: {e}')
        return []


def _call_view_scalar(view_name, filters=None, default=None):
    result = _call_view(view_name, filters)
    return result[0] if result else default


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'ORDENES_PRODUCCION',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


def _mensaje_error_orden(raw_error, folio_orden=''):
    msg = str(raw_error).upper()

    if 'MATERIA_INSUFICIENTE' in msg:
        es_auto = 'OP-AUTO' in folio_orden.upper()
        if es_auto:
            return (
                'No hay suficiente materia prima para iniciar esta producción. '
                'Esta orden fue generada automáticamente porque ventas registró '
                'un pedido sin stock disponible. Realiza una compra de los '
                'insumos faltantes antes de iniciar.',
                'danger'
            )
        return (
            'No hay suficiente materia prima para iniciar esta orden. '
            'Revisa el inventario y realiza una compra antes de continuar.',
            'danger'
        )

    if 'PRODUCTO_SIN_STOCK' in msg:
        return (
            'No se puede entregar el pedido porque uno o más productos '
            'aún no están disponibles en inventario. '
            'La orden de producción correspondiente debe completarse primero.',
            'danger'
        )

    if 'FINALIZADO' in msg or 'FINALIZADA' in msg:
        return ('Esta orden ya está finalizada y no puede modificarse.', 'warning')

    return (f'Error inesperado: {str(raw_error)}', 'danger')


@ordenes_bp.route('/ordenes')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def listado():
    ordenes = _call_view('vw_ordenes_listar')

    contadores_data = _call_view_scalar('vw_ordenes_contadores', default={})
    contadores = {
        'PENDIENTE':  contadores_data.get('PENDIENTE', 0),
        'EN_PROCESO': contadores_data.get('EN_PROCESO', 0),
        'COMPLETADA': contadores_data.get('COMPLETADA', 0),
        'CANCELADA':  contadores_data.get('CANCELADA', 0),
    }

    return render_template('ordenes/listado.html', ordenes=ordenes, contadores=contadores)


@ordenes_bp.route('/ordenes/nueva', methods=['GET', 'POST'])
@login_required
@roles_required('PRODUCCION')
def nueva():
    recetas = _call_view('vw_recetas_activas')

    from forms import OrdenProduccionForm
    form = OrdenProduccionForm()
    form.receta_id.choices = [('', '— Selecciona una receta —')] + [
        (str(r['id_receta']), r['producto_nombre']) for r in recetas
    ]

    if form.validate_on_submit():
        receta_id = int(form.receta_id.data)

        verificar = _call_view('vw_orden_verificar_stock', {'id_receta': receta_id})
        faltantes = []
        for item in verificar:
            necesario = (
                float(item.get('cantidad_por_unidad', 0))
                * float(form.cantidad.data)
                * (1 + float(item.get('porcentaje_merma', 0)) / 100)
            )
            if float(item.get('stock_actual', 0)) < necesario:
                faltantes.append(
                    f"{item.get('nombre')}: necesita {necesario:.2f} "
                    f"{item.get('unidad_base')}, hay {item.get('stock_actual', 0):.2f}"
                )

        if faltantes:
            for msg in faltantes:
                flash(f'Stock insuficiente — {msg}', 'danger')
            return render_template('ordenes/form.html', form=form, titulo='Nueva Orden')

        try:
            with db.engine.connect() as conn_folio:
                cur_folio = conn_folio.connection.cursor()
                cur_folio.execute(
                    "SELECT COALESCE(MAX(id_orden), 0) + 1 FROM orden_produccion"
                )
                num = cur_folio.fetchone()[0]
        except Exception:
            num = 1
        folio = f'OP-{num:04d}'

        try:
            with db.engine.connect() as conn:
                cur = conn.connection.cursor()
                cur.execute(
                    'CALL sp_orden_produccion_crear(%s, %s, %s, %s)',
                    (folio, receta_id, form.cantidad.data, current_user.id)
                )
                conn.connection.commit()

            registrar_bitacora('ORDEN_CREADA', f'Orden {folio} creada')
            flash(f'Orden {folio} creada correctamente.', 'success')
            return redirect(url_for('ordenes.listado'))

        except Exception as e:
            current_app.logger.error(f'Error sp_orden_produccion_crear: {e}')
            flash('Error al crear la orden. Verifica que la receta tenga ingredientes.', 'danger')

    return render_template('ordenes/form.html', form=form, titulo='Nueva Orden')


@ordenes_bp.route('/ordenes/detalle/<int:id>')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def detalle(id):
    orden_data = _call_view_scalar('vw_orden_detalle', {'id_orden': id})
    if not orden_data:
        flash('Orden no encontrada.', 'danger')
        return redirect(url_for('ordenes.listado'))

    class OrdenWrapper:
        def __init__(self, adict):
            self.__dict__.update(adict)

    orden       = OrdenWrapper(orden_data)
    ingredientes = _call_view('vw_orden_ingredientes', {'id_orden': id})

    return render_template('ordenes/detalle.html', orden=orden, ingredientes=ingredientes)


@ordenes_bp.route('/ordenes/cambiar-estado/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def cambiar_estado(id):
    orden_data = _call_view_scalar('vw_orden_detalle', {'id_orden': id})
    if not orden_data:
        flash('Orden no encontrada.', 'danger')
        return redirect(url_for('ordenes.listado'))

    estado_actual = orden_data.get('estado')
    folio_orden   = orden_data.get('folio', '')
    nuevo_estado  = request.form.get('nuevo_estado')
    secuencia     = {'PENDIENTE': 0, 'EN_PROCESO': 1, 'COMPLETADA': 2, 'CANCELADA': 3}

    if estado_actual in ('COMPLETADA', 'CANCELADA'):
        flash('Esta orden ya está finalizada y no puede modificarse.', 'danger')
        return redirect(url_for('ordenes.listado'))

    if nuevo_estado not in secuencia:
        flash('Estado no válido.', 'danger')
        return redirect(url_for('ordenes.listado'))

    if nuevo_estado != 'CANCELADA' and secuencia[nuevo_estado] <= secuencia[estado_actual]:
        flash('No se puede retroceder el estado de una orden.', 'danger')
        return redirect(url_for('ordenes.listado'))

    sp_map = {
        'EN_PROCESO': 'sp_orden_produccion_iniciar',
        'COMPLETADA': 'sp_orden_produccion_completar',
        'CANCELADA':  'sp_orden_produccion_cancelar',
    }
    sp_name = sp_map.get(nuevo_estado)
    if not sp_name:
        flash('Transición de estado no permitida.', 'danger')
        return redirect(url_for('ordenes.listado'))

    try:
        with db.engine.connect() as conn:
            cur = conn.connection.cursor()
            cur.execute(f'CALL {sp_name}(%s)', (id,))
            conn.connection.commit()

        registrar_bitacora(
            'ORDEN_ESTADO_CAMBIADO',
            f'Orden {folio_orden}: {estado_actual} → {nuevo_estado}',
            severidad='WARNING' if nuevo_estado == 'CANCELADA' else 'INFO'
        )
        flash(
            f'Orden {folio_orden} actualizada a '
            f'{nuevo_estado.replace("_", " ").title()}.',
            'success'
        )

    except Exception as e:
        current_app.logger.error(f'Error cambiando estado orden {id}: {e}')
        mensaje, nivel = _mensaje_error_orden(e, folio_orden)
        flash(mensaje, nivel)

    return redirect(url_for('ordenes.listado'))