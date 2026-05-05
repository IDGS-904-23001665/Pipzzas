from repartidores import repartidores_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, Repartidor
from sqlalchemy import text
import datetime

def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'REPARTIDORES',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario,
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@repartidores_bp.route('/repartidores')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    repartidores = db.session.execute(
        text('''
            SELECT r.*,
                   (SELECT COUNT(*) FROM pedido_online po
                    WHERE po.id_repartidor = r.id_repartidor
                    AND po.estatus = 'ENTREGADO') AS total_entregas
            FROM repartidor r
            ORDER BY r.activo DESC, r.nombre
        ''')
    ).mappings().all()

    return render_template('repartidores/listado.html', repartidores=repartidores)


from forms import RepartidorForm

@repartidores_bp.route('/repartidores/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def nuevo():
    form = RepartidorForm()
    
    if request.method == 'POST' and form.validate_on_submit():
        try:
            repartidor = Repartidor(
                nombre=form.nombre.data,
                telefono=form.telefono.data or None,
                vehiculo=form.vehiculo.data,
                disponible=True,
                activo=True
            )
            db.session.add(repartidor)
            db.session.commit()
            registrar_bitacora('REPARTIDOR_CREADO', f'Repartidor creado: {form.nombre.data}')
            flash(f'Repartidor "{form.nombre.data}" registrado correctamente.', 'success')
            return redirect(url_for('repartidores.listado'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error crear repartidor: {e}')
            flash('Error al registrar el repartidor.', 'danger')
    
    return render_template('repartidores/form.html', titulo='Nuevo Repartidor', form=form)


@repartidores_bp.route('/repartidores/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def editar(id):
    repartidor = db.session.get(Repartidor, id)
    if not repartidor:
        flash('Repartidor no encontrado.', 'danger')
        return redirect(url_for('repartidores.listado'))

    form = RepartidorForm(obj=repartidor)
    
    if request.method == 'POST' and form.validate_on_submit():
        try:
            repartidor.nombre = form.nombre.data
            repartidor.telefono = form.telefono.data or None
            repartidor.vehiculo = form.vehiculo.data
            db.session.commit()
            registrar_bitacora('REPARTIDOR_EDITADO', f'Repartidor editado: {form.nombre.data}')
            flash('Repartidor actualizado correctamente.', 'success')
            return redirect(url_for('repartidores.listado'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error editar repartidor: {e}')
            flash('Error al actualizar el repartidor.', 'danger')
    
    return render_template('repartidores/form.html', titulo='Editar Repartidor', form=form)


@repartidores_bp.route('/repartidores/desactivar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def desactivar(id):
    repartidor = db.session.get(Repartidor, id)
    if not repartidor:
        flash('Repartidor no encontrado.', 'danger')
        return redirect(url_for('repartidores.listado'))

    try:
        repartidor.activo = False
        repartidor.disponible = False
        db.session.commit()
        registrar_bitacora('REPARTIDOR_DESACTIVADO', f'Repartidor desactivado: {repartidor.nombre}')
        flash(f'Repartidor "{repartidor.nombre}" desactivado.', 'warning')
    except Exception as e:
        db.session.rollback()
        flash('Error al desactivar.', 'danger')

    return redirect(url_for('repartidores.listado'))


@repartidores_bp.route('/repartidores/activar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def activar(id):
    repartidor = db.session.get(Repartidor, id)
    if not repartidor:
        flash('Repartidor no encontrado.', 'danger')
        return redirect(url_for('repartidores.listado'))

    try:
        repartidor.activo     = True
        repartidor.disponible = True
        db.session.commit()
        registrar_bitacora('REPARTIDOR_ACTIVADO', f'Repartidor activado: {repartidor.nombre}')
        flash(f'Repartidor "{repartidor.nombre}" activado.', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Error al activar.', 'danger')

    return redirect(url_for('repartidores.listado'))