from solicitudes import solicitudes_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, SolicitudProduccion, OrdenProduccion
from forms import SolicitudForm
import datetime
from sqlalchemy import text


def _call_view(view_name, filters=None):
    try:
        if filters:
            where_clause = ' AND '.join([f"{k} = :{k}" for k in filters.keys()])
            result = db.session.execute(text(f'SELECT * FROM {view_name} WHERE {where_clause}'), filters)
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
    try:
        result = _call_view(view_name, filters)
        if result and len(result) > 0:
            return result[0]
        return default
    except Exception as e:
        current_app.logger.warning(f'Vista scalar fallida {view_name}: {e}')
        return default


def _call_sp(sp_name, params=None):
    try:
        if params:
            placeholders = ', '.join([f':{k}' for k in params.keys()])
            result = db.session.execute(text(f'CALL {sp_name}({placeholders})'), params)
        else:
            result = db.session.execute(text(f'CALL {sp_name}()'))
        
        rows = result.fetchall()
        
        if rows:
            keys = result.keys()
            return [dict(zip(keys, row)) for row in rows]
        return []
    except Exception as e:
        current_app.logger.warning(f'SP fallido {sp_name}: {e}')
        return []


def _call_sp_scalar(sp_name, params=None, default=None):
    try:
        result = _call_sp(sp_name, params)
        if result and len(result) > 0:
            return result[0]
        return default
    except Exception as e:
        current_app.logger.warning(f'SP scalar fallido {sp_name}: {e}')
        return default


def _call_sp_no_return(sp_name, params=None):
    try:
        if params:
            placeholders = ', '.join([f':{k}' for k in params.keys()])
            db.session.execute(text(f'CALL {sp_name}({placeholders})'), params)
        else:
            db.session.execute(text(f'CALL {sp_name}()'))
        db.session.commit()
        return True
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'SP fallido {sp_name}: {e}')
        return False


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'SOLICITUDES_PRODUCCION',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@solicitudes_bp.route('/solicitudes')
@login_required
@roles_required('VENTAS', 'PRODUCCION', 'ADMINISTRADOR')
def listado():
    solicitudes = _call_view('vw_solicitudes_listar')
    
    ordenes_disponibles = _call_view('vw_ordenes_disponibles')
    
    return render_template(
        'solicitudes/listado.html',
        solicitudes=solicitudes,
        ordenes_disponibles=ordenes_disponibles
    )


@solicitudes_bp.route('/solicitudes/nueva', methods=['GET', 'POST'])
@login_required
@roles_required('VENTAS', 'PRODUCCION', 'ADMINISTRADOR')
def nueva():
    form = SolicitudForm()
    recetas = db.session.execute(text("""
        SELECT p.id_producto, p.nombre, p.descripcion, p.precio
        FROM receta r
        JOIN producto p ON r.id_producto = p.id_producto
        WHERE r.activo = 1 AND p.activo = 1
        ORDER BY p.nombre
    """)).mappings().all()
    form.producto_id.choices = [(r['id_producto'], r['nombre']) for r in recetas]

    if form.validate_on_submit():
        try:
            success = _call_sp_no_return('sp_solicitud_insert', {
                'p_id_producto': form.producto_id.data,
                'p_cantidad': form.cantidad.data,
                'p_id_usuario': current_user.id
            })
            
            if success:
                registrar_bitacora('SOLICITUD_CREADA',
                                   f'Solicitud creada para producto {form.producto_id.data}')
                flash('Solicitud registrada correctamente.', 'success')
                return redirect(url_for('solicitudes.listado'))
            else:
                flash('Error al registrar la solicitud.', 'danger')
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_solicitud_insert: {e}')
            flash('Error al registrar la solicitud.', 'danger')

    return render_template('solicitudes/form.html', form=form)


@solicitudes_bp.route('/solicitudes/<int:id>/vincular', methods=['POST'])
@login_required
@roles_required('VENTAS', 'PRODUCCION', 'ADMINISTRADOR')
def vincular_orden(id):
    id_orden = request.form.get('id_orden', type=int)
    if not id_orden:
        flash('Selecciona una orden de producción.', 'danger')
        return redirect(url_for('solicitudes.listado'))

    solicitud = db.session.get(SolicitudProduccion, id)
    if not solicitud or solicitud.estado != 'PENDIENTE':
        flash('Solicitud no válida.', 'danger')
        return redirect(url_for('solicitudes.listado'))

    try:
        success = _call_sp_no_return('sp_solicitud_vincular_orden', {
            'p_id_solicitud': id,
            'p_id_orden': id_orden
        })
        
        if success:
            registrar_bitacora('SOLICITUD_VINCULADA',
                               f'Solicitud {id} vinculada a orden {id_orden}')
            flash('Orden vinculada correctamente.', 'success')
        else:
            flash('Error al vincular la orden.', 'danger')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_solicitud_vincular_orden: {e}')
        flash('Error al vincular la orden.', 'danger')

    return redirect(url_for('solicitudes.listado'))


@solicitudes_bp.route('/solicitudes/<int:id>/cancelar', methods=['POST'])
@login_required
@roles_required('VENTAS', 'PRODUCCION', 'ADMINISTRADOR')
def cancelar(id):
    solicitud = db.session.get(SolicitudProduccion, id)
    if not solicitud or solicitud.estado not in ('PENDIENTE',):
        flash('Solo se pueden cancelar solicitudes pendientes.', 'danger')
        return redirect(url_for('solicitudes.listado'))

    try:
        success = _call_sp_no_return('sp_solicitud_cancelar', {'p_id_solicitud': id})
        
        if success:
            registrar_bitacora('SOLICITUD_CANCELADA', f'Solicitud {id} cancelada', 'WARNING')
            flash('Solicitud cancelada.', 'success')
        else:
            flash('Error al cancelar la solicitud.', 'danger')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_solicitud_cancelar: {e}')
        flash('Error al cancelar la solicitud.', 'danger')

    return redirect(url_for('solicitudes.listado'))


@solicitudes_bp.route('/solicitudes/<int:id>/atender', methods=['POST'])
@login_required
@roles_required('VENTAS', 'PRODUCCION', 'ADMINISTRADOR')
def atender(id):
    solicitud = db.session.get(SolicitudProduccion, id)
    if not solicitud:
        flash('Solicitud no encontrada.', 'danger')
        return redirect(url_for('solicitudes.listado'))

    if not solicitud.orden_id:
        flash('Esta solicitud no tiene una orden vinculada.', 'danger')
        return redirect(url_for('solicitudes.listado'))

    orden = db.session.get(OrdenProduccion, solicitud.orden_id)
    if not orden or orden.estado != 'COMPLETADA':
        flash('La orden vinculada aún no está completada.', 'warning')
        return redirect(url_for('solicitudes.listado'))

    try:
        success = _call_sp_no_return('sp_solicitud_atender', {'p_id_solicitud': id})
        
        if success:
            registrar_bitacora('SOLICITUD_ATENDIDA', f'Solicitud {id} marcada como atendida')
            flash('Solicitud marcada como atendida.', 'success')
        else:
            flash('Error al atender la solicitud.', 'danger')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_solicitud_atender: {e}')
        flash('Error al atender la solicitud.', 'danger')

    return redirect(url_for('solicitudes.listado'))