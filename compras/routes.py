from flask_wtf import form

from compras import compras_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from forms import CompraForm
from models import db, Compra, DetalleCompra, MateriaPrima, Proveedor
import datetime
import uuid
from sqlalchemy import text


def _call_sp(sp_name, *args):
    placeholders = ', '.join([':p' + str(i) for i in range(len(args))])
    params = {'p' + str(i): v for i, v in enumerate(args)}
    db.session.execute(text(f'CALL {sp_name}({placeholders})'), params)
    db.session.commit()


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'COMPRAS',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


def generar_folio():
    return f'CMP-{uuid.uuid4().hex[:8].upper()}'


@compras_bp.route('/compras')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def listado():
    q      = request.args.get('q', '').strip()
    estado = request.args.get('estado', '').strip()

    sql    = 'SELECT * FROM vw_listado_compras WHERE 1=1'
    params = {}

    if estado:
        sql += ' AND estado = :estado'
        params['estado'] = estado

    compras = db.session.execute(text(sql), params).mappings().all()

    if q:
        q_lower = q.lower()
        compras = [
            c for c in compras
            if q_lower in (c['folio'] or '').lower()
            or q_lower in c['proveedor'].lower()
        ]

    return render_template('compras/listado.html', compras=compras, q=q, estado=estado)


@compras_bp.route('/compras/nueva', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def nueva():

    form = CompraForm()

    proveedores = Proveedor.query.filter_by(activo=True).order_by(Proveedor.nombre).all()
    materias    = MateriaPrima.query.filter_by(activo=True).order_by(MateriaPrima.nombre).all()

    form.proveedor_id.choices = [(p.id, p.nombre) for p in proveedores]
    form.materia_id.choices   = [(m.id, m.nombre) for m in materias]

    if form.validate_on_submit():

        proveedor_id = form.proveedor_id.data
        confirmar    = request.form.get('confirmar') == '1'

        materia_id = form.materia_id.data
        cantidad   = float(form.cantidad.data)
        unidad     = form.unidad_compra.data.strip()
        costo      = form.costo_unitario.data
        equiv      = form.equivalencia_unidad_base.data or 1.0

        try:
            folio = generar_folio()

            compra = Compra(
                folio=folio,
                proveedor_id=proveedor_id,
                estado='PENDIENTE',
                activo=True
            )
            db.session.add(compra)
            db.session.flush()

            detalle = DetalleCompra(
                compra_id=compra.id,
                materia_prima_id=materia_id,
                cantidad_comprada=cantidad,
                unidad_compra=unidad,
                equivalencia_unidad_base=equiv,
                costo_unitario=costo
            )
            db.session.add(detalle)

            compra.costo_total = round(cantidad * float(costo), 2)
            db.session.commit()

            registrar_bitacora('COMPRA_REGISTRADA', f'Compra {folio} registrada')

            if confirmar:
                _call_sp('sp_compra_confirmar', compra.id)
                registrar_bitacora('COMPRA_CONFIRMADA',
                                   f'Compra {folio} confirmada — inventario actualizado')
                flash(f'Compra {folio} registrada y confirmada.', 'success')
            else:
                flash(f'Compra {folio} registrada en estado PENDIENTE.', 'info')

            return redirect(url_for('compras.listado'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error al registrar compra: {e}')
            flash('Error al registrar la compra.', 'danger')

    return render_template('compras/form.html',
                           proveedores=proveedores,
                           materias=materias,
                           form=form)


@compras_bp.route('/compras/<int:id>')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def detalle(id):
    compra = db.session.get(Compra, id)
    if not compra or not compra.activo:
        flash('Compra no encontrada.', 'danger')
        return redirect(url_for('compras.listado'))

    detalles = db.session.execute(
        text('SELECT * FROM vw_detalle_compra WHERE id_compra = :id ORDER BY materia'),
        {'id': id}
    ).mappings().all()

    return render_template('compras/detalle.html', compra=compra, detalles=detalles)


@compras_bp.route('/compras/<int:id>/confirmar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def confirmar(id):
    compra = db.session.get(Compra, id)
    if not compra or not compra.activo:
        flash('Compra no encontrada.', 'danger')
        return redirect(url_for('compras.listado'))

    if compra.estado != 'PENDIENTE':
        flash('Solo se pueden confirmar compras en estado PENDIENTE.', 'warning')
        return redirect(url_for('compras.detalle', id=id))

    try:
        _call_sp('sp_compra_confirmar', id)
        registrar_bitacora('COMPRA_CONFIRMADA', f'Compra {compra.folio} confirmada')
        flash(f'Compra {compra.folio} confirmada. Inventario actualizado.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al confirmar compra: {e}')
        flash('Error al confirmar la compra.', 'danger')

    return redirect(url_for('compras.detalle', id=id))


@compras_bp.route('/compras/<int:id>/cancelar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def cancelar(id):
    compra = db.session.get(Compra, id)
    if not compra or not compra.activo:
        flash('Compra no encontrada.', 'danger')
        return redirect(url_for('compras.listado'))

    if compra.estado == 'CANCELADA':
        flash('Esta compra ya está cancelada.', 'warning')
        return redirect(url_for('compras.detalle', id=id))

    try:
        estado_anterior = compra.estado

        if estado_anterior == 'CONFIRMADA':
            detalles = DetalleCompra.query.filter_by(compra_id=id).all()
            for d in detalles:
                materia = db.session.get(MateriaPrima, d.materia_prima_id)
                if materia:
                    materia.stock_actual = max(
                        0,
                        float(materia.stock_actual) - (
                            float(d.cantidad_comprada) * float(d.equivalencia_unidad_base)
                        )
                    )

        compra.estado = 'CANCELADA'
        db.session.commit()

        registrar_bitacora(
            'COMPRA_CANCELADA',
            f'Compra {compra.folio} cancelada. Estado anterior: {estado_anterior}',
            severidad='ADVERTENCIA'
        )
        msg_extra = ' Inventario revertido.' if estado_anterior == 'CONFIRMADA' else ''
        flash(f'Compra {compra.folio} cancelada.{msg_extra}', 'warning')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al cancelar compra: {e}')
        flash('Error al cancelar la compra.', 'danger')

    return redirect(url_for('compras.detalle', id=id))