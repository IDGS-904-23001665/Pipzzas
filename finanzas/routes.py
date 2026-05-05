from finanzas import finanzas_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from models import db, SalidaEfectivo, Proveedor
from forms import SalidaEfectivoForm
from sqlalchemy import text
import datetime


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'FINANZAS',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@finanzas_bp.route('/finanzas/corte-caja')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def corte_caja():
    resumen_hoy = db.session.execute(
        text('SELECT * FROM vw_resumen_corte_hoy')
    ).mappings().first()

    corte_hoy = db.session.execute(
        text('SELECT id_corte FROM corte_caja WHERE fecha = CURDATE()')
    ).mappings().first()

    historial = db.session.execute(
        text('CALL sp_corte_caja_listar(:limite)'),
        {'limite': 30}
    ).mappings().all()

    return render_template(
        'finanzas/corte_caja.html',
        resumen_hoy=resumen_hoy,
        corte_hoy=corte_hoy,
        historial=historial,
    )


@finanzas_bp.route('/finanzas/corte-caja/realizar', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def realizar_corte():
    try:
        db.session.execute(
            text('CALL sp_corte_caja_generar(:fecha, :id_usuario)'),
            {'fecha': datetime.date.today(), 'id_usuario': current_user.id}
        )
        db.session.commit()
        registrar_bitacora('CORTE_CAJA_REALIZADO', f'Corte del {datetime.date.today()} realizado')
        flash('Corte de caja realizado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        msg = str(e)
        if 'Ya existe' in msg:
            flash('Ya existe un corte de caja para hoy.', 'warning')
        else:
            current_app.logger.error(f'Error realizando corte: {e}')
            flash('Error al realizar el corte de caja.', 'danger')

    return redirect(url_for('finanzas.corte_caja'))


@finanzas_bp.route('/finanzas/salidas')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def salidas():
    form = SalidaEfectivoForm()

    proveedores = Proveedor.query.filter_by(activo=True).order_by(Proveedor.nombre).all()
    form.proveedor_id.choices = [(0, 'Sin proveedor')] + [(p.id, p.nombre) for p in proveedores]

    registros = db.session.execute(
        text('SELECT * FROM vw_finanzas_salidas_hoy')
    ).mappings().all()

    total_hoy = sum(float(r['monto']) for r in registros)

    return render_template(
        'finanzas/salidas.html',
        form=form,
        registros=registros,
        total_hoy=total_hoy,
        proveedores=proveedores,
    )


@finanzas_bp.route('/finanzas/salidas/nueva', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def nueva_salida():
    form = SalidaEfectivoForm()
    
    proveedores = Proveedor.query.filter_by(activo=True).order_by(Proveedor.nombre).all()
    form.proveedor_id.choices = [(0, 'Sin proveedor')] + [(p.id, p.nombre) for p in proveedores]
    
    if form.validate_on_submit():
        try:
            proveedor_id = form.proveedor_id.data if form.proveedor_id.data != 0 else None
            db.session.execute(
                text('CALL sp_salida_efectivo_insertar(:concepto, :monto, :proveedor_id, :usuario_id)'),
                {
                    'concepto': form.concepto.data,
                    'monto': float(form.monto.data),
                    'proveedor_id': proveedor_id,
                    'usuario_id': current_user.id
                }
            )
            db.session.commit()
            registrar_bitacora('SALIDA_EFECTIVO', 
                             f'Salida: {form.concepto.data} — ${form.monto.data:.2f}')
            flash('Salida de efectivo registrada correctamente.', 'success')
            return redirect(url_for('finanzas.salidas'))
            
        except Exception as e:
            db.session.rollback()
            current_app.logger.error(f'Error registrando salida: {e}')
            flash('Error al registrar la salida.', 'danger')
            return redirect(url_for('finanzas.salidas'))

    registros = db.session.execute(
        text('SELECT * FROM vw_finanzas_salidas_hoy')
    ).mappings().all()
    total_hoy = sum(float(r['monto']) for r in registros)

    return render_template(
        'finanzas/salidas.html',
        form=form,
        registros=registros,
        total_hoy=total_hoy,
        proveedores=proveedores,
        open_modal=True
    )


@finanzas_bp.route('/finanzas/utilidad')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def utilidad_diaria():
    try:
        with db.engine.connect() as conn:
            raw = conn.connection.cursor()
            raw.execute("CALL sp_utilidad_diaria(%s)", (datetime.date.today(),))

            resumen = {}
            while True:
                if raw.description:
                    row = raw.fetchone()
                    if row and len(row) == 3:
                        cols = [d[0] for d in raw.description]
                        resumen = dict(zip(cols, row))
                        break
                if not raw.nextset():
                    break

            utilidad_productos = []
            while True:
                if raw.description:
                    desc = [d[0] for d in raw.description]
                    rows = raw.fetchall()
                    if rows and len(desc) > 3:
                        utilidad_productos = [dict(zip(desc, r)) for r in rows]
                        break
                if not raw.nextset():
                    break

    except Exception as e:
        current_app.logger.error(f'Error utilidad_diaria: {e}')
        resumen = {}
        utilidad_productos = []

    ingresos      = float(resumen.get('total_ventas', 0) or 0)
    salidas       = float(resumen.get('total_salidas', 0) or 0)
    costos        = float(resumen.get('costos_produccion', 0) or 0)
    utilidad_neta = ingresos - salidas - costos

    return render_template(
        'finanzas/utilidad.html',
        ingresos=ingresos,
        salidas=salidas,
        costos_produccion=costos,
        utilidad_neta=utilidad_neta,
        utilidad_productos=utilidad_productos,
    )