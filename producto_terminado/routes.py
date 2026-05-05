from producto_terminado import producto_terminado_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db
import datetime
from sqlalchemy import text

def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'PRODUCTO_TERMINADO',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@producto_terminado_bp.route('/producto-terminado')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS', 'PRODUCCION')
def listado():
    productos = db.session.execute(
        text('SELECT * FROM vw_inventario_producto_terminado')
    ).mappings().all()

    return render_template('producto_terminado/listado.html', productos=productos)


@producto_terminado_bp.route('/producto-terminado/movimientos')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS', 'PRODUCCION')
def movimientos():
    q          = request.args.get('q', '').strip()
    tipo       = request.args.get('tipo', '').strip()
    id_producto = request.args.get('producto', type=int)

    sql    = 'SELECT * FROM vw_movimientos_inventario WHERE 1=1'
    params = {}

    if tipo:
        sql += ' AND tipo = :tipo'
        params['tipo'] = tipo

    if id_producto:
        sql += ' AND id_producto = :id_producto'
        params['id_producto'] = id_producto

    movs = db.session.execute(text(sql), params).mappings().all()

    if q:
        q_lower = q.lower()
        movs = [m for m in movs if q_lower in m['producto'].lower()
                or q_lower in (m['motivo'] or '').lower()]

    productos = db.session.execute(
        text('SELECT id_producto, nombre FROM producto WHERE activo = 1 ORDER BY nombre')
    ).mappings().all()

    return render_template('producto_terminado/movimientos.html',
                           movimientos=movs, q=q, tipo=tipo,
                           id_producto=id_producto, productos=productos)


@producto_terminado_bp.route('/producto-terminado/ajuste', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS', 'PRODUCCION')
def ajuste():
    from forms import AjusteInventarioForm

    productos = db.session.execute(
    text('''
        SELECT id_producto, nombre, stock_actual
        FROM vw_inventario_producto_terminado
        WHERE activo = 1
        ORDER BY nombre
    ''')
).mappings().all()

    form = AjusteInventarioForm()
    form.id_producto.choices = [('', '— Selecciona un producto —')] + [
        (str(p['id_producto']), f"{p['nombre']} — stock actual: {p['stock_actual']}")
        for p in productos
    ]

    if form.validate_on_submit():
        tipo     = form.tipo.data
        cantidad = form.cantidad.data
        motivo   = form.motivo.data
        id_prod  = int(form.id_producto.data)

        try:
            db.session.execute(
                text('CALL sp_ajuste_inventario(:p0, :p1, :p2, :p3, :p4)'),
                {
                    'p0': id_prod,
                    'p1': tipo,
                    'p2': cantidad,
                    'p3': motivo,
                    'p4': current_user.id
                }
            )
            db.session.commit()
            registrar_bitacora(
                'AJUSTE_INVENTARIO',
                f'Ajuste {tipo} de {cantidad} unidades — producto ID {id_prod} — motivo: {motivo}'
            )
            flash(f'Ajuste de {tipo.lower()} registrado correctamente.', 'success')
            return redirect(url_for('producto_terminado.listado'))

        except Exception as e:
            db.session.rollback()
            msg = str(e)
            if 'negativos' in msg:
                flash('No se puede realizar la salida: el stock quedaría en valores negativos.', 'danger')
            else:
                current_app.logger.error(f'Error ajuste inventario: {e}')
                flash('Error al registrar el ajuste.', 'danger')

    return render_template('producto_terminado/ajuste_form.html',
                           form=form, productos=productos)