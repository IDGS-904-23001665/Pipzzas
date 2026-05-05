from materias_primas import materias_primas_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, MateriaPrima
from forms import MateriaPrimaForm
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
            'modulo': 'INVENTARIO',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@materias_primas_bp.route('/materias-primas')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def listado():
    q = request.args.get('q', '').strip()

    materias = db.session.execute(
        text('SELECT * FROM vw_listado_materias_primas')
    ).mappings().all()

    if q:
        q_lower = q.lower()
        materias = [
            m for m in materias
            if q_lower in m['nombre'].lower()
            or q_lower in m['unidad_base'].lower()
        ]

    alertas = sum(1 for m in materias if m['estado_stock'] == 'ALERTA' and m['activo'])

    return render_template(
        'materias_primas/listado.html',
        materias=materias,
        alertas=alertas,
        q=q
    )


@materias_primas_bp.route('/materias-primas/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def nuevo():
    form = MateriaPrimaForm()

    if form.validate_on_submit():
        existente = MateriaPrima.query.filter_by(nombre=form.nombre.data).first()
        if existente:
            flash('Ya existe una materia prima con ese nombre.', 'danger')
            return render_template(
                'materias_primas/form.html',
                form=form,
                titulo='Nueva Materia Prima'
            )

        try:
            unidad = form.unidad_base.data
            nombre_materia = form.nombre.data.upper()

            if 'PIÑA' in nombre_materia and unidad not in ['kg', 'g']:
                unidad = 'kg'
                flash('La piña ha sido ajustada a Kilogramos para la precisión de la receta.', 'info')

            _call_sp(
                'sp_materia_insert',
                form.nombre.data,
                unidad,
                float(form.porcentaje_merma.data),
                float(form.stock_minimo.data),
                float(form.costo_unitario.data)
            )
            registrar_bitacora('MATERIA_CREADA', f'Materia prima creada: {form.nombre.data} en {unidad}')
            flash('Materia prima registrada correctamente.', 'success')
            return redirect(url_for('materias_primas.listado'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_materia_insert: {e}')
            flash('Error al registrar la materia prima.', 'danger')

    return render_template('materias_primas/form.html', form=form, titulo='Nueva Materia Prima')


@materias_primas_bp.route('/materias-primas/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def editar(id):
    materia = db.session.get(MateriaPrima, id)
    if not materia:
        flash('Materia prima no encontrada.', 'danger')
        return redirect(url_for('materias_primas.listado'))

    form = MateriaPrimaForm()

    if request.method == 'GET':
        form.nombre.data          = materia.nombre
        form.unidad_base.data     = materia.unidad_base
        form.porcentaje_merma.data = materia.porcentaje_merma
        form.stock_minimo.data    = materia.stock_minimo
        form.costo_unitario.data  = materia.costo_unitario

    if form.validate_on_submit():
        try:
            _call_sp(
                'sp_materia_update',
                id,
                float(form.porcentaje_merma.data),
                float(form.stock_minimo.data),
                float(form.costo_unitario.data),
                int(materia.activo)
            )
            registrar_bitacora('MATERIA_EDITADA', f'Materia prima editada: {materia.nombre}')
            flash('Materia prima actualizada correctamente.', 'success')
            return redirect(url_for('materias_primas.listado'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_materia_update: {e}')
            flash('Error al actualizar la materia prima.', 'danger')

    return render_template(
        'materias_primas/form.html',
        form=form,
        titulo='Editar Materia Prima',
        materia=materia
    )


@materias_primas_bp.route('/materias-primas/desactivar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def desactivar(id):
    materia = db.session.get(MateriaPrima, id)
    if not materia:
        flash('Materia prima no encontrada.', 'danger')
        return redirect(url_for('materias_primas.listado'))

    try:
        _call_sp('sp_materia_delete', id)
        registrar_bitacora('MATERIA_DESACTIVADA', f'Materia prima desactivada: {materia.nombre}')
        flash('Materia prima desactivada correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_materia_delete: {e}')
        flash('Error al desactivar la materia prima.', 'danger')

    return redirect(url_for('materias_primas.listado'))


@materias_primas_bp.route('/materias-primas/activar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def activar(id):
    materia = db.session.get(MateriaPrima, id)
    if not materia:
        flash('Materia prima no encontrada.', 'danger')
        return redirect(url_for('materias_primas.listado'))

    try:
        _call_sp(
            'sp_materia_update',
            id,
            float(materia.porcentaje_merma),
            float(materia.stock_minimo),
            float(materia.costo_unitario),
            1
        )
        registrar_bitacora('MATERIA_ACTIVADA', f'Materia prima activada: {materia.nombre}')
        flash('Materia prima activada correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al activar materia prima: {e}')
        flash('Error al activar la materia prima.', 'danger')

    return redirect(url_for('materias_primas.listado'))


@materias_primas_bp.route('/recetas-pizzas')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def ver_recetas():
    recetas = db.session.execute(
        text('SELECT * FROM vw_recetas_detalladas')
    ).mappings().all()

    pizzas_recetas = {}
    for r in recetas:
        if r['pizza'] not in pizzas_recetas:
            pizzas_recetas[r['pizza']] = []
        pizzas_recetas[r['pizza']].append({
            'ingrediente': r['ingrediente'],
            'medida': r['medida_exacta']
        })

    return render_template('materias_primas/recetas.html', recetas=pizzas_recetas)