from proveedores import proveedores_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, Proveedor, Compra
from forms import ProveedorForm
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
            'modulo': 'PROVEEDORES',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')

@proveedores_bp.route('/proveedores')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    q = request.args.get('q', '').strip()
    proveedores = db.session.execute(
        text('SELECT * FROM vw_listado_proveedores')
    ).mappings().all()
    if q:
        q_lower = q.lower()
        proveedores = [p for p in proveedores
                       if q_lower in p['nombre'].lower()
                       or q_lower in (p['correo'] or '').lower()]
    return render_template('proveedores/listado.html', proveedores=proveedores, q=q)

@proveedores_bp.route('/proveedores/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def nuevo():
    form = ProveedorForm()

    if form.validate_on_submit():
        existente = Proveedor.query.filter_by(correo=form.correo.data).first()
        if existente:
            flash('Ya existe un proveedor con ese correo electrónico.', 'danger')
            return render_template('proveedores/form.html', form=form, titulo='Nuevo Proveedor')

        try:
            _call_sp(
                'sp_proveedor_insert',
                form.nombre.data,
                form.telefono.data or None,
                form.correo.data,
                form.insumos_suministra.data or None
            )
            registrar_bitacora('PROVEEDOR_CREADO', f'Proveedor creado: {form.correo.data}')
            flash('Proveedor registrado correctamente.', 'success')
            return redirect(url_for('proveedores.listado'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_proveedor_insert: {e}')
            flash('Error al registrar el proveedor.', 'danger')

    return render_template('proveedores/form.html', form=form, titulo='Nuevo Proveedor')

@proveedores_bp.route('/proveedores/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def editar(id):
    proveedor = db.session.get(Proveedor, id)
    if not proveedor:
        flash('Proveedor no encontrado.', 'danger')
        return redirect(url_for('proveedores.listado'))

    form = ProveedorForm()

    if request.method == 'GET':
        form.nombre.data             = proveedor.nombre
        form.telefono.data           = proveedor.telefono
        form.correo.data             = proveedor.correo
        form.insumos_suministra.data = proveedor.insumos_suministra

    if form.validate_on_submit():
        existente = Proveedor.query.filter_by(correo=form.correo.data).first()
        if existente and existente.id != id:
            flash('Ese correo ya está registrado en otro proveedor.', 'danger')
            return render_template('proveedores/form.html', form=form, titulo='Editar Proveedor', proveedor=proveedor)

        try:
            _call_sp(
                'sp_proveedor_update',
                id,
                form.nombre.data,
                form.telefono.data or None,
                form.correo.data,
                form.insumos_suministra.data or None,
                int(proveedor.activo)
            )
            registrar_bitacora('PROVEEDOR_EDITADO', f'Proveedor editado: {form.correo.data}')
            flash('Proveedor actualizado correctamente.', 'success')
            return redirect(url_for('proveedores.listado'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_proveedor_update: {e}')
            flash('Error al actualizar el proveedor.', 'danger')

    return render_template('proveedores/form.html', form=form, titulo='Editar Proveedor', proveedor=proveedor)

@proveedores_bp.route('/proveedores/desactivar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def desactivar(id):
    proveedor = db.session.get(Proveedor, id)
    if not proveedor:
        flash('Proveedor no encontrado.', 'danger')
        return redirect(url_for('proveedores.listado'))

    compras_activas = Compra.query.filter_by(
        proveedor_id=id,
        activo=True,
        estado='PENDIENTE'
    ).count()

    if compras_activas > 0:
        flash(
            f'No se puede desactivar: tiene {compras_activas} compra(s) activa(s) asociada(s).',
            'warning'
        )
        return redirect(url_for('proveedores.listado'))

    try:
        _call_sp('sp_proveedor_delete', id)
        registrar_bitacora('PROVEEDOR_DESACTIVADO', f'Proveedor desactivado: {proveedor.correo}')
        flash('Proveedor desactivado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_proveedor_delete: {e}')
        flash('Error al desactivar el proveedor.', 'danger')

    return redirect(url_for('proveedores.listado'))

@proveedores_bp.route('/proveedores/activar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def activar(id):
    proveedor = db.session.get(Proveedor, id)
    if not proveedor:
        flash('Proveedor no encontrado.', 'danger')
        return redirect(url_for('proveedores.listado'))

    try:
        _call_sp(
            'sp_proveedor_update',
            id,
            proveedor.nombre,
            proveedor.telefono,
            proveedor.correo,
            proveedor.insumos_suministra,
            1
        )
        registrar_bitacora('PROVEEDOR_ACTIVADO', f'Proveedor activado: {proveedor.correo}')
        flash('Proveedor activado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al activar proveedor: {e}')
        flash('Error al activar el proveedor.', 'danger')

    return redirect(url_for('proveedores.listado'))