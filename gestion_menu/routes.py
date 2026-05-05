import os
import uuid
from decorators import roles_required
from forms import ProductoForm
from gestion_menu import gestion_menu_bp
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
            'modulo': 'GESTION_MENU',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')

EXTENSIONES_PERMITIDAS = {'png', 'jpg', 'jpeg', 'webp'}

def extension_permitida(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in EXTENSIONES_PERMITIDAS


@gestion_menu_bp.route('/gestion-menu')
@login_required
@roles_required('ADMINISTRADOR')
def listado():
    categoria = request.args.get('categoria', '').strip()

    sql    = 'SELECT * FROM vw_menu_online WHERE 1=1'
    params = {}

    if categoria:
        sql += ' AND categoria = :categoria'
        params['categoria'] = categoria

    sql += ' ORDER BY categoria, nombre'

    productos = db.session.execute(text(sql), params).mappings().all()

    categorias = db.session.execute(
        text('SELECT DISTINCT categoria FROM menu_online WHERE activo = 1 AND categoria IS NOT NULL ORDER BY categoria')
    ).scalars().all()

    return render_template('gestion_menu/listado.html',
                           productos=productos,
                           categorias=categorias,
                           categoria_actual=categoria)


@gestion_menu_bp.route('/gestion-menu/visibilidad/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def toggle_visibilidad(id):
    try:
        db.session.execute(
            text('CALL sp_menu_online_toggle_visibilidad(:id)'),
            {'id': id}
        )
        db.session.commit()
        registrar_bitacora('MENU_VISIBILIDAD', f'Item #{id} visibilidad cambiada')
        flash('Visibilidad actualizada.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error toggle visibilidad: {e}')
        flash('Error al cambiar la visibilidad.', 'danger')

    return redirect(url_for('gestion_menu.listado'))


@gestion_menu_bp.route('/gestion-menu/precio', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def actualizar_precio():
    id_item = request.form.get('id_item', type=int)
    precio  = request.form.get('precio', type=float)

    if not id_item or precio is None:
        flash('Datos inválidos.', 'danger')
        return redirect(url_for('gestion_menu.listado'))

    try:
        db.session.execute(
            text('CALL sp_menu_online_actualizar_precio(:id, :p, :u)'),
            {'id': id_item, 'p': precio, 'u': current_user.id}
        )

        db.session.execute(text("""
            UPDATE producto p
            JOIN menu_online m ON m.id_producto = p.id_producto
            SET p.precio = :precio
            WHERE m.id_item = :id_item
        """), {'precio': precio, 'id_item': id_item})

        db.session.commit()
        registrar_bitacora('MENU_PRECIO_ACTUALIZADO',
                           f'Item #{id_item} nuevo precio: ${precio}')
        flash('Precio actualizado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        msg = str(e)
        if 'costo' in msg.lower():
            flash('El precio no puede ser menor al costo de producción.', 'danger')
        else:
            current_app.logger.error(f'Error actualizar precio menu: {e}')
            flash('Error al actualizar el precio.', 'danger')

    return redirect(url_for('gestion_menu.listado'))


@gestion_menu_bp.route('/gestion-menu/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def nuevo_producto():
    form = ProductoForm()

    if form.validate_on_submit():
        imagen_url = None
        ruta_destino = None
        archivo = form.imagen.data

        if archivo and archivo.filename:
            ext = archivo.filename.rsplit('.', 1)[1].lower()
            nombre_archivo = f"{uuid.uuid4().hex}.{ext}"
            ruta_destino = os.path.join(current_app.config['UPLOAD_FOLDER'], nombre_archivo)
            archivo.save(ruta_destino)
            imagen_url = f"uploads/menu/{nombre_archivo}"

        try:
            db.session.execute(
                text('CALL sp_menu_online_insertar(:n, :d, :c, :p, :i, :v)'),
                {
                    'n': form.nombre.data,
                    'd': form.descripcion.data or None,
                    'c': form.categoria.data,
                    'p': float(form.precio_online.data),
                    'i': imagen_url,
                    'v': 1 if form.visible_online.data else 0
                }
            )
            db.session.commit()
            registrar_bitacora('MENU_PRODUCTO_CREADO', f'Producto creado: {form.nombre.data}')
            flash(f'Producto "{form.nombre.data}" registrado correctamente.', 'success')
            return redirect(url_for('gestion_menu.listado'))

        except Exception as e:
            if ruta_destino and os.path.exists(ruta_destino):
                try:
                    os.remove(ruta_destino)
                except:
                    pass
            db.session.rollback()
            current_app.logger.error(f'Error registrar producto menu: {e}')
            flash('Error al registrar el producto.', 'danger')

    return render_template('gestion_menu/nuevo.html', form=form)


@gestion_menu_bp.route('/gestion-menu/editar/<int:id_item>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def editar_producto(id_item):
    producto = db.session.execute(
        text('SELECT * FROM menu_online WHERE id_item = :id'),
        {'id': id_item}
    ).mappings().first()

    if not producto:
        flash('Producto no encontrado.', 'danger')
        return redirect(url_for('gestion_menu.listado'))

    form = ProductoForm()

    if form.validate_on_submit():
        imagen_url = producto['imagen_url']
        imagen_anterior = producto['imagen_url']
        nueva_ruta_destino = None
        archivo = form.imagen.data

        try:
            if archivo and archivo.filename:
                ext = archivo.filename.rsplit('.', 1)[1].lower()
                nombre_archivo = f"{uuid.uuid4().hex}.{ext}"
                nueva_ruta_destino = os.path.join(current_app.config['UPLOAD_FOLDER'], nombre_archivo)
                archivo.save(nueva_ruta_destino)
                imagen_url = f"uploads/menu/{nombre_archivo}"

            db.session.execute(text("""
                UPDATE menu_online
                SET nombre = :n, descripcion = :d, categoria = :c,
                    precio_online = :p, imagen_url = :i, visible_online = :v
                WHERE id_item = :id
            """), {
                'id': id_item,
                'n': form.nombre.data,
                'd': form.descripcion.data or None,
                'c': form.categoria.data,
                'p': float(form.precio_online.data),
                'i': imagen_url,
                'v': 1 if form.visible_online.data else 0
            })
            db.session.commit()

            if archivo and archivo.filename and imagen_anterior:
                ruta_anterior = os.path.join(current_app.root_path, 'static', imagen_anterior)
                if os.path.exists(ruta_anterior):
                    try:
                        os.remove(ruta_anterior)
                    except:
                        pass

            registrar_bitacora('MENU_PRODUCTO_EDITADO', f'Producto editado: #{id_item} - {form.nombre.data}')
            flash(f'Producto "{form.nombre.data}" actualizado correctamente.', 'success')
            return redirect(url_for('gestion_menu.listado'))

        except Exception as e:
            if nueva_ruta_destino and os.path.exists(nueva_ruta_destino):
                try:
                    os.remove(nueva_ruta_destino)
                except:
                    pass
            db.session.rollback()
            current_app.logger.error(f'Error editar producto menu: {e}')
            flash('Error al actualizar el producto.', 'danger')

    elif request.method == 'GET':
        form.nombre.data         = producto['nombre']
        form.descripcion.data    = producto['descripcion']
        form.categoria.data      = producto['categoria']
        form.precio_online.data  = producto['precio_online']
        form.visible_online.data = bool(producto['visible_online'])

    return render_template('gestion_menu/editar.html', form=form, producto=producto)


@gestion_menu_bp.route('/gestion-menu/desde-receta', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def desde_receta():
    recetas = db.session.execute(text("""
        SELECT r.id_receta, p.nombre, p.descripcion, p.precio, p.id_producto
        FROM receta r
        JOIN producto p ON r.id_producto = p.id_producto
        WHERE r.activo = 1 AND p.activo = 1
          AND p.id_producto NOT IN (
              SELECT id_producto FROM menu_online
              WHERE activo = 1 AND id_producto IS NOT NULL
          )
        ORDER BY p.nombre
    """)).mappings().all()

    if request.method == 'POST':
        id_producto = request.form.get('id_producto', type=int)
        categoria   = request.form.get('categoria', '').strip()
        precio      = request.form.get('precio', type=float)
        visible     = 1 if request.form.get('visible_online') else 0

        if not id_producto or not categoria or not precio:
            flash('Todos los campos son obligatorios.', 'danger')
            return redirect(url_for('gestion_menu.desde_receta'))

        producto = db.session.execute(
            text('SELECT * FROM producto WHERE id_producto = :id'),
            {'id': id_producto}
        ).mappings().first()

        if not producto:
            flash('Producto no encontrado.', 'danger')
            return redirect(url_for('gestion_menu.desde_receta'))

        ya_existe = db.session.execute(
            text('SELECT id_item FROM menu_online WHERE id_producto = :id AND activo = 1'),
            {'id': id_producto}
        ).first()

        if ya_existe:
            flash('Este producto ya está en el menú online.', 'warning')
            return redirect(url_for('gestion_menu.listado'))

        try:
            db.session.execute(text("""
                INSERT INTO menu_online
                    (nombre, descripcion, categoria, precio_online,
                     imagen_url, visible_online, activo, id_producto)
                VALUES
                    (:n, :d, :c, :p, NULL, :v, 1, :id)
            """), {
                'n':  producto['nombre'],
                'd':  producto['descripcion'],
                'c':  categoria,
                'p':  precio,
                'v':  visible,
                'id': id_producto
            })
            db.session.commit()
            registrar_bitacora('MENU_DESDE_RECETA',
                               f'Producto #{id_producto} ({producto["nombre"]}) agregado al menú desde receta')
            flash(f'"{producto["nombre"]}" agregado al menú correctamente.', 'success')
            return redirect(url_for('gestion_menu.listado'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error agregar desde receta: {e}')
            flash('Error al agregar el producto al menú.', 'danger')

    return render_template('gestion_menu/desde_receta.html', recetas=recetas)


@gestion_menu_bp.route('/gestion-menu/eliminar/<int:id_item>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def eliminar_producto(id_item):
    producto = db.session.execute(
        text('SELECT nombre FROM menu_online WHERE id_item = :id AND activo = 1'),
        {'id': id_item}
    ).mappings().first()

    if not producto:
        flash('Producto no encontrado.', 'danger')
        return redirect(url_for('gestion_menu.listado'))

    try:
        db.session.execute(
            text('UPDATE menu_online SET activo = 0 WHERE id_item = :id'),
            {'id': id_item}
        )
        db.session.commit()
        registrar_bitacora('MENU_PRODUCTO_ELIMINADO',
                           f'Producto eliminado del menú: {producto["nombre"]} (#{id_item})',
                           'WARNING')
        flash(f'"{producto["nombre"]}" eliminado del menú correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error eliminar producto menú: {e}')
        flash('Error al eliminar el producto.', 'danger')

    return redirect(url_for('gestion_menu.listado'))