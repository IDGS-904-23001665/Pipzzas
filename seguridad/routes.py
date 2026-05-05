from seguridad import seguridad_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, session, current_app, g
from flask_login import login_user, logout_user, login_required, current_user
from models import db, Usuario, Rol
from forms import LoginForm, UsuarioForm, RolForm
import datetime
import time
import secrets
from sqlalchemy import text

def registrar_bitacora(accion, detalle, modulo='SEGURIDAD', severidad='INFO', usuario=None):
    try:
        mongo = current_app.mongo
        mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': modulo,
            'severidad': severidad,
            'usuario': usuario or (current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA'),
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error al registrar bitacora: {e}')


def _call_sp(sp_name, *args):
    """Ejecuta un SP y hace commit. Lanza excepción si falla."""
    placeholders = ', '.join([':p' + str(i) for i in range(len(args))])
    params = {'p' + str(i): v for i, v in enumerate(args)}
    db.session.execute(text(f'CALL {sp_name}({placeholders})'), params)
    db.session.commit()


def verificar_sesion_unica():
    if not current_user.is_authenticated:
        return

    token_en_sesion = session.get('session_token')
    if not token_en_sesion:
        logout_user()
        return

    usuario = db.session.get(Usuario, current_user.id)
    
    if usuario and not usuario.activo:
        logout_user()
        session.clear()
        flash('TU CUENTA ESTA DESACTIVADA, CONTACTA AL ADMINISTRADOR', 'danger')
        return
    
    if not usuario or usuario.session_token != token_en_sesion:
        logout_user()
        session.clear()
        flash('Tu sesión fue cerrada porque iniciaste sesión en otro dispositivo.', 'warning')

@seguridad_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard.dashboard'))

    form = LoginForm()

    if form.validate_on_submit():
        usuario = Usuario.query.filter_by(nombre_usuario=form.nombre_usuario.data).first()

        if not usuario:
            registrar_bitacora(
                'LOGIN_FALLIDO',
                f'Usuario no encontrado: {form.nombre_usuario.data}',
                severidad='ADVERTENCIA',
                usuario=form.nombre_usuario.data
            )
            flash('Usuario o contraseña incorrectos. Por favor, verifica tus datos.', 'danger')
            return render_template('seguridad/login.html', form=form)
        
        if not usuario.activo:
            registrar_bitacora(
                'LOGIN_RECHAZADO',
                f'Intento de acceso a cuenta desactivada: {usuario.nombre_usuario}',
                severidad='ADVERTENCIA',
                usuario=usuario.nombre_usuario
            )
            flash('TU CUENTA ESTA DESACTIVADA, CONTACTA AL ADMINISTRADOR', 'danger')
            return render_template('seguridad/login.html', form=form)

        if usuario.bloqueado:
            registrar_bitacora(
                'LOGIN_BLOQUEADO',
                f'Intento en cuenta bloqueada: {usuario.nombre_usuario}',
                severidad='ALTA'
            )
            flash('Tu cuenta está bloqueada. Contacta al administrador para desbloquearla.', 'danger')
            return render_template('seguridad/login.html', form=form)

        if not usuario.check_password(form.password.data):
            usuario.intentos_fallidos += 1
            db.session.commit()
            db.session.refresh(usuario)

            if usuario.bloqueado:
                registrar_bitacora(
                    'CUENTA_BLOQUEADA',
                    'Bloqueada automáticamente por 5 intentos fallidos',
                    severidad='ALTA',
                    usuario=usuario.nombre_usuario
                )
                flash('Tu cuenta ha sido bloqueada por 5 intentos fallidos de inicio de sesión.', 'danger')
            else:
                restantes = 5 - usuario.intentos_fallidos
                registrar_bitacora(
                    'LOGIN_FALLIDO',
                    f'Contraseña incorrecta. Intentos restantes: {restantes}',
                    severidad='ADVERTENCIA',
                    usuario=usuario.nombre_usuario
                )
                flash(f'Contraseña incorrecta. Te quedan {restantes} intento(s) antes de que tu cuenta se bloquee.', 'danger')

            return render_template('seguridad/login.html', form=form)
        
        nuevo_token = secrets.token_hex(32)
        usuario.session_token = nuevo_token
        usuario.intentos_fallidos = 0
        usuario.ultimo_acceso = datetime.datetime.now()
        db.session.commit()

        session.permanent = True
        session['last_activity'] = time.time()
        session['session_token'] = nuevo_token
        login_user(usuario)

        registrar_bitacora('LOGIN_EXITOSO', 'Inicio de sesión correcto', usuario=usuario.nombre_usuario)
        flash(f'¡Bienvenido, {usuario.nombre_completo}!', 'success')

        next_page = request.args.get('next') or request.form.get('next')

        rutas_invalidas = ('/logout', '/login')
        if next_page and any(next_page.startswith(r) for r in rutas_invalidas):
            next_page = None

        if next_page and next_page.startswith('/'):
            return redirect(next_page)

        rol = usuario.rol.nombre
        if rol == 'ADMINISTRADOR':
            return redirect(url_for('dashboard.dashboard'))
        elif rol == 'VENTAS':
            return redirect(url_for('solicitudes.listado'))
        elif rol == 'PRODUCCION':
            return redirect(url_for('materias_primas.listado'))
        else:
            flash('Tu rol no tiene módulos asignados. Contacta al administrador.', 'warning')
            logout_user()
            return redirect(url_for('seguridad.login'))

    return render_template('seguridad/login.html', form=form)

@seguridad_bp.route('/logout')
@login_required
def logout():
    registrar_bitacora('LOGOUT', 'Cierre de sesión')

    usuario = db.session.get(Usuario, current_user.id)
    if usuario:
        usuario.session_token = None
        db.session.commit()

    session.pop('last_activity', None)
    session.pop('session_token', None)
    logout_user()
    flash('Sesión cerrada correctamente. ¡Hasta pronto!', 'info')
    return redirect(url_for('seguridad.login'))


@seguridad_bp.route('/usuarios')
@login_required
@roles_required('ADMINISTRADOR')
def listado_usuarios():
    q = request.args.get('q', '').strip()
    sql = '''
        SELECT * FROM vw_usuarios 
        ORDER BY activo DESC, nombre_completo ASC
    '''
    usuarios = db.session.execute(text(sql)).mappings().all()

    if q:
        q_lower = q.lower()
        usuarios = [
            u for u in usuarios
            if q_lower in u['nombre_completo'].lower()
            or q_lower in u['nombre_usuario'].lower()
            or q_lower in u['rol_nombre'].lower()
        ]

    return render_template('seguridad/usuarios.html', usuarios=usuarios, q=q)

@seguridad_bp.route('/usuarios/nuevo', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def nuevo_usuario():
    form = UsuarioForm()
    form.rol_id.choices = [(r.id, r.nombre) for r in Rol.query.all()]

    if form.validate_on_submit():
        existente = Usuario.query.filter_by(nombre_usuario=form.nombre_usuario.data).first()
        if existente:
            flash('Ya existe un usuario con ese nombre de usuario. Por favor, elige otro.', 'danger')
            return render_template('seguridad/usuario_form.html', form=form, titulo='Nuevo Usuario')

        if not form.password.data:
            form.password.errors.append('La contraseña es obligatoria al crear un nuevo usuario.')
            return render_template('seguridad/usuario_form.html', form=form, titulo='Nuevo Usuario')

        from werkzeug.security import generate_password_hash
        password_hash = generate_password_hash(form.password.data)
        try:
            _call_sp(
                'sp_usuario_insert',
                form.nombre_completo.data,
                form.nombre_usuario.data,
                password_hash,
                form.rol_id.data
            )
            registrar_bitacora('USUARIO_CREADO', f'Usuario creado: {form.nombre_usuario.data}')
            flash('Usuario creado correctamente.', 'success')
            return redirect(url_for('seguridad.listado_usuarios'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error sp_usuario_insert: {e}')
            flash('Ocurrió un error al crear el usuario.', 'danger')

    return render_template('seguridad/usuario_form.html', form=form, titulo='Nuevo Usuario')

@seguridad_bp.route('/usuarios/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def editar_usuario(id):
    usuario = db.session.get(Usuario, id)
    if not usuario:
        flash('No se encontró el usuario que buscas.', 'danger')
        return redirect(url_for('seguridad.listado_usuarios'))

    form = UsuarioForm()
    form.rol_id.choices = [(r.id, r.nombre) for r in Rol.query.all()]

    if request.method == 'GET':
        form.nombre_completo.data = usuario.nombre_completo
        form.nombre_usuario.data  = usuario.nombre_usuario
        form.rol_id.data          = usuario.rol_id

    if form.validate_on_submit():
        existente = Usuario.query.filter_by(nombre_usuario=form.nombre_usuario.data).first()
        if existente and existente.id != id:
            flash('Ese nombre de usuario ya está en uso por otro usuario.', 'danger')
            return render_template('seguridad/usuario_form.html', form=form, titulo='Editar Usuario', usuario=usuario)

        try:
            _call_sp(
                'sp_usuario_update',
                id,
                form.nombre_completo.data,
                form.nombre_usuario.data,
                form.rol_id.data,
                int(usuario.activo)
            )

            if form.password.data:
                usuario = db.session.get(Usuario, id)
                usuario.set_password(form.password.data)
                db.session.commit()

            registrar_bitacora('USUARIO_EDITADO', f'Usuario modificado: {form.nombre_usuario.data}')
            flash('Usuario actualizado correctamente.', 'success')
            return redirect(url_for('seguridad.listado_usuarios'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error al editar usuario: {e}')
            flash('Ocurrió un error al actualizar el usuario.', 'danger')

    return render_template('seguridad/usuario_form.html', form=form, titulo='Editar Usuario', usuario=usuario)

@seguridad_bp.route('/usuarios/eliminar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def eliminar_usuario(id):
    usuario = db.session.get(Usuario, id)
    if not usuario:
        flash('No se encontró el usuario que intentas desactivar.', 'danger')
        return redirect(url_for('seguridad.listado_usuarios'))
    if usuario.id == current_user.id:
        flash('No puedes desactivar tu propio usuario.', 'danger')
        return redirect(url_for('seguridad.listado_usuarios'))

    nombre = usuario.nombre_usuario
    try:
        _call_sp('sp_usuario_delete', id)
        registrar_bitacora('USUARIO_ELIMINADO', f'Usuario desactivado: {nombre}')
        flash('Usuario desactivado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error sp_usuario_delete: {e}')
        flash('Ocurrió un error al desactivar el usuario.', 'danger')

    return redirect(url_for('seguridad.listado_usuarios'))

@seguridad_bp.route('/usuarios/activar/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def activar_usuario(id):
    usuario = db.session.get(Usuario, id)
    if not usuario:
        flash('No se encontró el usuario que intentas activar.', 'danger')
        return redirect(url_for('seguridad.listado_usuarios'))

    try:
        _call_sp(
            'sp_usuario_update',
            id,
            usuario.nombre_completo,
            usuario.nombre_usuario,
            usuario.rol_id,
            1
        )
        registrar_bitacora('USUARIO_ACTIVADO', f'Usuario activado: {usuario.nombre_usuario}')
        flash('Usuario activado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al activar usuario: {e}')
        flash('Ocurrió un error al activar el usuario.', 'danger')

    return redirect(url_for('seguridad.listado_usuarios'))

@seguridad_bp.route('/usuarios/desbloquear/<int:id>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR')
def desbloquear_usuario(id):
    usuario = db.session.get(Usuario, id)
    if not usuario:
        flash('No se encontró el usuario que intentas desbloquear.', 'danger')
        return redirect(url_for('seguridad.listado_usuarios'))

    try:
        _call_sp('sp_usuario_desbloquear', id)
        registrar_bitacora('USUARIO_DESBLOQUEADO', f'Usuario desbloqueado: {usuario.nombre_usuario}')
        flash('Usuario desbloqueado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error al desbloquear usuario: {e}')
        flash('Ocurrió un error al desbloquear el usuario.', 'danger')

    return redirect(url_for('seguridad.listado_usuarios'))


@seguridad_bp.route('/roles')
@login_required
@roles_required('ADMINISTRADOR')
def listado_roles():
    roles = Rol.query.filter_by(activo=True).order_by(Rol.nombre).all()
    return render_template('seguridad/roles.html', roles=roles)


@seguridad_bp.route('/roles/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@roles_required('ADMINISTRADOR')
def editar_rol(id):
    rol = db.session.get(Rol, id)
    if not rol:
        flash('No se encontró el rol que buscas.', 'danger')
        return redirect(url_for('seguridad.listado_roles'))

    form = RolForm()

    if request.method == 'GET':
        form.descripcion.data = rol.descripcion

    if form.validate_on_submit():
        try:
            rol.descripcion = form.descripcion.data
            db.session.commit()
            registrar_bitacora(
                'ROL_EDITADO',
                f'Descripción del rol {rol.nombre} actualizada',
                severidad='INFO'
            )
            flash(f'Rol "{rol.nombre}" actualizado correctamente.', 'success')
            return redirect(url_for('seguridad.listado_roles'))
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error al editar rol: {e}')
            flash('Ocurrió un error al actualizar el rol.', 'danger')

    return render_template('seguridad/rol_form.html', form=form, rol=rol)