from tienda import tienda_bp
from flask import render_template, request, redirect, url_for, flash, session, current_app
from models import db, PedidoOnline, DetallePedidoOnline
from sqlalchemy import text
import uuid
import datetime
from flask import session as flask_session
from models import db, PedidoOnline, DetallePedidoOnline, Cliente
from sqlalchemy import text
import uuid, datetime, json
from functools import wraps

import random
import datetime
from flask import current_app
from forms import ClienteLoginForm, Verificar2FAForm

def cliente_login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not flask_session.get('cliente_id'):
            flash('Por favor, inicia sesión para continuar con tu compra.', 'warning')
            return redirect(url_for('tienda.login'))
        return f(*args, **kwargs)
    return decorated

def generar_folio():
    return f'ONL-{uuid.uuid4().hex[:6].upper()}'

def _html_correo(titulo, nombre, cuerpo_html):

    anio = datetime.datetime.now().year

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{titulo}</title>
</head>
<body style="margin:0; padding:0; background-color:#f0f0f0; font-family:Arial, Helvetica, sans-serif;">

  <table width="100%" cellpadding="0" cellspacing="0" border="0"
         style="background-color:#f0f0f0; padding:40px 16px;">
    <tr>
      <td align="center">

        <table width="600" cellpadding="0" cellspacing="0" border="0"
               style="max-width:600px; width:100%; border-radius:16px; overflow:hidden;
                      box-shadow:0 6px 32px rgba(0,0,0,0.13);">

          <tr>
            <td align="center"
                style="background:linear-gradient(135deg, #b71c1c 0%, #e53935 60%, #ff7043 100%);
                       padding:36px 40px 28px 40px;">
              <h1 style="margin:0; color:#ffffff; font-size:26px; font-weight:800;
                         letter-spacing:2px; text-shadow:0 2px 8px rgba(0,0,0,0.18);">
                Pipzzas
              </h1>
              <p style="margin:8px 0 0; color:rgba(255,255,255,0.88); font-size:13px;
                        letter-spacing:0.5px; text-transform:uppercase;">
                {titulo}
              </p>
            </td>
          </tr>

          <tr>
            <td style="background:#ffffff; padding:36px 40px 28px 40px;">

              <p style="margin:0 0 20px; font-size:17px; color:#212121; font-weight:600;">
                Hola, {nombre}
              </p>

              {cuerpo_html}

            </td>
          </tr>

          <tr>
            <td style="background:#ffffff; padding:0 40px;">
              <div style="border-top:1px solid #eeeeee;"></div>
            </td>
          </tr>

          <tr>
            <td align="center"
                style="background:#fafafa; padding:20px 40px 28px 40px;
                       border-top:3px solid #e53935;">
              <p style="margin:0 0 6px; font-size:12px; color:#9e9e9e;">
                © {anio} <strong style="color:#e53935;">Pipzzas</strong> · Todos los derechos reservados.
              </p>
              <p style="margin:0; font-size:11px; color:#bdbdbd;">
                Si no solicitaste este correo, puedes ignorarlo con total seguridad.
              </p>
            </td>
          </tr>

        </table>

      </td>
    </tr>
  </table>

</body>
</html>"""


def _bloque_codigo(codigo):
    return f"""
    <table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:24px 0;">
      <tr>
        <td align="center">
          <table cellpadding="0" cellspacing="0" border="0">
            <tr>
              <td align="center"
                  style="background:#fff5f5; border:2px dashed #e53935;
                         border-radius:12px; padding:20px 48px;">
                <p style="margin:0 0 6px; font-size:12px; color:#9e9e9e;
                           text-transform:uppercase; letter-spacing:1px;">
                  Tu código de verificación
                </p>
                <span style="font-size:40px; font-weight:900; color:#b71c1c;
                             letter-spacing:10px; font-family:'Courier New', monospace;">
                  {codigo}
                </span>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>

    <table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:20px;">
      <tr>
        <td style="background:#fffde7; border-left:4px solid #f9a825;
                   border-radius:0 6px 6px 0; padding:12px 16px;">
          <p style="margin:0; font-size:13px; color:#6d5c00;">
            <strong>Este código expira en 5 minutos.</strong>
            No lo compartas con nadie.
          </p>
        </td>
      </tr>
    </table>
    """


@tienda_bp.route('/', methods=['GET', 'POST'])
@tienda_bp.route('/tienda')
def inicio():
    return render_template('tienda/inicio.html')


@tienda_bp.route('/tienda/menu')
def menu():
    q = request.args.get('q', '').strip()
    categoria = request.args.get('categoria', '').strip()

    sql = '''
        SELECT * 
        FROM vw_menu_online 
        WHERE visible_online = 1
          AND activo = 1
    '''
    params = {}

    if categoria:
        sql += ' AND categoria = :categoria'
        params['categoria'] = categoria

    if q:
        sql += ' AND (nombre LIKE :q OR descripcion LIKE :q)'
        params['q'] = f'%{q}%'

    sql += ' ORDER BY categoria, nombre'

    productos = db.session.execute(text(sql), params).mappings().all()

    categorias = db.session.execute(text('''
        SELECT DISTINCT categoria
        FROM menu_online
        WHERE activo = 1
          AND visible_online = 1
          AND categoria IS NOT NULL
        ORDER BY categoria
    ''')).scalars().all()

    return render_template(
        'tienda/menu.html',
        productos=productos,
        categorias=categorias,
        categoria_actual=categoria,
        q=q
    )


@tienda_bp.route('/tienda/carrito')
def carrito():
    return render_template('tienda/carrito.html')


@tienda_bp.route('/tienda/checkout')
@cliente_login_required
def checkout():
    return render_template('tienda/checkout.html')


@tienda_bp.route('/tienda/confirmar', methods=['POST'])
@cliente_login_required
def confirmar():
    cliente_nombre   = request.form.get('cliente_nombre', '').strip()
    cliente_telefono = request.form.get('cliente_telefono', '').strip()
    tipo_entrega     = request.form.get('tipo_entrega', 'DOMICILIO')
    direccion        = request.form.get('direccion_envio', '').strip()

    import json
    items_json = request.form.get('items', '[]')
    try:
        items = json.loads(items_json)
    except Exception:
        items = []

    if not cliente_nombre or not cliente_telefono or not items:
        flash('Por favor, completa todos los campos obligatorios antes de confirmar.', 'danger')
        return redirect(url_for('tienda.checkout'))

    if tipo_entrega == 'DOMICILIO' and not direccion:
        flash('Por favor, ingresa tu dirección de entrega para el envío a domicilio.', 'danger')
        return redirect(url_for('tienda.checkout'))

    try:
        subtotal = sum(float(i['precio']) * int(i['cantidad']) for i in items)
        iva      = round(subtotal * 0.16, 2)
        envio    = 50.0 if tipo_entrega == 'DOMICILIO' else 0.0
        total    = round(subtotal + iva + envio, 2)
        folio    = generar_folio()

        cliente_id = flask_session.get('cliente_id')

        pedido = PedidoOnline(
            folio=folio,
            cliente_nombre=cliente_nombre,
            cliente_telefono=cliente_telefono,
            direccion_envio=direccion if tipo_entrega == 'DOMICILIO' else 'Recoger en tienda',
            tipo_entrega=tipo_entrega,
            estatus='NUEVO',
            total=total,
            cliente_id=cliente_id
        )
        db.session.add(pedido)
        db.session.flush()

        for item in items:
            detalle = DetallePedidoOnline(
                id_pedido_online=pedido.id,
                id_item_menu=int(item['id']),
                cantidad=int(item['cantidad']),
                precio_unitario=float(item['precio'])
            )
            db.session.add(detalle)

        db.session.commit()

        tiempo_estimado = '30-45 minutos' if tipo_entrega == 'DOMICILIO' else '15-20 minutos'

        return render_template('tienda/confirmacion.html',
                               folio=folio,
                               total=total,
                               tipo_entrega=tipo_entrega,
                               tiempo_estimado=tiempo_estimado)

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error confirmar pedido online: {e}')
        flash('Ocurrió un error al procesar tu pedido. Por favor, inténtalo de nuevo.', 'danger')
        return redirect(url_for('tienda.checkout'))


@tienda_bp.route('/tienda/seguimiento')
@tienda_bp.route('/tienda/seguimiento/<string:folio>')
@cliente_login_required
def seguimiento(folio=None):
    cliente_id = flask_session.get('cliente_id')

    if not folio:
        pedido_activo = db.session.execute(
            text("SELECT folio FROM pedido_online WHERE cliente_id = :id AND estatus NOT IN ('ENTREGADO', 'CANCELADO') ORDER BY fecha_pedido DESC LIMIT 1"),
            {'id': cliente_id}
        ).scalar()

        if pedido_activo:
            return redirect(url_for('tienda.seguimiento', folio=pedido_activo))
        else:
            return render_template('tienda/seguimiento.html', pedido=None, detalles=[], sin_pedidos_activos=True)

    validacion = db.session.execute(
        text('SELECT folio FROM pedido_online WHERE folio = :folio AND cliente_id = :id'),
        {'folio': folio, 'id': cliente_id}
    ).scalar()

    pedido = None
    detalles = []

    if validacion:
        pedido = db.session.execute(
            text('SELECT * FROM vw_pedidos_online WHERE folio = :folio'),
            {'folio': folio}
        ).mappings().first()

        if pedido:
            detalles = db.session.execute(
                text('SELECT * FROM vw_detalle_pedido_online WHERE id_pedido_online = :id'),
                {'id': pedido['id']}
            ).mappings().all()
    else:
        return render_template('tienda/seguimiento.html', pedido=None, detalles=[], sin_pedidos_activos=True)

    return render_template('tienda/seguimiento.html', pedido=pedido, detalles=detalles, folio=folio)


@tienda_bp.route('/tienda/registro', methods=['GET', 'POST'])
def registro():
    if flask_session.get('cliente_id'):
        return redirect(url_for('tienda.perfil'))

    if request.method == 'POST':
        nombre   = request.form.get('nombre', '').strip()
        email    = request.form.get('email', '').strip().lower()
        telefono = request.form.get('telefono', '').strip()
        password = request.form.get('password', '')
        confirm  = request.form.get('confirm_password', '')

        if not nombre or not email or not telefono or not password:
            flash('Todos los campos son obligatorios para registrarte.', 'danger')
            return render_template('tienda/registro.html')

        if password != confirm:
            flash('Las contraseñas no coinciden. Por favor, verifica.', 'danger')
            return render_template('tienda/registro.html')

        if len(password) < 6:
            flash('La contraseña debe tener al menos 6 caracteres para mayor seguridad.', 'danger')
            return render_template('tienda/registro.html')

        existente = Cliente.query.filter_by(correo=email).first()
        if existente:
            if existente.tiene_cuenta:
                flash('Ya existe una cuenta con este correo electrónico. Por favor, inicia sesión.', 'danger')
            else:
                existente.set_password(password)
                existente.telefono = telefono

                codigo = str(random.randint(100000, 999999))
                existente.codigo_2fa = codigo
                existente.expiracion_2fa = datetime.datetime.now() + datetime.timedelta(minutes=5)
                existente.intentos_2fa = 0
                db.session.commit()

                try:
                    current_app.email_sender.send(
                        subject="Verifica tu cuenta en Pipzzas",
                        receivers=[existente.correo],
                        html=_html_correo(
                            titulo="Activación de cuenta",
                            nombre=existente.nombre,
                            cuerpo_html=f"""
                            <p style="margin:0 0 16px; font-size:15px; color:#555555; line-height:1.7;">
                                Tu cuenta en <strong>Pipzzas</strong> ha sido activada exitosamente.<br>
                                Usa el siguiente código para completar tu acceso:
                            </p>
                            {_bloque_codigo(codigo)}
                            """
                        )
                    )
                except Exception as e:
                    current_app.logger.error(f'Error enviando email 2FA en activación: {e}')
                    flash('Cuenta activada, pero hubo un error enviando el código. Por favor, inicia sesión.', 'warning')
                    return redirect(url_for('tienda.login'))

                flask_session['temp_cliente_id'] = existente.id
                flash(f'¡Cuenta activada! Hemos enviado un código a tu correo.', 'success')
                return redirect(url_for('tienda.verificar_2fa'))

            return render_template('tienda/registro.html')

        try:
            cliente = Cliente(
                nombre=nombre,
                correo=email,
                telefono=telefono,
                activo=True
            )
            cliente.set_password(password)
            db.session.add(cliente)
            db.session.flush()

            codigo = str(random.randint(100000, 999999))
            cliente.codigo_2fa = codigo
            cliente.expiracion_2fa = datetime.datetime.now() + datetime.timedelta(minutes=5)
            cliente.intentos_2fa = 0
            db.session.commit()

            try:
                current_app.email_sender.send(
                    subject="Bienvenido a Pipzzas - Código de Verificación",
                    receivers=[cliente.correo],
                    html=_html_correo(
                        titulo="¡Bienvenido a la familia!",
                        nombre=cliente.nombre,
                        cuerpo_html=f"""
                        <p style="margin:0 0 16px; font-size:15px; color:#555555; line-height:1.7;">
                            Gracias por unirte a <strong>Pipzzas</strong>.<br>
                            Para completar tu registro, ingresa el siguiente código de verificación:
                        </p>
                        {_bloque_codigo(codigo)}
                        <p style="margin:0; font-size:13px; color:#9e9e9e; line-height:1.6;">
                            Una vez verificado, podrás ordenar tus pizzas favoritas en minutos.
                        </p>
                        """
                    )
                )
            except Exception as e:
                current_app.logger.error(f'Error enviando email 2FA en registro nuevo: {e}')
                flash('Cuenta creada, pero hubo un error enviando el código. Por favor, inicia sesión.', 'warning')
                return redirect(url_for('tienda.login'))

            flask_session['temp_cliente_id'] = cliente.id
            flash(f'¡Cuenta creada exitosamente! Hemos enviado un código a tu correo.', 'success')
            return redirect(url_for('tienda.verificar_2fa'))

        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error registro cliente: {e}')
            flash('Ocurrió un error al crear tu cuenta. Por favor, inténtalo de nuevo.', 'danger')

    return render_template('tienda/registro.html')


@tienda_bp.route('/tienda/login', methods=['GET', 'POST'])
def login():
    if flask_session.get('cliente_id'):
        return redirect(url_for('tienda.perfil'))

    form = ClienteLoginForm()

    if form.validate_on_submit():
        email = form.correo.data.strip().lower()
        password = form.password.data

        cliente = Cliente.query.filter_by(correo=email, activo=True).first()

        if not cliente or not cliente.tiene_cuenta or not cliente.check_password(password):
            flash('Correo electrónico o contraseña incorrectos. Por favor, verifica tus datos.', 'danger')
            return render_template('tienda/login.html', form=form)

        if cliente.bloqueado_hasta and cliente.bloqueado_hasta > datetime.datetime.now():
            restante = int((cliente.bloqueado_hasta - datetime.datetime.now()).total_seconds() / 60)
            flash(f'Cuenta bloqueada temporalmente por seguridad. Intenta en {restante} minutos.', 'danger')
            return render_template('tienda/login.html', form=form)

        codigo = str(random.randint(100000, 999999))
        cliente.codigo_2fa = codigo
        cliente.expiracion_2fa = datetime.datetime.now() + datetime.timedelta(minutes=5)
        cliente.intentos_2fa = 0
        db.session.commit()

        try:
            current_app.email_sender.send(
                subject="Tu código de acceso a Pipzzas",
                receivers=[cliente.correo],
                html=_html_correo(
                    titulo="Código de acceso",
                    nombre=cliente.nombre,
                    cuerpo_html=f"""
                    <p style="margin:0 0 16px; font-size:15px; color:#555555; line-height:1.7;">
                        Recibimos una solicitud para iniciar sesión en tu cuenta.<br>
                        Usa el siguiente código para continuar:
                    </p>
                    {_bloque_codigo(codigo)}
                    <table width="100%" cellpadding="0" cellspacing="0" border="0">
                      <tr>
                        <td style="background:#fce4ec; border-left:4px solid #e53935;
                                   border-radius:0 6px 6px 0; padding:12px 16px;">
                          <p style="margin:0; font-size:13px; color:#b71c1c;">
                            <strong>¿No fuiste tú?</strong> Ignora este correo.
                            Tu cuenta permanece segura.
                          </p>
                        </td>
                      </tr>
                    </table>
                    """
                )
            )
        except Exception as e:
            current_app.logger.error(f'Error enviando email 2FA: {e}')
            flash('Ocurrió un error al enviar el correo de verificación. Por favor, intenta de nuevo.', 'danger')
            return render_template('tienda/login.html', form=form)

        flask_session['temp_cliente_id'] = cliente.id
        return redirect(url_for('tienda.verificar_2fa'))

    return render_template('tienda/login.html', form=form)

@tienda_bp.route('/tienda/verificar-2fa', methods=['GET', 'POST'])
def verificar_2fa():
    cliente_id = flask_session.get('temp_cliente_id')
    if not cliente_id:
        return redirect(url_for('tienda.login'))

    cliente = db.session.get(Cliente, cliente_id)

    if cliente.bloqueado_hasta and cliente.bloqueado_hasta > datetime.datetime.now():
        flask_session.pop('temp_cliente_id', None)
        flash('Tu cuenta ha sido bloqueada por demasiados intentos fallidos.', 'danger')
        return redirect(url_for('tienda.login'))

    form = Verificar2FAForm()

    if form.validate_on_submit():
        codigo_ingresado = form.codigo.data.strip()

        if datetime.datetime.now() > cliente.expiracion_2fa:
            flash('El código ha expirado. Por favor, inicia sesión nuevamente para recibir otro.', 'warning')
            flask_session.pop('temp_cliente_id', None)
            return redirect(url_for('tienda.login'))

        if codigo_ingresado != cliente.codigo_2fa:
            cliente.intentos_2fa += 1

            if cliente.intentos_2fa >= 3:
                cliente.bloqueado_hasta = datetime.datetime.now() + datetime.timedelta(minutes=15)
                cliente.codigo_2fa = None
                db.session.commit()
                flask_session.pop('temp_cliente_id', None)
                flash('Has superado el límite de intentos. Tu cuenta ha sido bloqueada por 15 minutos por seguridad.', 'danger')
                return redirect(url_for('tienda.login'))

            db.session.commit()
            flash(f'Código incorrecto. Te quedan {3 - cliente.intentos_2fa} intento(s).', 'danger')
            return render_template('tienda/verificar_2fa.html', form=form, correo=cliente.correo)

        cliente.codigo_2fa = None
        cliente.expiracion_2fa = None
        cliente.intentos_2fa = 0
        db.session.commit()

        flask_session.pop('temp_cliente_id', None)
        flask_session['cliente_id'] = cliente.id
        flask_session['cliente_nombre'] = cliente.nombre

        flash(f'¡Autenticación exitosa! Bienvenido, {cliente.nombre}.', 'success')
        return redirect(url_for('tienda.menu'))

    return render_template('tienda/verificar_2fa.html', form=form, correo=cliente.correo)


@tienda_bp.route('/tienda/logout')
def logout_cliente():
    flask_session.pop('cliente_id', None)
    flask_session.pop('cliente_nombre', None)
    flash('Has cerrado sesión correctamente. ¡Hasta pronto!', 'info')
    return redirect(url_for('tienda.inicio'))


@tienda_bp.route('/tienda/perfil', methods=['GET', 'POST'])
@cliente_login_required
def perfil():
    cliente = db.session.get(Cliente, flask_session['cliente_id'])
    if not cliente:
        flask_session.clear()
        return redirect(url_for('tienda.login'))

    if request.method == 'POST':
        accion = request.form.get('accion')

        if accion == 'editar_perfil':
            nombre    = request.form.get('nombre', '').strip()
            telefono  = request.form.get('telefono', '').strip()
            direccion = request.form.get('direccion', '').strip()

            if nombre:
                cliente.nombre    = nombre
                cliente.telefono  = telefono
                cliente.direccion_predeterminada = direccion or None
                db.session.commit()
                flask_session['cliente_nombre'] = nombre
                flash('Tu perfil ha sido actualizado correctamente.', 'success')

        elif accion == 'cambiar_password':
            actual   = request.form.get('password_actual', '')
            nueva    = request.form.get('password_nueva', '')
            confirma = request.form.get('password_confirma', '')

            if not cliente.check_password(actual):
                flash('La contraseña actual que ingresaste es incorrecta.', 'danger')
            elif nueva != confirma:
                flash('Las contraseñas nuevas no coinciden entre sí.', 'danger')
            elif len(nueva) < 6:
                flash('La nueva contraseña debe tener al menos 6 caracteres.', 'danger')
            else:
                cliente.set_password(nueva)
                db.session.commit()
                flash('Tu contraseña ha sido actualizada correctamente.', 'success')

        return redirect(url_for('tienda.perfil'))

    pedidos = db.session.execute(
        text('''
            SELECT po.folio, po.estatus, po.total, po.fecha_pedido, po.tipo_entrega
            FROM pedido_online po
            WHERE po.cliente_id = :id
            ORDER BY po.fecha_pedido DESC
            LIMIT 10
        '''),
        {'id': cliente.id}
    ).mappings().all()

    return render_template('tienda/perfil.html', cliente=cliente, pedidos=pedidos)


@tienda_bp.route('/tienda/mis-pedidos')
@cliente_login_required
def mis_pedidos():
    cliente_id = flask_session.get('cliente_id')
    
    pedidos = db.session.execute(
        text('''
            SELECT po.folio, po.estatus, po.total, po.fecha_pedido, po.tipo_entrega
            FROM pedido_online po
            WHERE po.cliente_id = :id AND po.estatus IN ('ENTREGADO', 'CANCELADO')
            ORDER BY po.fecha_pedido DESC
        '''),
        {'id': cliente_id}
    ).mappings().all()

    return render_template('tienda/mis_pedidos.html', pedidos=pedidos)


@tienda_bp.route('/tienda/contacto')
def contacto():
    return render_template('tienda/contacto.html')