"""Modulo 1 y 2 Terminados

Revision ID: 0ad8007b5019
Revises: 
Create Date: 2026-03-29 18:59:30.195779

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = '0ad8007b5019'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # ### commands adjusted manually ###

    with op.batch_alter_table('cliente', schema=None) as batch_op:
        batch_op.alter_column(
            'email',
            existing_type=mysql.VARCHAR(length=100),
            nullable=False
        )
        batch_op.create_unique_constraint('uq_cliente_email', ['email'])

    with op.batch_alter_table('compra', schema=None) as batch_op:
        batch_op.alter_column(
            'folio',
            existing_type=mysql.VARCHAR(length=20),
            nullable=False
        )

    with op.batch_alter_table('corte_caja', schema=None) as batch_op:
        batch_op.alter_column(
            'id_usuario',
            existing_type=mysql.INTEGER(),
            nullable=True
        )
        batch_op.create_unique_constraint('uq_corte_caja_fecha', ['fecha'])

    with op.batch_alter_table('detalle_compra', schema=None) as batch_op:
        batch_op.alter_column(
            'cantidad',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            type_=sa.Float(),
            existing_nullable=False
        )
        batch_op.alter_column(
            'equivalencia_unidad_base',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            type_=sa.Float(),
            existing_nullable=False,
            existing_server_default=sa.text("'1.00'")
        )

    with op.batch_alter_table('detalle_receta', schema=None) as batch_op:
        batch_op.alter_column(
            'cantidad',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            type_=sa.Float(),
            existing_nullable=False
        )

    with op.batch_alter_table('materia_prima', schema=None) as batch_op:
        batch_op.alter_column(
            'stock_actual',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            type_=sa.Float(),
            existing_nullable=True,
            existing_server_default=sa.text("'0.00'")
        )
        batch_op.alter_column(
            'stock_minimo',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            type_=sa.Float(),
            nullable=False,
            existing_server_default=sa.text("'0.00'")
        )
        batch_op.alter_column(
            'porcentaje_merma',
            existing_type=mysql.DECIMAL(precision=5, scale=2),
            type_=sa.Float(),
            existing_nullable=True,
            existing_server_default=sa.text("'0.00'")
        )
        batch_op.alter_column(
            'costo_unitario',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            nullable=True
        )

    with op.batch_alter_table('orden_produccion', schema=None) as batch_op:
        batch_op.alter_column(
            'folio',
            existing_type=mysql.VARCHAR(length=20),
            nullable=False
        )
        batch_op.alter_column(
            'id_receta',
            existing_type=mysql.INTEGER(),
            nullable=False
        )

    with op.batch_alter_table('pedido', schema=None) as batch_op:
        batch_op.alter_column(
            'folio',
            existing_type=mysql.VARCHAR(length=20),
            nullable=False
        )
        batch_op.alter_column(
            'canal',
            existing_type=mysql.VARCHAR(length=10),
            nullable=False,
            existing_server_default=sa.text("'sucursal'")
        )

    with op.batch_alter_table('proveedor', schema=None) as batch_op:
        batch_op.alter_column(
            'email',
            existing_type=mysql.VARCHAR(length=100),
            nullable=False
        )
        batch_op.create_unique_constraint('uq_proveedor_email', ['email'])

    with op.batch_alter_table('receta', schema=None) as batch_op:
        batch_op.create_unique_constraint('uq_receta_id_producto', ['id_producto'])

    with op.batch_alter_table('salida_efectivo', schema=None) as batch_op:
        batch_op.add_column(sa.Column('id_proveedor', sa.Integer(), nullable=True))
        batch_op.alter_column(
            'id_usuario',
            existing_type=mysql.INTEGER(),
            nullable=True
        )
        batch_op.create_foreign_key(
            'fk_salida_efectivo_proveedor',
            'proveedor',
            ['id_proveedor'],
            ['id_proveedor']
        )

    # ### end adjusted commands ###


def downgrade():
    # ### downgrade adjusted manually ###

    with op.batch_alter_table('salida_efectivo', schema=None) as batch_op:
        batch_op.drop_constraint('fk_salida_efectivo_proveedor', type_='foreignkey')
        batch_op.alter_column(
            'id_usuario',
            existing_type=mysql.INTEGER(),
            nullable=False
        )
        batch_op.drop_column('id_proveedor')

    with op.batch_alter_table('receta', schema=None) as batch_op:
        batch_op.drop_constraint('uq_receta_id_producto', type_='unique')

    with op.batch_alter_table('proveedor', schema=None) as batch_op:
        batch_op.drop_constraint('uq_proveedor_email', type_='unique')
        batch_op.alter_column(
            'email',
            existing_type=mysql.VARCHAR(length=100),
            nullable=True
        )

    with op.batch_alter_table('pedido', schema=None) as batch_op:
        batch_op.alter_column(
            'canal',
            existing_type=mysql.VARCHAR(length=10),
            nullable=True,
            existing_server_default=sa.text("'sucursal'")
        )
        batch_op.alter_column(
            'folio',
            existing_type=mysql.VARCHAR(length=20),
            nullable=True
        )

    with op.batch_alter_table('orden_produccion', schema=None) as batch_op:
        batch_op.alter_column(
            'id_receta',
            existing_type=mysql.INTEGER(),
            nullable=True
        )
        batch_op.alter_column(
            'folio',
            existing_type=mysql.VARCHAR(length=20),
            nullable=True
        )

    with op.batch_alter_table('materia_prima', schema=None) as batch_op:
        batch_op.alter_column(
            'costo_unitario',
            existing_type=mysql.DECIMAL(precision=10, scale=2),
            nullable=False
        )
        batch_op.alter_column(
            'porcentaje_merma',
            existing_type=sa.Float(),
            type_=mysql.DECIMAL(precision=5, scale=2),
            existing_nullable=True,
            existing_server_default=sa.text("'0.00'")
        )
        batch_op.alter_column(
            'stock_minimo',
            existing_type=sa.Float(),
            type_=mysql.DECIMAL(precision=10, scale=2),
            nullable=True,
            existing_server_default=sa.text("'0.00'")
        )
        batch_op.alter_column(
            'stock_actual',
            existing_type=sa.Float(),
            type_=mysql.DECIMAL(precision=10, scale=2),
            existing_nullable=True,
            existing_server_default=sa.text("'0.00'")
        )

    with op.batch_alter_table('detalle_receta', schema=None) as batch_op:
        batch_op.alter_column(
            'cantidad',
            existing_type=sa.Float(),
            type_=mysql.DECIMAL(precision=10, scale=2),
            existing_nullable=False
        )

    with op.batch_alter_table('detalle_compra', schema=None) as batch_op:
        batch_op.alter_column(
            'equivalencia_unidad_base',
            existing_type=sa.Float(),
            type_=mysql.DECIMAL(precision=10, scale=2),
            existing_nullable=False,
            existing_server_default=sa.text("'1.00'")
        )
        batch_op.alter_column(
            'cantidad',
            existing_type=sa.Float(),
            type_=mysql.DECIMAL(precision=10, scale=2),
            existing_nullable=False
        )

    with op.batch_alter_table('corte_caja', schema=None) as batch_op:
        batch_op.drop_constraint('uq_corte_caja_fecha', type_='unique')
        batch_op.alter_column(
            'id_usuario',
            existing_type=mysql.INTEGER(),
            nullable=False
        )

    with op.batch_alter_table('compra', schema=None) as batch_op:
        batch_op.alter_column(
            'folio',
            existing_type=mysql.VARCHAR(length=20),
            nullable=True
        )

    with op.batch_alter_table('cliente', schema=None) as batch_op:
        batch_op.drop_constraint('uq_cliente_email', type_='unique')
        batch_op.alter_column(
            'email',
            existing_type=mysql.VARCHAR(length=100),
            nullable=True
        )

    # ### end adjusted commands ###