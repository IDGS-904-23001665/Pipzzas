from pedidos import pedidos_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db
from forms import PedidoSucursalForm
from sqlalchemy import text
import datetime
import uuid


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'PEDIDOS_SUCURSAL',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


def _mensaje_error_pedido(raw_error, cur=None, pedido_id=None):
    msg = str(raw_error).upper()

    if 'PRODUCTO_SIN_STOCK' in msg:
        nombre_producto = None
        if cur and pedido_id:
            try:
                cur.execute(
                    '''SELECT p.nombre
                       FROM producto p
                       JOIN detalle_pedido dp ON p.id_producto = dp.id_producto
                       WHERE dp.id_pedido = %s AND p.stock_actual < dp.cantidad
                       LIMIT 1''',
                    (pedido_id,)
                )
                row = cur.fetchone()
                if row:
                    nombre_producto = row[0]
            except Exception:
                pass

        if nombre_producto:
            return (
                f'No se puede marcar como entregado: '
                f'"{nombre_producto}" aún no está disponible en inventario. '
                f'El área de producción debe completar la orden primero.',
                'danger'
            )
        return (
            'No se puede marcar como entregado: uno o más productos '
            'aún no están listos en inventario. '
            'El área de producción debe completar las órdenes pendientes primero.',
            'danger'
        )

    if 'FINALIZADO' in msg:
        return ('Este pedido ya está finalizado y no puede modificarse.', 'warning')

    return (f'Error al cambiar el estado del pedido: {str(raw_error)}', 'danger')


@pedidos_bp.route('/pedidos')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def listado():
    q = request.args.get('q', '').strip()
    pedidos = db.session.execute(
        text('SELECT * FROM vw_pedidos_sucursal ORDER BY fecha DESC LIMIT 200')
    ).mappings().all()

    if q:
        q_lower = q.lower()
        pedidos = [
            p for p in pedidos
            if q_lower in (p['folio'] or '').lower()
            or q_lower in (p['cliente'] or '').lower()
            or q_lower in str(p['mesa'] or '')
        ]
    return render_template('pedidos/listado.html', pedidos=pedidos, q=q)


@pedidos_bp.route('/pedidos/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def nuevo():
    form = PedidoSucursalForm()

    productos = db.session.execute(text(
        'SELECT id_producto, nombre, descripcion, precio, stock_actual '
        'FROM vw_inventario_producto_terminado ORDER BY nombre'
    )).mappings().all()

    clientes_db = db.session.execute(text(
        'SELECT id_cliente, nombre FROM cliente WHERE activo = 1 ORDER BY nombre'
    )).mappings().all()

    form.cliente_id.choices = [(0, 'Sin cliente')] + [
        (c['id_cliente'], c['nombre']) for c in clientes_db
    ]

    if form.validate_on_submit():
        productos_ids = request.form.getlist('producto_id[]')
        cantidades    = request.form.getlist('cantidad[]')

        if not productos_ids:
            flash('Debes agregar al menos un producto.', 'danger')
            return render_template('pedidos/form.html', form=form,
                                   productos=productos, clientes=clientes_db)

        cliente_id = form.cliente_id.data if form.cliente_id.data != 0 else None
        folio      = 'PED-' + uuid.uuid4().hex[:8].upper()

        try:
            with db.engine.connect() as conn:
                cur = conn.connection.cursor()

                cur.execute(
                    'CALL sp_pedido_crear(%s, %s, %s, %s)',
                    (cliente_id, current_user.id, 'sucursal', folio)
                )
                conn.connection.commit()

                cur.execute('SELECT id_pedido FROM pedido WHERE folio = %s', (folio,))
                row = cur.fetchone()
                if not row:
                    flash('Error interno: el pedido no se creó.', 'danger')
                    return render_template('pedidos/form.html', form=form,
                                           productos=productos, clientes=clientes_db)
                pedido_id = row[0]

                cur.execute(
                    'UPDATE pedido SET mesa = %s WHERE id_pedido = %s',
                    (form.mesa.data, pedido_id)
                )

                subtotal     = 0.0
                ordenes_auto = []

                for pid, cant in zip(productos_ids, cantidades):
                    try:
                        pid  = int(pid)
                        cant = int(cant)
                        if cant <= 0:
                            continue
                    except ValueError:
                        continue

                    cur.execute(
                        '''
                        SELECT precio, activo, stock_actual, nombre
                        FROM vw_inventario_producto_terminado
                        WHERE id_producto = %s
                        ''',
                        (pid,)
                    )
                    prod_row = cur.fetchone()
                    if not prod_row or not prod_row[1]:
                        continue

                    precio       = float(prod_row[0])
                    stock_actual = int(prod_row[2] or 0)
                    nombre_prod  = prod_row[3]

                    cur.execute(
                        '''INSERT INTO detalle_pedido
                           (id_pedido, id_producto, cantidad, precio_unitario)
                           VALUES (%s, %s, %s, %s)''',
                        (pedido_id, pid, cant, precio)
                    )
                    subtotal += precio * cant

                    if stock_actual < cant:
                        cur.execute(
                            '''SELECT COUNT(*) FROM orden_produccion op
                               JOIN receta r ON op.id_receta = r.id_receta
                               WHERE r.id_producto = %s
                                 AND op.estado IN ('PENDIENTE', 'EN_PROCESO')
                                 AND op.folio LIKE 'OP-AUTO-%%'
                                 AND op.activo = 1''',
                            (pid,)
                        )
                        ya_existe = cur.fetchone()[0]

                        if ya_existe:
                            flash(
                                f'"{nombre_prod}": ya hay una orden de producción '
                                f'pendiente en el área de producción. '
                                f'El pedido quedó registrado.',
                                'info'
                            )
                        else:
                            cur.execute(
                                '''SELECT id_receta FROM receta
                                   WHERE id_producto = %s AND activo = 1 LIMIT 1''',
                                (pid,)
                            )
                            receta_row = cur.fetchone()

                            if receta_row:
                                id_receta = receta_row[0]
                                cur.execute(
                                    "SELECT COALESCE(MAX(id_orden), 0) + 1 "
                                    "FROM orden_produccion"
                                )
                                num_orden = cur.fetchone()[0]
                                folio_op  = f'OP-AUTO-{num_orden:04d}'

                                cur.execute(
                                    '''INSERT INTO orden_produccion
                                       (folio, id_receta, id_producto, cantidad,
                                        estado, activo, id_usuario)
                                       SELECT %s, %s, r.id_producto, %s,
                                              'PENDIENTE', 1, %s
                                       FROM receta r WHERE r.id_receta = %s''',
                                    (folio_op, id_receta, cant,
                                     current_user.id, id_receta)
                                )
                                conn.connection.commit()
                                ordenes_auto.append(
                                    f'"{nombre_prod}" → Orden {folio_op}'
                                )
                                registrar_bitacora(
                                    'ORDEN_AUTO_CREADA',
                                    f'Orden {folio_op} creada por pedido {folio} '
                                    f'(sin stock de {nombre_prod})',
                                    severidad='WARNING'
                                )
                            else:
                                flash(
                                    f'"{nombre_prod}": sin stock y sin receta activa. '
                                    f'Avisa manualmente a producción.',
                                    'warning'
                                )

                iva   = round(subtotal * 0.16, 2)
                total = round(subtotal + iva, 2)
                cur.execute(
                    'UPDATE pedido SET subtotal=%s, impuestos=%s, '
                    'total=%s WHERE id_pedido=%s',
                    (subtotal, iva, total, pedido_id)
                )
                conn.connection.commit()

                cur.execute('CALL sp_pedido_confirmar(%s)', (pedido_id,))
                conn.connection.commit()

            registrar_bitacora(
                'PEDIDO_CREADO',
                f'Pedido {folio} creado en mesa {form.mesa.data}'
            )

            if ordenes_auto:
                flash(
                    'Se notificó a producción automáticamente para: '
                    + ', '.join(ordenes_auto)
                    + '. El pedido quedará listo cuando completen la orden.',
                    'warning'
                )

            flash(f'Pedido {folio} creado correctamente.', 'success')
            return redirect(url_for('pedidos.listado'))

        except Exception as e:
            current_app.logger.error(f'[PEDIDO] Error: {e}', exc_info=True)
            flash(f'Error al crear el pedido: {str(e)}', 'danger')

    return render_template('pedidos/form.html', form=form,
                           productos=productos, clientes=clientes_db)


@pedidos_bp.route('/pedidos/<int:id>')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def detalle(id):
    pedido = db.session.execute(
        text('SELECT * FROM vw_pedidos_sucursal WHERE id_pedido = :id'), {'id': id}
    ).mappings().first()

    if not pedido:
        flash('Pedido no encontrado.', 'danger')
        return redirect(url_for('pedidos.listado'))

    items = db.session.execute(
        text('SELECT * FROM vw_detalle_pedido_items '
             'WHERE id_pedido = :id ORDER BY producto'),
        {'id': id}
    ).mappings().all()

    return render_template('pedidos/detalle.html', pedido=pedido, items=items)


@pedidos_bp.route('/pedidos/<int:id>/estado', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def cambiar_estado(id):
    nuevo_estado    = request.form.get('estado')
    estados_validos = ['CONFIRMADO', 'ENTREGADO', 'CANCELADO']

    if not nuevo_estado or nuevo_estado not in estados_validos:
        flash('Estado no válido.', 'danger')
        return redirect(url_for('pedidos.detalle', id=id))

    if nuevo_estado == 'ENTREGADO':
        try:
            with db.engine.connect() as conn:
                cur = conn.connection.cursor()
                cur.execute('''
                    SELECT COUNT(*) 
                    FROM orden_produccion op
                    JOIN detalle_pedido dp ON dp.id_producto = op.id_producto
                    WHERE dp.id_pedido = %s
                      AND op.folio LIKE 'OP-AUTO-%%'
                      AND op.estado NOT IN ('COMPLETADA', 'CANCELADA')
                      AND op.activo = 1
                ''', (id,))
                pendientes = cur.fetchone()[0]

            if pendientes > 0:
                flash(
                    f'No se puede marcar como entregado: hay {pendientes} orden(es) de '
                    f'producción pendientes. El área de producción debe completarlas primero.',
                    'danger'
                )
                return redirect(url_for('pedidos.detalle', id=id))

        except Exception as e:
            current_app.logger.error(f'Error verificando órdenes pendientes: {e}')

    try:
        with db.engine.connect() as conn:
            cur = conn.connection.cursor()
            cur.execute(
                'CALL sp_pedido_cambiar_estado(%s, %s)', (id, nuevo_estado)
            )
            conn.connection.commit()

        registrar_bitacora(
            'PEDIDO_ESTADO_CAMBIADO',
            f'Pedido ID {id} → {nuevo_estado}'
        )
        flash(
            f'Estado actualizado a {nuevo_estado.replace("_", " ").title()}.',
            'success'
        )

    except Exception as e:
        current_app.logger.error(f'Error cambiando estado pedido {id}: {e}')
        try:
            with db.engine.connect() as conn2:
                cur2 = conn2.connection.cursor()
                mensaje, nivel = _mensaje_error_pedido(e, cur2, id)
        except Exception:
            mensaje, nivel = _mensaje_error_pedido(e)
        flash(mensaje, nivel)

    return redirect(url_for('pedidos.detalle', id=id))


@pedidos_bp.route('/pedidos/<int:id>/cancelar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def cancelar(id):
    try:
        with db.engine.connect() as conn:
            cur = conn.connection.cursor()
            cur.execute('CALL sp_pedido_cancelar(%s)', (id,))
            conn.connection.commit()

        registrar_bitacora('PEDIDO_CANCELADO', f'Pedido ID {id} cancelado')
        flash('Pedido cancelado correctamente.', 'success')

    except Exception as e:
        msg = str(e).lower()
        current_app.logger.error(f'Error cancelando pedido {id}: {e}')
        if 'finalizado' in msg:
            flash('Este pedido ya está finalizado.', 'warning')
        else:
            flash('Error al cancelar el pedido.', 'danger')

    return redirect(url_for('pedidos.listado'))