from pedidos_online import pedidos_online_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db
from sqlalchemy import text
import datetime

def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'PEDIDOS_ONLINE',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@pedidos_online_bp.route('/pedidos-online')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    q              = request.args.get('q', '').strip()
    estatus_actual = request.args.get('estatus', 'NUEVO').upper()

    contadores_raw = db.session.execute(
        text('SELECT * FROM vw_pedidos_online_contadores')
    ).mappings().first()

    conteos = dict(contadores_raw) if contadores_raw else {
        'NUEVO': 0, 'PREPARANDO': 0, 'EN_CAMINO': 0, 'ENTREGADO': 0, 'CANCELADO': 0
    }

    sql    = 'SELECT * FROM vw_pedidos_online WHERE 1=1'
    params = {}

    if estatus_actual:
        sql += ' AND estatus = :estatus'
        params['estatus'] = estatus_actual

    if q:
        sql += ' AND (cliente_nombre LIKE :q OR folio LIKE :q)'
        params['q'] = f'%{q}%'

    sql += ' ORDER BY fecha_pedido DESC'

    pedidos = db.session.execute(text(sql), params).mappings().all()

    return render_template(
        'pedidos_online/listado.html',
        pedidos=pedidos,
        conteos=conteos,
        contadores=conteos,
        estatus_actual=estatus_actual,
        q=q
    )


@pedidos_online_bp.route('/pedidos-online/estado/<int:id>/<string:nuevo_estatus>')
@login_required
@roles_required('ADMINISTRADOR')
def cambiar_estado(id, nuevo_estatus):
    nuevo_estatus = nuevo_estatus.upper()
    estados_validos = ('PREPARANDO', 'EN_CAMINO', 'ENTREGADO', 'CANCELADO')

    if nuevo_estatus not in estados_validos:
        flash('Estado inválido.', 'danger')
        return redirect(url_for('pedidos_online.listado'))

    if nuevo_estatus == 'PREPARANDO':
        sin_stock = db.session.execute(text('''
            SELECT 
                m.nombre,
                dpo.cantidad,
                v.stock_actual
            FROM detalle_pedido_online dpo
            JOIN menu_online m
                ON dpo.id_item_menu = m.id_item
            JOIN vw_inventario_producto_terminado v
                ON m.id_producto = v.id_producto
            WHERE dpo.id_pedido_online = :id
                AND v.stock_actual < dpo.cantidad
            '''), {'id': id}).mappings().all()

        if sin_stock:
            productos_sin_stock = ', '.join(
                f"{r['nombre']} (disponible: {r['stock_actual']}, requerido: {r['cantidad']})"
                for r in sin_stock
            )
            flash(f'Sin stock suficiente para: {productos_sin_stock}', 'danger')
            return redirect(url_for('pedidos_online.listado', estatus='NUEVO'))

    try:
        db.session.execute(
            text('CALL sp_pedido_online_cambiar_estatus(:id, :est, :uid)'),
            {'id': id, 'est': nuevo_estatus, 'uid': current_user.id}
        )
        db.session.commit()
        registrar_bitacora('PEDIDO_ONLINE_ESTADO',
                           f'Pedido online #{id} → {nuevo_estatus}')
        flash(f'Pedido #{id} actualizado a {nuevo_estatus}.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error cambiar estado pedido online: {e}')
        flash('Error al cambiar el estado del pedido.', 'danger')

    return redirect(url_for('pedidos_online.listado', estatus=nuevo_estatus))


@pedidos_online_bp.route('/pedidos-online/cancelar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def cancelar(id):
    try:
        db.session.execute(
            text('CALL sp_pedido_online_cancelar(:id, :uid)'),
            {'id': id, 'uid': current_user.id}
        )
        db.session.commit()
        registrar_bitacora('PEDIDO_ONLINE_CANCELADO', f'Pedido online #{id} cancelado')
        flash(f'Pedido #{id} cancelado.', 'warning')
    except Exception as e:
        db.session.rollback()
        msg = str(e)
        if 'entregado' in msg.lower():
            flash('No se puede cancelar un pedido ya entregado.', 'danger')
        else:
            current_app.logger.error(f'Error cancelar pedido online: {e}')
            flash('Error al cancelar el pedido.', 'danger')

    return redirect(url_for('pedidos_online.listado'))