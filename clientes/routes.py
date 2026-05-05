from clientes import clientes_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, Cliente
from forms import ClienteForm
import datetime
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
            'modulo': 'CLIENTES',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')

@clientes_bp.route('/clientes')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    q = request.args.get('q', '').strip()
    clientes = db.session.execute(text('SELECT * FROM vw_listado_clientes')).mappings().all()
    if q:
        q_lower = q.lower()
        clientes = [c for c in clientes
                    if q_lower in c['nombre'].lower()
                    or q_lower in (c['correo'] or '').lower()]
    return render_template('clientes/listado.html', clientes=clientes, q=q)

@clientes_bp.route('/clientes/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def nuevo():
    form = ClienteForm()

    if form.validate_on_submit():
        existente = Cliente.query.filter_by(correo=form.correo.data).first()
        if existente:
            flash('Ya existe un cliente con ese correo electrónico.', 'danger')
            return render_template('clientes/form.html', form=form, titulo='Nuevo Cliente')

        try:
            _call_sp(
                'sp_cliente_insert',
                form.nombre.data,
                form.telefono.data or None,
                form.correo.data
            )
            registrar_bitacora('CLIENTE_CREADO', f'Cliente creado: {form.correo.data}')
            flash('Cliente registrado correctamente.', 'success')
            return redirect(url_for('clientes.listado'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_cliente_insert: {e}')
            flash('Error al registrar el cliente.', 'danger')

    return render_template('clientes/form.html', form=form, titulo='Nuevo Cliente')

@clientes_bp.route('/clientes/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def editar(id):
    cliente = db.session.get(Cliente, id)
    if not cliente:
        flash('Cliente no encontrado.', 'danger')
        return redirect(url_for('clientes.listado'))

    form = ClienteForm()

    if request.method == 'GET':
        form.nombre.data   = cliente.nombre
        form.telefono.data = cliente.telefono
        form.correo.data   = cliente.correo

    if form.validate_on_submit():
        existente = Cliente.query.filter_by(correo=form.correo.data).first()
        if existente and existente.id != id:
            flash('Ese correo ya está registrado en otro cliente.', 'danger')
            return render_template('clientes/form.html', form=form, titulo='Editar Cliente', cliente=cliente)

        try:
            _call_sp(
                'sp_cliente_update',
                id,
                form.nombre.data,
                form.telefono.data or None,
                form.correo.data,
                int(cliente.activo)
            )
            registrar_bitacora('CLIENTE_EDITADO', f'Cliente editado: {form.correo.data}')
            flash('Cliente actualizado correctamente.', 'success')
            return redirect(url_for('clientes.listado'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_cliente_update: {e}')
            flash('Error al actualizar el cliente.', 'danger')

    return render_template('clientes/form.html', form=form, titulo='Editar Cliente', cliente=cliente)

@clientes_bp.route('/clientes/desactivar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def desactivar(id):
    cliente = db.session.get(Cliente, id)
    if not cliente:
        flash('Cliente no encontrado.', 'danger')
        return redirect(url_for('clientes.listado'))

    try:
        _call_sp('sp_cliente_delete', id)
        registrar_bitacora('CLIENTE_DESACTIVADO', f'Cliente desactivado: {cliente.correo}')
        flash('Cliente desactivado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_cliente_delete: {e}')
        flash('Error al desactivar el cliente.', 'danger')

    return redirect(url_for('clientes.listado'))

@clientes_bp.route('/clientes/activar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def activar(id):
    cliente = db.session.get(Cliente, id)
    if not cliente:
        flash('Cliente no encontrado.', 'danger')
        return redirect(url_for('clientes.listado'))

    try:
        _call_sp(
            'sp_cliente_update',
            id,
            cliente.nombre,
            cliente.telefono,
            cliente.correo,
            1
        )
        registrar_bitacora('CLIENTE_ACTIVADO', f'Cliente activado: {cliente.correo}')
        flash('Cliente activado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al activar cliente: {e}')
        flash('Error al activar el cliente.', 'danger')

    return redirect(url_for('clientes.listado'))


@clientes_bp.route('/clientes/<int:id>/historial')
@login_required
@roles_required('ADMINISTRADOR')
def historial(id):
    cliente = db.session.get(Cliente, id)
    if not cliente:
        flash('Cliente no encontrado.', 'danger')
        return redirect(url_for('clientes.listado'))

    pedidos = db.session.execute(
        text('SELECT * FROM vw_historial_pedidos WHERE id_cliente = :id'),
        {'id': id}
    ).mappings().all()

    detalles_raw = db.session.execute(
        text('SELECT * FROM vw_historial_detalle WHERE id_cliente = :id'),
        {'id': id}
    ).mappings().all()

    detalles = {}
    for d in detalles_raw:
        pid = d['id_pedido']
        if pid not in detalles:
            detalles[pid] = []
        detalles[pid].append(d)

    return render_template('clientes/historial.html',
                           cliente=cliente, pedidos=pedidos, detalles=detalles)