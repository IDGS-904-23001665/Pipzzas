from entregas import entregas_bp
from decorators import roles_required
from flask import render_template, request, redirect, url_for, flash, current_app
from flask_login import login_required, current_user
from forms import AsignarRepartidorForm
from models import db
from sqlalchemy import text
import datetime


def registrar_bitacora(accion, detalle, severidad='INFO'):
    try:
        current_app.mongo.bitacora.insert_one({
            'accion': accion,
            'descripcion': detalle,
            'modulo': 'ENTREGAS',
            'severidad': severidad,
            'usuario': current_user.nombre_usuario if current_user.is_authenticated else 'SISTEMA',
            'fecha_hora': datetime.datetime.utcnow(),
            'metadata': {'ip': request.remote_addr}
        })
    except Exception as e:
        current_app.logger.error(f'Error bitacora: {e}')


@entregas_bp.route('/gestion-entregas')
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def panel():
    entregas = db.session.execute(
        text('SELECT * FROM vw_entregas_activas ORDER BY fecha_pedido ASC')
    ).mappings().all()

    repartidores = db.session.execute(
        text('SELECT * FROM vw_repartidores_disponibles')
    ).mappings().all()

    form = AsignarRepartidorForm()

    form.id_repartidor.choices = [
        (0, "Selecciona un repartidor...")
    ] + [
        (r.id_repartidor, f"{r.nombre} ({r.vehiculo})")
        for r in repartidores
    ]

    form.id_repartidor.data = 0

    return render_template(
        'entregas/panel.html',
        entregas=entregas,
        repartidores=repartidores,
        form=form
    )


@entregas_bp.route('/gestion-entregas/asignar/<int:id_pedido>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def asignar(id_pedido):

    entregas = db.session.execute(
        text('SELECT * FROM vw_entregas_activas ORDER BY fecha_pedido ASC')
    ).mappings().all()

    repartidores = db.session.execute(
        text('SELECT * FROM vw_repartidores_disponibles')
    ).mappings().all()

    form = AsignarRepartidorForm()

    form.id_repartidor.choices = [
        (0, "Selecciona un repartidor...")
    ] + [
        (r.id_repartidor, f"{r.nombre} ({r.vehiculo})")
        for r in repartidores
    ]

    if not form.validate_on_submit() or form.id_repartidor.data == 0:
        return render_template(
            'entregas/panel.html',
            entregas=entregas,
            repartidores=repartidores,
            form=form,
            abrir_modal=True,
            pedido_id=id_pedido
        )

    id_repartidor = form.id_repartidor.data

    try:
        db.session.execute(
            text('CALL sp_asignar_repartidor(:p, :r, :u)'),
            {'p': id_pedido, 'r': id_repartidor, 'u': current_user.id}
        )
        db.session.commit()

        registrar_bitacora(
            'ENTREGA_ASIGNADA',
            f'Pedido #{id_pedido} → repartidor #{id_repartidor}'
        )

        flash(f'Repartidor asignado al pedido #{id_pedido}.', 'success')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error asignar repartidor: {e}')
        flash('Error al asignar el repartidor.', 'danger')

    return redirect(url_for('entregas.panel'))


@entregas_bp.route('/gestion-entregas/completar/<int:id_pedido>', methods=['POST'])
@login_required
@roles_required('ADMINISTRADOR', 'VENTAS')
def completar(id_pedido):
    try:
        db.session.execute(
            text('CALL sp_completar_entrega(:p, :u)'),
            {'p': id_pedido, 'u': current_user.id}
        )
        db.session.commit()

        registrar_bitacora(
            'ENTREGA_COMPLETADA',
            f'Pedido #{id_pedido} entregado'
        )

        flash(f'Entrega #{id_pedido} completada.', 'success')

    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f'Error completar entrega: {e}')
        flash('Error al completar la entrega.', 'danger')

    return redirect(url_for('entregas.panel'))