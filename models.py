from decimal import Decimal

from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import datetime

db = SQLAlchemy()

class Rol(db.Model):
    __tablename__ = 'rol'

    id = db.Column('id_rol', db.Integer, primary_key=True)
    nombre = db.Column(db.String(50), nullable=False, unique=True)
    descripcion = db.Column(db.String(255))
    activo = db.Column(db.Boolean, default=True)

    usuarios = db.relationship('Usuario', back_populates='rol')

    def __repr__(self):
        return f'<Rol {self.nombre}>'


class Usuario(UserMixin, db.Model):
    __tablename__ = 'usuario'

    id = db.Column('id_usuario', db.Integer, primary_key=True)
    nombre_completo = db.Column('nombre', db.String(100), nullable=False)
    nombre_usuario = db.Column('username', db.String(50), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    rol_id = db.Column('id_rol', db.Integer, db.ForeignKey('rol.id_rol'), nullable=False)
    activo = db.Column(db.Boolean, default=True)
    intentos_fallidos = db.Column(db.Integer, default=0)
    bloqueado = db.Column(db.Boolean, default=False)
    ultimo_acceso = db.Column(db.DateTime, nullable=True)
    fecha_creacion = db.Column(db.DateTime, default=datetime.datetime.now)
    session_token = db.Column(db.String(64), nullable=True, default=None)

    rol = db.relationship('Rol', back_populates='usuarios')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<Usuario {self.nombre_usuario}>'
    

class Cliente(db.Model):
    __tablename__ = 'cliente'

    id = db.Column('id_cliente', db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    telefono = db.Column(db.String(20))
    correo = db.Column('email', db.String(100), unique=True, nullable=False)
    activo = db.Column(db.Boolean, default=True)
    fecha_registro = db.Column(db.DateTime, default=datetime.datetime.now)
    password_hash = db.Column(db.String(255), nullable=True, default=None)
    direccion_predeterminada = db.Column(db.Text, nullable=True)
    
    #2FA
    codigo_2fa = db.Column(db.String(6), nullable=True)
    expiracion_2fa = db.Column(db.DateTime, nullable=True)
    intentos_2fa = db.Column(db.Integer, default=0)
    bloqueado_hasta = db.Column(db.DateTime, nullable=True)

    pedidos = db.relationship('Pedido', back_populates='cliente', lazy=True)

    def set_password(self, password):
        from werkzeug.security import generate_password_hash
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        from werkzeug.security import check_password_hash
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    @property
    def tiene_cuenta(self):
        return self.password_hash is not None

    def _repr_(self):
        return f'<Cliente {self.nombre}>'


class Proveedor(db.Model):
    __tablename__ = 'proveedor'

    id = db.Column('id_proveedor', db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    telefono = db.Column(db.String(20))
    correo = db.Column('email', db.String(100), unique=True, nullable=False)
    insumos_suministra = db.Column(db.Text)
    activo = db.Column(db.Boolean, default=True)
    fecha_registro = db.Column(db.DateTime, default=datetime.datetime.now)

    compras = db.relationship('Compra', back_populates='proveedor', lazy=True)

    def __repr__(self):
        return f'<Proveedor {self.nombre}>'


class MateriaPrima(db.Model):
    __tablename__ = 'materia_prima'

    id = db.Column('id_materia', db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False, unique=True)
    unidad_base = db.Column(db.String(20), nullable=False)
    stock_actual = db.Column(db.Float, default=0)
    stock_minimo = db.Column(db.Float, nullable=False)
    porcentaje_merma = db.Column(db.Numeric(5, 2), default=0)
    costo_unitario = db.Column(db.Numeric(10, 2), default=0)
    activo = db.Column(db.Boolean, default=True)

    @property
    def en_minimo(self):
        return self.stock_actual <= self.stock_minimo

    def __repr__(self):
        return f'<MateriaPrima {self.nombre}>'


class Compra(db.Model):
    __tablename__ = 'compra'

    id = db.Column('id_compra', db.Integer, primary_key=True)
    folio = db.Column(db.String(20), unique=True, nullable=False)
    proveedor_id = db.Column('id_proveedor', db.Integer, db.ForeignKey('proveedor.id_proveedor'), nullable=False)
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)
    estado = db.Column(
        db.Enum('PENDIENTE', 'CONFIRMADA', 'CANCELADA'),
        default='PENDIENTE'
    )
    activo = db.Column(db.Boolean, default=True)
    costo_total = db.Column(db.Numeric(10, 2), default=0)

    proveedor = db.relationship('Proveedor', back_populates='compras')
    detalles = db.relationship('DetalleCompra', back_populates='compra', lazy=True)

    def __repr__(self):
        return f'<Compra {self.folio}>'


class DetalleCompra(db.Model):
    __tablename__ = 'detalle_compra'

    id = db.Column('id_detalle_compra', db.Integer, primary_key=True)
    compra_id = db.Column('id_compra', db.Integer, db.ForeignKey('compra.id_compra'), nullable=False)
    materia_prima_id = db.Column('id_materia', db.Integer, db.ForeignKey('materia_prima.id_materia'), nullable=False)
    cantidad_comprada = db.Column('cantidad', db.Float, nullable=False)
    unidad_compra = db.Column(db.String(20), nullable=False)
    equivalencia_unidad_base = db.Column(db.Float, nullable=False, default=1)
    costo_unitario = db.Column(db.Numeric(10, 2), nullable=False)

    compra = db.relationship('Compra', back_populates='detalles')
    materia_prima = db.relationship('MateriaPrima')

    @property
    def subtotal(self):
        return Decimal(self.cantidad) * self.precio_unitario

    @property
    def cantidad_en_unidad_base(self):
        return self.cantidad_comprada * self.equivalencia_unidad_base

    def __repr__(self):
        return f'<DetalleCompra compra={self.compra_id}>'


class ProductoTerminado(db.Model):
    __tablename__ = 'producto'

    id = db.Column('id_producto', db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    descripcion = db.Column(db.String(255))
    precio_venta = db.Column('precio', db.Numeric(10, 2), nullable=False)
    stock_actual = db.Column(db.Integer, default=0)
    imagen_url = db.Column(db.String(255))
    activo = db.Column(db.Boolean, default=True)
    visible_online = db.Column(db.Boolean, default=True)

    receta = db.relationship('Receta', back_populates='producto', uselist=False)
    movimientos = db.relationship('MovimientoInventario', back_populates='producto', lazy=True)

    def __repr__(self):
        return f'<Producto {self.nombre}>'


class MovimientoInventario(db.Model):
    __tablename__ = 'movimiento_inventario'

    id = db.Column(db.Integer, primary_key=True)
    producto_id = db.Column('id_producto', db.Integer, db.ForeignKey('producto.id_producto'), nullable=False)
    tipo = db.Column(db.String(10), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False)
    motivo = db.Column(db.String(200))
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'))

    producto = db.relationship('ProductoTerminado', back_populates='movimientos')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<Movimiento {self.tipo} prod={self.producto_id}>'


class Receta(db.Model):
    __tablename__ = 'receta'

    id = db.Column('id_receta', db.Integer, primary_key=True)
    producto_id = db.Column('id_producto', db.Integer, db.ForeignKey('producto.id_producto'), nullable=False, unique=True)
    cantidad_produce = db.Column('rendimiento', db.Integer, nullable=False, default=1)
    activo = db.Column(db.Boolean, default=True)

    producto = db.relationship('ProductoTerminado', back_populates='receta')
    ingredientes = db.relationship('IngredienteReceta', back_populates='receta', lazy=True)
    ordenes = db.relationship('OrdenProduccion', back_populates='receta', lazy=True)
    historial = db.relationship('RecetaHistorial', back_populates='receta', cascade='all, delete-orphan', lazy=True, order_by='desc(RecetaHistorial.fecha)')

    @property
    def costo_produccion(self):
        """Calcula el costo total de la receta usando precisión decimal"""
        total = sum(
            decimal.Decimal(str(ing.cantidad)) * decimal.Decimal(str(ing.materia_prima.costo_unitario))
            for ing in self.ingredientes
        )
        return float(total)

    @property
    def costo_unitario_producto(self):
        """Calcula cuánto cuesta producir una sola unidad (ej. una pizza)"""
        if self.cantidad_produce > 0:
            return self.costo_produccion / self.cantidad_produce
        return 0

    def __repr__(self):
        return f'<Receta para {self.producto.nombre}>'


class IngredienteReceta(db.Model):
    __tablename__ = 'detalle_receta'

    id = db.Column('id_detalle_receta', db.Integer, primary_key=True)
    receta_id = db.Column('id_receta', db.Integer, db.ForeignKey('receta.id_receta'), nullable=False)
    materia_prima_id = db.Column('id_materia', db.Integer, db.ForeignKey('materia_prima.id_materia'), nullable=False)
    cantidad = db.Column(db.Numeric(10, 4), nullable=False)

    receta = db.relationship('Receta', back_populates='ingredientes')
    materia_prima = db.relationship('MateriaPrima')

    def __repr__(self):
        return f'<IngredienteReceta receta={self.receta_id}>'
    
class RecetaHistorial(db.Model):
    __tablename__ = 'receta_historial'

    id = db.Column('id_historial', db.Integer, primary_key=True)
    receta_id = db.Column('id_receta', db.Integer, db.ForeignKey('receta.id_receta'), nullable=False)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'))
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)
    accion = db.Column(db.String(50), nullable=False)
    detalle = db.Column(db.Text)
    snapshot_json = db.Column(db.Text)

    receta = db.relationship('Receta', back_populates='historial')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<RecetaHistorial receta={self.receta_id} accion={self.accion}>'


class OrdenProduccion(db.Model):
    __tablename__ = 'orden_produccion'

    id = db.Column('id_orden', db.Integer, primary_key=True)
    folio = db.Column(db.String(20), unique=True, nullable=False)
    receta_id = db.Column('id_receta', db.Integer, db.ForeignKey('receta.id_receta'), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False)
    estado = db.Column(
        db.Enum('PENDIENTE', 'EN_PROCESO', 'COMPLETADA', 'CANCELADA'),
        default='PENDIENTE'
    )
    fecha_creacion = db.Column(db.DateTime, default=datetime.datetime.now)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'))
    activo = db.Column(db.Boolean, default=True)

    receta = db.relationship('Receta', back_populates='ordenes')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<Orden {self.folio}>'


class SolicitudProduccion(db.Model):
    __tablename__ = 'solicitud_produccion'

    id = db.Column('id_solicitud', db.Integer, primary_key=True)
    producto_id = db.Column('id_producto', db.Integer, db.ForeignKey('producto.id_producto'), nullable=False)
    cantidad_requerida = db.Column('cantidad', db.Integer, nullable=False)
    estado = db.Column(
        db.Enum('PENDIENTE', 'ATENDIDA', 'CANCELADA'),
        default='PENDIENTE'
    )
    orden_id = db.Column('id_orden', db.Integer, db.ForeignKey('orden_produccion.id_orden'), nullable=True)
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'))

    producto = db.relationship('ProductoTerminado')
    orden = db.relationship('OrdenProduccion')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<Solicitud {self.id} - {self.estado}>'


class Pedido(db.Model):
    __tablename__ = 'pedido'

    id = db.Column('id_pedido', db.Integer, primary_key=True)
    folio = db.Column(db.String(20), unique=True, nullable=False)
    canal = db.Column(db.String(10), nullable=False, default='sucursal')
    cliente_id = db.Column('id_cliente', db.Integer, db.ForeignKey('cliente.id_cliente'), nullable=True)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'), nullable=True)
    mesa = db.Column(db.Integer, nullable=True)
    estado = db.Column(
        db.Enum('CARRITO', 'CONFIRMADO', 'EN_PREPARACION', 'ENTREGADO', 'CANCELADO'),
        default='CARRITO'
    )

    tipo_entrega = db.Column(db.String(20))
    direccion_entrega = db.Column(db.Text)
    subtotal = db.Column(db.Numeric(10, 2), default=0)
    iva = db.Column('impuestos', db.Numeric(10, 2), default=0)
    total = db.Column(db.Numeric(10, 2), default=0)
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)
    activo = db.Column(db.Boolean, default=True)

    cliente = db.relationship('Cliente', back_populates='pedidos')
    usuario = db.relationship('Usuario')
    detalles = db.relationship('DetallePedido', back_populates='pedido', lazy=True)

    def calcular_totales(self):
        self.subtotal = sum(d.subtotal for d in self.detalles)
        self.iva = (self.subtotal * Decimal('0.16')).quantize(Decimal('0.01'))
        self.total = self.subtotal + self.iva

    def __repr__(self):
        return f'<Pedido {self.folio}>'


class DetallePedido(db.Model):
    __tablename__ = 'detalle_pedido'

    id = db.Column('id_detalle', db.Integer, primary_key=True)
    pedido_id = db.Column('id_pedido', db.Integer, db.ForeignKey('pedido.id_pedido'), nullable=False)
    producto_id = db.Column('id_producto', db.Integer, db.ForeignKey('producto.id_producto'), nullable=False)
    cantidad = db.Column(db.Integer, nullable=False)
    precio_unitario = db.Column(db.Numeric(10, 2), nullable=False)

    pedido = db.relationship('Pedido', back_populates='detalles')
    producto = db.relationship('ProductoTerminado')

    @property
    def subtotal(self):
        return Decimal(self.cantidad) * self.precio_unitario

    def __repr__(self):
        return f'<DetallePedido pedido={self.pedido_id}>'


class CorteCaja(db.Model):
    __tablename__ = 'corte_caja'

    id = db.Column('id_corte', db.Integer, primary_key=True)
    fecha = db.Column(db.Date, unique=True, nullable=False)
    total_ventas = db.Column('total_ingresos', db.Numeric(10, 2), default=0)
    total_salidas = db.Column(db.Numeric(10, 2), default=0)
    costos_produccion = db.Column(db.Numeric(10, 2), default=0)
    utilidad = db.Column(db.Numeric(10, 2), default=0)
    num_pedidos = db.Column(db.Integer, default=0)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'))

    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<CorteCaja {self.fecha}>'


class SalidaEfectivo(db.Model):
    __tablename__ = 'salida_efectivo'

    id = db.Column('id_salida', db.Integer, primary_key=True)
    concepto = db.Column(db.String(255), nullable=False)
    proveedor_id = db.Column('id_proveedor', db.Integer, db.ForeignKey('proveedor.id_proveedor'), nullable=True)
    monto = db.Column(db.Numeric(10, 2), nullable=False)
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)
    usuario_id = db.Column('id_usuario', db.Integer, db.ForeignKey('usuario.id_usuario'))

    proveedor = db.relationship('Proveedor')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<SalidaEfectivo {self.concepto}>'
    

class Repartidor(db.Model):
    __tablename__ = 'repartidor'

    id = db.Column('id_repartidor', db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    telefono = db.Column(db.String(20))
    vehiculo = db.Column(db.String(50))
    disponible = db.Column(db.Boolean, default=True)
    activo = db.Column(db.Boolean, default=True)
    fecha_registro = db.Column(db.DateTime, default=datetime.datetime.now)

    pedidos_online = db.relationship('PedidoOnline', back_populates='repartidor', lazy=True)

    def __repr__(self):
        return f'<Repartidor {self.nombre}>'


class PedidoOnline(db.Model):
    __tablename__ = 'pedido_online'

    id = db.Column('id_pedido_online', db.Integer, primary_key=True)
    folio = db.Column(db.String(20), unique=True, nullable=False)
    cliente_nombre = db.Column(db.String(100), nullable=False)
    cliente_telefono = db.Column(db.String(20))
    direccion_envio = db.Column(db.Text)
    tipo_entrega = db.Column(db.Enum('DOMICILIO', 'RECOGER_TIENDA'), default='DOMICILIO')
    estatus = db.Column(
        db.Enum('NUEVO', 'PREPARANDO', 'EN_CAMINO', 'ENTREGADO', 'CANCELADO'),
        default='NUEVO'
    )
    total = db.Column(db.Numeric(10, 2), default=0)
    fecha_pedido = db.Column(db.DateTime, default=datetime.datetime.now)
    id_repartidor = db.Column(db.Integer, db.ForeignKey('repartidor.id_repartidor'), nullable=True)
    fecha_asignacion = db.Column(db.DateTime, nullable=True)
    fecha_entrega = db.Column(db.DateTime, nullable=True)
    id_usuario_cambio = db.Column(db.Integer, db.ForeignKey('usuario.id_usuario'), nullable=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('cliente.id_cliente'), nullable=True)

    repartidor = db.relationship('Repartidor', back_populates='pedidos_online')
    usuario_cambio = db.relationship('Usuario', foreign_keys=[id_usuario_cambio])
    detalles = db.relationship('DetallePedidoOnline', back_populates='pedido_online',
                                lazy=True, cascade='all, delete-orphan')
    historial = db.relationship('PedidoOnlineHistorial', back_populates='pedido_online',
                                 lazy=True, cascade='all, delete-orphan')
    cliente = db.relationship('Cliente', foreign_keys=[cliente_id])

    def __repr__(self):
        return f'<PedidoOnline {self.folio}>'


class DetallePedidoOnline(db.Model):
    __tablename__ = 'detalle_pedido_online'

    id = db.Column(db.Integer, primary_key=True)
    id_pedido_online = db.Column(db.Integer, db.ForeignKey('pedido_online.id_pedido_online'), nullable=False)
    id_item_menu = db.Column(db.Integer, nullable=False)
    cantidad = db.Column(db.Integer, nullable=False)
    precio_unitario = db.Column(db.Numeric(10, 2), nullable=False)

    pedido_online = db.relationship('PedidoOnline', back_populates='detalles')

    @property
    def subtotal(self):
        return Decimal(self.cantidad) * self.precio_unitario

    def __repr__(self):
        return f'<DetallePedidoOnline pedido={self.id_pedido_online}>'


class PedidoOnlineHistorial(db.Model):
    __tablename__ = 'pedido_online_historial'

    id = db.Column(db.Integer, primary_key=True)
    id_pedido_online = db.Column(db.Integer, db.ForeignKey('pedido_online.id_pedido_online'), nullable=False)
    estatus_anterior = db.Column(db.String(20))
    estatus_nuevo = db.Column(db.String(20), nullable=False)
    id_usuario = db.Column(db.Integer, db.ForeignKey('usuario.id_usuario'))
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)

    pedido_online = db.relationship('PedidoOnline', back_populates='historial')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<PedidoOnlineHistorial {self.estatus_nuevo}>'


class MenuOnline(db.Model):
    __tablename__ = 'menu_online'

    id = db.Column('id_item', db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    descripcion = db.Column(db.Text)
    categoria = db.Column(db.String(50))
    precio_online = db.Column(db.Numeric(10, 2), nullable=False)
    imagen_url = db.Column(db.String(255))
    visible_online = db.Column(db.Boolean, default=True)
    activo = db.Column(db.Boolean, default=True)
    id_producto = db.Column(db.Integer, db.ForeignKey('producto.id_producto'), nullable=True)
    fecha_creacion = db.Column(db.DateTime, default=datetime.datetime.now)

    producto = db.relationship('ProductoTerminado')
    historial_precios = db.relationship('MenuOnlineHistorialPrecio', back_populates='item',
                                         lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f'<MenuOnline {self.nombre}>'


class MenuOnlineHistorialPrecio(db.Model):
    __tablename__ = 'menu_online_historial_precio'

    id = db.Column(db.Integer, primary_key=True)
    id_item = db.Column(db.Integer, db.ForeignKey('menu_online.id_item'), nullable=False)
    precio_anterior = db.Column(db.Numeric(10, 2))
    precio_nuevo = db.Column(db.Numeric(10, 2), nullable=False)
    id_usuario = db.Column(db.Integer, db.ForeignKey('usuario.id_usuario'))
    fecha = db.Column(db.DateTime, default=datetime.datetime.now)

    item = db.relationship('MenuOnline', back_populates='historial_precios')
    usuario = db.relationship('Usuario')

    def __repr__(self):
        return f'<MenuOnlineHistorialPrecio item={self.id_item}>'