from functools import wraps
from flask import flash, redirect, url_for
from flask_login import current_user


def roles_required(*roles_permitidos):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('Debes iniciar sesión.', 'warning')
                return redirect(url_for('seguridad.login'))

            if not current_user.rol or current_user.rol.nombre not in roles_permitidos:
                flash('No tienes permiso para acceder a este módulo.', 'danger')

                rol = current_user.rol.nombre if current_user.rol else None
                if rol == 'VENTAS':
                    return redirect(url_for('pedidos.listado'))
                elif rol == 'PRODUCCION':
                    return redirect(url_for('ordenes.listado'))
                else:
                    return redirect(url_for('seguridad.login'))

            return f(*args, **kwargs)
        return decorated
    return decorator