from recetas import recetas_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, MateriaPrima, ProductoTerminado, RecetaHistorial
from forms import ProductoRecetaForm, IngredienteForm
import datetime
import json
from sqlalchemy import text


def _call_sp_raw(sp_name, *args):
    with db.engine.connect() as conn:
        cur = conn.connection.cursor()
        placeholders = ', '.join(['%s'] * len(args))
        cur.execute(f'CALL {sp_name}({placeholders})', args)
        conn.connection.commit()


def _call_sp_raw_scalar(sp_name, *args):
    with db.engine.connect() as conn:
        cur = conn.connection.cursor()
        placeholders = ', '.join(['%s'] * len(args))
        cur.execute(f'CALL {sp_name}({placeholders})', args)
        row = cur.fetchone()
        if row and cur.description:
            keys = [d[0] for d in cur.description]
            return dict(zip(keys, row))
        return None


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
    try:
        result = _call_view(view_name, filters)
        if result:
            return result[0]
        return default
    except Exception as e:
        current_app.logger.warning(f'Vista scalar fallida {view_name}: {e}')
        return default


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'RECETAS',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


def _guardar_historial(receta, accion, detalle=''):
    db.session.refresh(receta)
    snapshot = [
        {
            'id_materia': ing.materia_prima_id,
            'nombre': ing.materia_prima.nombre,
            'cantidad': _cantidad_para_mostrar(float(ing.cantidad), ing.materia_prima.unidad_base),
            'unidad': _unidad_para_mostrar(float(ing.cantidad), ing.materia_prima.unidad_base)
        }
        for ing in receta.ingredientes
    ]
    entrada = RecetaHistorial(
        receta_id=receta.id,
        usuario_id=current_user.id,
        accion=accion,
        detalle=detalle,
        snapshot_json=json.dumps(snapshot, ensure_ascii=False)
    )
    db.session.add(entrada)
    db.session.commit()


_UNIDADES_PESO   = {'kg'}
_UNIDADES_VOLUMEN = {'litro', 'litros', 'l', 'lt', 'lts'}
_UNIDADES_PIEZA   = {'pieza', 'piezas', 'pza', 'unidad'}

def _cantidad_para_mostrar(cantidad_bd, unidad_base):
    ub = (unidad_base or '').lower().strip()
    if ub in _UNIDADES_PIEZA:
        return round(cantidad_bd)
    if ub in _UNIDADES_PESO or ub in _UNIDADES_VOLUMEN:
        return round(cantidad_bd * 1000)
    return cantidad_bd

def _unidad_para_mostrar(cantidad_bd, unidad_base):
    ub = (unidad_base or '').lower().strip()
    if ub in _UNIDADES_PESO:
        return 'g'
    if ub in _UNIDADES_VOLUMEN:
        return 'ml'
    if ub in _UNIDADES_PIEZA:
        return 'pza'
    return unidad_base

def _cantidad_para_bd(cantidad_usuario, unidad_materia_base):
    ub = (unidad_materia_base or '').lower().strip()
    if ub in _UNIDADES_PIEZA:
        return float(cantidad_usuario)
    if ub in _UNIDADES_PESO or ub in _UNIDADES_VOLUMEN:
        return cantidad_usuario / 1000.0
    return float(cantidad_usuario)


@recetas_bp.route('/recetas')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def listado():
    q = request.args.get('q', '').strip()
    if q:
        recetas = [r for r in _call_view('vw_recetas_listar') if q.lower() in r['nombre'].lower()]
    else:
        recetas = _call_view('vw_recetas_listar')
    return render_template('recetas/listado.html', recetas=recetas, q=q)


@recetas_bp.route('/recetas/nueva', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def nueva():
    form = ProductoRecetaForm()

    if form.validate_on_submit():
        nombre_producto = form.nombre.data

        existente = ProductoTerminado.query.filter_by(nombre=nombre_producto, activo=True).first()
        if existente:
            flash('Ya existe un producto con ese nombre.', 'danger')
            return render_template('recetas/form_receta.html', form=form, titulo='Nueva Receta')

        try:
            _call_sp_raw(
                'sp_receta_insert',
                nombre_producto,
                form.descripcion.data or None,
                float(form.precio.data),
                form.rendimiento.data
            )
        except Exception as e:
            current_app.logger.error(f'Error sp_receta_insert: {e}')
            flash(f'Error al crear la receta: {e}', 'danger')
            return render_template('recetas/form_receta.html', form=form, titulo='Nueva Receta')

        registrar_bitacora('RECETA_CREADA', f'Producto/receta creado: {nombre_producto}')

        try:
            with db.engine.connect() as conn:
                cur = conn.connection.cursor()
                cur.execute('''
                    SELECT r.id_receta
                    FROM receta r
                    JOIN producto p ON p.id_producto = r.id_producto
                    WHERE p.nombre = %s AND r.activo = 1
                    ORDER BY r.id_receta DESC
                    LIMIT 1
                ''', (nombre_producto,))
                row = cur.fetchone()
                if row:
                    flash('Receta creada correctamente. Ahora agrega los ingredientes.', 'success')
                    return redirect(url_for('recetas.editar', id=row[0]))
        except Exception as e:
            current_app.logger.error(f'Error buscando receta recién creada: {e}')

        flash('Receta creada pero no se pudo redirigir. Búscala en el listado.', 'warning')
        return redirect(url_for('recetas.listado'))

    return render_template('recetas/form_receta.html', form=form, titulo='Nueva Receta')


@recetas_bp.route('/recetas/eliminar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def eliminar(id):
    from models import Receta
    receta = db.session.get(Receta, id)
    if not receta:
        flash('Receta no encontrada.', 'danger')
        return redirect(url_for('recetas.listado'))

    ordenes_data = _call_view_scalar('vw_receta_ordenes_activas', {'id_receta': id})
    total_ordenes = ordenes_data.get('total_ordenes_activas', 0) if ordenes_data else 0

    if total_ordenes > 0:
        flash('No se puede eliminar: la receta tiene órdenes de producción activas.', 'danger')
        return redirect(url_for('recetas.listado'))

    try:
        _call_sp_raw('sp_receta_delete', id)
        registrar_bitacora('RECETA_ELIMINADA', f'Receta desactivada: {receta.producto.nombre}', 'WARNING')
        flash('Receta desactivada correctamente.', 'success')
    except Exception as e:
        current_app.logger.error(f'Error sp_receta_delete: {e}')
        flash('Error al desactivar la receta.', 'danger')

    return redirect(url_for('recetas.listado'))


@recetas_bp.route('/recetas/<int:id>/ingrediente/agregar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def agregar_ingrediente(id):
    from models import Receta
    receta = db.session.get(Receta, id)
    if not receta:
        flash('Receta no encontrada.', 'danger')
        return redirect(url_for('recetas.listado'))

    form = ProductoRecetaForm()
    ingrediente_form = IngredienteForm()

    if request.form.get('precio'):
        form.precio.data = request.form.get('precio', type=float)
    else:
        form.precio.data = receta.producto.precio_venta

    if request.form.get('rendimiento'):
        form.rendimiento.data = request.form.get('rendimiento', type=int)
    else:
        form.rendimiento.data = receta.cantidad_produce

    materias = MateriaPrima.query.filter_by(activo=True).order_by(MateriaPrima.nombre).all()
    ingrediente_form.materia_prima_id.choices = (
        [(0, '-- Selecciona un ingrediente --')] +
        [(m.id, m.nombre) for m in materias]
    )

    form.nombre.data = receta.producto.nombre
    form.descripcion.data = receta.producto.descripcion

    if ingrediente_form.validate_on_submit():
        if ingrediente_form.materia_prima_id.data <= 0:
            flash('Selecciona un ingrediente válido.', 'danger')
            return redirect(url_for('recetas.editar', id=id))

        cantidad_usuario = float(ingrediente_form.cantidad.data)
        unidad_selector  = request.form.get('unidad', 'g')

        materia = MateriaPrima.query.get(ingrediente_form.materia_prima_id.data)
        if not materia:
            flash('Materia prima no encontrada.', 'danger')
            return redirect(url_for('recetas.editar', id=id))

        cantidad_bd = _cantidad_para_bd(cantidad_usuario, materia.unidad_base)

        existe = _call_view_scalar('vw_ingrediente_existe', {
            'id_receta': id,
            'id_materia': ingrediente_form.materia_prima_id.data
        })

        if existe and existe.get('id_detalle_receta'):
            flash('Ese ingrediente ya está en la receta. Edita su cantidad directamente.', 'warning')
            return redirect(url_for('recetas.editar', id=id))

        try:
            _call_sp_raw(
                'sp_ingrediente_insert',
                id,
                ingrediente_form.materia_prima_id.data,
                cantidad_bd
            )
            _guardar_historial(
                receta, 'INGREDIENTE_AGREGADO',
                f'Agregado: {materia.nombre} — {cantidad_usuario} {unidad_selector} '
                f'({cantidad_bd:.4f} {materia.unidad_base} en BD)'
            )
            registrar_bitacora('INGREDIENTE_AGREGADO', f'Ingrediente agregado a receta {id}')
            flash('Ingrediente agregado correctamente.', 'success')
            return redirect(url_for('recetas.editar', id=id))

        except Exception as e:
            current_app.logger.error(f'Error sp_ingrediente_insert: {e}')
            flash('Error al agregar el ingrediente.', 'danger')

    ingredientes_raw = _call_view('vw_receta_ingredientes', {'id_receta': id})
    ingredientes = _preparar_ingredientes_para_template(ingredientes_raw)
    costo_total = sum(float(i.get('subtotal', 0)) for i in ingredientes_raw)

    return render_template(
        'recetas/editar.html',
        receta=receta,
        form=form,
        ingrediente_form=ingrediente_form,
        ingredientes=ingredientes,
        costo_total=costo_total,
        titulo='Editar Receta'
    )


@recetas_bp.route('/recetas/<int:id>/ingrediente/<int:id_detalle>/editar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def editar_ingrediente(id, id_detalle):
    from models import Receta
    receta = db.session.get(Receta, id)
    if not receta:
        flash('Receta no encontrada.', 'danger')
        return redirect(url_for('recetas.listado'))

    cantidad_bd = request.form.get('cantidad', type=float)

    if not cantidad_bd or cantidad_bd <= 0:
        flash('La cantidad debe ser mayor a 0.', 'danger')
        return redirect(url_for('recetas.editar', id=id))

    try:
        _call_sp_raw('sp_ingrediente_update', id_detalle, cantidad_bd)
        _guardar_historial(
            receta, 'INGREDIENTE_EDITADO',
            f'Cantidad actualizada en detalle {id_detalle}: {cantidad_bd}'
        )
        registrar_bitacora('INGREDIENTE_EDITADO',
                           f'Ingrediente {id_detalle} actualizado en receta {id}')
        flash('Cantidad actualizada correctamente.', 'success')
    except Exception as e:
        current_app.logger.error(f'Error sp_ingrediente_update: {e}')
        flash('Error al actualizar la cantidad.', 'danger')

    return redirect(url_for('recetas.editar', id=id))


@recetas_bp.route('/recetas/<int:id>/ingrediente/<int:id_detalle>/eliminar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def eliminar_ingrediente(id, id_detalle):
    from models import Receta
    receta = db.session.get(Receta, id)
    if not receta:
        flash('Receta no encontrada.', 'danger')
        return redirect(url_for('recetas.listado'))

    total_data = _call_view_scalar('vw_receta_total_ingredientes', {'id_receta': id})
    total = total_data.get('total_ingredientes', 0) if total_data else 0

    if total <= 1:
        flash('La receta debe tener al menos un ingrediente.', 'danger')
        return redirect(url_for('recetas.editar', id=id))

    try:
        _guardar_historial(receta, 'INGREDIENTE_ELIMINADO',
                           f'Eliminado detalle {id_detalle}')
        _call_sp_raw('sp_ingrediente_delete', id_detalle)
        registrar_bitacora('INGREDIENTE_ELIMINADO',
                           f'Ingrediente {id_detalle} eliminado de receta {id}', 'WARNING')
        flash('Ingrediente eliminado.', 'success')
    except Exception as e:
        current_app.logger.error(f'Error sp_ingrediente_delete: {e}')
        flash('Error al eliminar el ingrediente.', 'danger')

    return redirect(url_for('recetas.editar', id=id))


def _preparar_ingredientes_para_template(ingredientes_raw):
    resultado = []
    for ing in ingredientes_raw:
        cantidad_bd    = float(ing.get('cantidad', 0))
        unidad_base    = ing.get('unidad_base', 'g')
        cantidad_visual = _cantidad_para_mostrar(cantidad_bd, unidad_base)
        unidad_visual   = _unidad_para_mostrar(cantidad_bd, unidad_base)

        item = dict(ing)
        item['cantidad_visual'] = cantidad_visual
        item['unidad_visual']   = unidad_visual
        resultado.append(item)
    return resultado


@recetas_bp.route('/recetas/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def editar(id):
    from models import Receta
    receta = db.session.get(Receta, id)
    if not receta or not receta.activo:
        flash('Receta no encontrada.', 'danger')
        return redirect(url_for('recetas.listado'))

    form = ProductoRecetaForm()
    ingrediente_form = IngredienteForm()

    materias = MateriaPrima.query.filter_by(activo=True).order_by(MateriaPrima.nombre).all()
    ingrediente_form.materia_prima_id.choices = (
        [(0, '-- Selecciona un ingrediente --')] +
        [(m.id, m.nombre) for m in materias]
    )

    if request.method == 'POST':
        id_detalle_form = request.args.get('id_detalle')
        if id_detalle_form:
            try:
                nueva_cantidad = float(request.form.get('cantidad', 0))
                _call_sp_raw('sp_ingrediente_update', id_detalle_form, nueva_cantidad)
                flash('Cantidad actualizada.', 'success')
            except Exception as e:
                current_app.logger.error(f'Error update rápido: {e}')
                flash('Error al actualizar cantidad.', 'danger')
            return redirect(url_for('recetas.editar', id=id))

        if 'guardar_receta' in request.form:
            form.precio.data      = request.form.get('precio', type=float)
            form.rendimiento.data = request.form.get('rendimiento', type=int)
            form.nombre.data      = receta.producto.nombre
            form.descripcion.data = receta.producto.descripcion

            if form.validate_on_submit():
                try:
                    _call_sp_raw('sp_receta_update', id, form.rendimiento.data)
                    _call_sp_raw(
                        'sp_producto_update',
                        receta.producto_id,
                        float(form.precio.data),
                        int(receta.producto.activo)
                    )
                    _guardar_historial(receta, 'RECETA_EDITADA', 'Precio/rendimiento actualizado')
                    registrar_bitacora('RECETA_EDITADA', f'Receta editada: {receta.producto.nombre}')
                    flash('Receta actualizada correctamente.', 'success')
                    return redirect(url_for('recetas.editar', id=id))
                except Exception as e:
                    current_app.logger.error(f'Error al editar receta: {e}')
                    flash('Error al actualizar la receta.', 'danger')
    else:
        form.nombre.data      = receta.producto.nombre
        form.descripcion.data = receta.producto.descripcion
        form.precio.data      = receta.producto.precio_venta
        form.rendimiento.data = receta.cantidad_produce

    ingredientes_raw = _call_view('vw_receta_ingredientes', {'id_receta': id})
    ingredientes     = _preparar_ingredientes_para_template(ingredientes_raw)
    costo_total      = sum(float(i.get('subtotal', 0)) for i in ingredientes_raw)

    return render_template(
        'recetas/editar.html',
        receta=receta,
        form=form,
        ingrediente_form=ingrediente_form,
        ingredientes=ingredientes,
        costo_total=costo_total,
        titulo='Editar Receta'
    )


@recetas_bp.route('/recetas/<int:id>/historial')
@login_required
@roles_required('ADMINISTRADOR', 'PRODUCCION')
def historial(id):
    from models import Receta
    receta = db.session.get(Receta, id)
    if not receta:
        flash('Receta no encontrada.', 'danger')
        return redirect(url_for('recetas.listado'))

    entradas = (RecetaHistorial.query
                .filter_by(receta_id=id)
                .order_by(RecetaHistorial.fecha.desc())
                .all())

    return render_template('recetas/historial.html', receta=receta, entradas=entradas)