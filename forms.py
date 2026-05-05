from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import FileField, StringField, PasswordField, SelectField, BooleanField
from wtforms import validators, ValidationError
from wtforms import DecimalField, TextAreaField, IntegerField
from flask_wtf.file import FileAllowed
from wtforms import SelectField, DecimalField, StringField, FloatField
from wtforms.validators import DataRequired, NumberRange


def password_opcional(form, field):
    """
    Si el campo está vacío, no valida nada (modo edición sin cambio).
    Si tiene valor, exige mínimo 8 chars + mayúscula + minúscula +
    número + carácter especial.
    """
    if not field.data:
        return

    import re
    if len(field.data) < 8:
        raise ValidationError('Mínimo 8 caracteres.')
    patron = r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[@$!%*?&])'
    if not re.match(patron, field.data):
        raise ValidationError(
            'Debe incluir mayúscula, minúscula, número y carácter especial.'
        )


class LoginForm(FlaskForm):
    nombre_usuario = StringField('Nombre de Usuario', [
        validators.DataRequired(message='El nombre de usuario es requerido'),
        validators.Length(min=3, max=50)
    ])
    password = PasswordField('Contraseña', [
        validators.DataRequired(message='La contraseña es requerida')
    ])


from wtforms import StringField, PasswordField, SelectField, validators
from wtforms.validators import ValidationError, DataRequired, Length, Optional, EqualTo
from flask_wtf import FlaskForm

def password_opcional(form, field):
    """Validador personalizado: requerido si no hay usuario (nuevo), opcional si es edición."""
    if not hasattr(form, 'usuario_id') or not form.usuario_id:
        if not field.data:
            raise ValidationError('La contraseña es requerida para usuarios nuevos.')
    
    if field.data:
        if len(field.data) < 8:
            raise ValidationError('La contraseña debe tener al menos 8 caracteres.')
        if not any(c.isupper() for c in field.data):
            raise ValidationError('La contraseña debe contener al menos una mayúscula.')
        if not any(c.islower() for c in field.data):
            raise ValidationError('La contraseña debe contener al menos una minúscula.')
        if not any(c.isdigit() for c in field.data):
            raise ValidationError('La contraseña debe contener al menos un número.')
        if not any(c in '!@#$%^&*(),.?":{}|<>' for c in field.data):
            raise ValidationError('La contraseña debe contener al menos un carácter especial.')

class UsuarioForm(FlaskForm):
    def __init__(self, *args, **kwargs):
        self.usuario_id = kwargs.pop('usuario_id', None)
        super(UsuarioForm, self).__init__(*args, **kwargs)
    
    nombre_completo = StringField('Nombre Completo', [
        DataRequired(message='El nombre completo es requerido'),
        Length(min=3, max=100)
    ])
    
    nombre_usuario = StringField('Nombre de Usuario', [
        DataRequired(message='El nombre de usuario es requerido'),
        Length(min=3, max=50)
    ])
    
    password = PasswordField('Contraseña', [
        Length(min=8, max=128, message='La contraseña debe tener entre 8 y 128 caracteres.')
    ])
    
    confirmar_password = PasswordField('Confirmar Contraseña', [
        Length(min=8, max=128, message='La confirmación debe tener entre 8 y 128 caracteres.'),
    ])
    
    rol_id = SelectField('Rol', coerce=int, choices=[], validators=[
        DataRequired(message='Selecciona un rol')
    ])
    
    def validate_confirmar_password(self, field):
        """Valida confirmación solo si se proporcionó contraseña."""
        if self.password.data:
            if not field.data:
                raise ValidationError('Debes confirmar la contraseña.')
            if field.data != self.password.data:
                raise ValidationError('Las contraseñas no coinciden.')
        elif not self.usuario_id and not self.password.data:
            pass


class ClienteForm(FlaskForm):
    nombre = StringField('Nombre', [
        validators.DataRequired(message='El nombre es requerido'),
        validators.Length(min=3, max=100)
    ])
    telefono = StringField('Teléfono (Opcional)', [
        validators.Optional(),
        validators.Length(max=10)
    ])
    correo = StringField('Correo Electrónico', [
        validators.DataRequired(message='El correo es requerido'),
        validators.Email(message='Ingresa un correo válido'),
        validators.Length(max=100)
    ])


class ProveedorForm(FlaskForm):
    nombre = StringField('Nombre', [
        validators.DataRequired(message='El nombre es requerido'),
        validators.Length(min=3, max=100)
    ])
    telefono = StringField('Teléfono (Opcional)', [
        validators.Optional(),
        validators.Length(max=10)
    ])
    correo = StringField('Correo Electrónico', [
        validators.DataRequired(message='El correo es requerido'),
        validators.Email(message='Ingresa un correo válido'),
        validators.Length(max=100)
    ])
    insumos_suministra = StringField('Insumos que Suministra (Opcional)', [
        validators.Optional(),
        validators.Length(max=300)
    ])
    

class RolForm(FlaskForm):
    descripcion = StringField('Descripción', [
        validators.DataRequired(message='La descripción es requerida'),
        validators.Length(min=3, max=255)
    ])
    
class MateriaPrimaForm(FlaskForm):
    nombre = StringField('Nombre', [
        validators.DataRequired(message='El nombre es requerido'),
        validators.Length(min=3, max=100)
    ])
    unidad_base = SelectField('Unidad de Medida', choices=[
        ('kg', 'Kilogramos (kg)'),
        ('lt', 'Litros (lt)'),
        ('pieza', 'Piezas (pza)')
    ], validators=[
        validators.DataRequired(message='La unidad base es requerida')
    ])
    porcentaje_merma = DecimalField('Porcentaje de Merma (%)', [
        validators.Optional(),
        validators.NumberRange(min=0, max=100, message='Entre 0 y 100')
    ], places=2, default=Decimal('0'))
    stock_minimo = DecimalField('Stock Mínimo', [
        validators.DataRequired(message='El stock mínimo es requerido'),
        validators.NumberRange(min=0.01, max=100, message='El stock mínimo no puede ser cero')
    ], places=2)
    costo_unitario = DecimalField('Costo Unitario', [
        validators.DataRequired(message='El costo unitario es requerido'),
        validators.NumberRange(min=0, max=1000, message='Debe ser mayor o igual a 0')
    ], places=2, default=Decimal('0'))


class CompraForm(FlaskForm):
    proveedor_id = SelectField(
        'Proveedor',
        coerce=int,
        validators=[
            DataRequired(message='Selecciona un proveedor')
        ]
    )

    cantidad = DecimalField(
        'Cantidad',
        validators=[
            DataRequired(message='La cantidad es requerida'),
            NumberRange(min=0.0001, max=100, message='La cantidad debe ser mayor a 0')
        ]
    )

    unidad_compra = StringField(
        'Unidad',
        validators=[
            DataRequired(message='La unidad de compra es requerida'),
            Length(min=1, max=30)
        ]
    )

    materia_id = SelectField(
        'Insumo',
        coerce=int,
        validators=[
            DataRequired(message='Selecciona un insumo')
        ]
    )

    equivalencia_unidad_base = FloatField(
        'Equivalencia',
        validators=[
            DataRequired(message='La equivalencia es requerida'),
            NumberRange(min=0.0001, max=1000, message='Debe ser mayor a 0')
        ]
    )

    costo_unitario = FloatField(
        'Costo',
        validators=[
            DataRequired(message='El costo es requerido'),
            NumberRange(min=0, max=500, message='El costo no puede ser negativo')
        ]
    )


class DetalleCompraForm(FlaskForm):
    """Línea de detalle — usado como referencia, el form dinámico va en JS."""
    materia_id            = SelectField('Insumo', coerce=int)
    cantidad              = DecimalField('Cantidad', places=2)
    unidad_compra         = StringField('Unidad de Compra')
    equivalencia_unidad_base = DecimalField('Equivalencia a unidad base', places=4, default=1)
    costo_unitario        = DecimalField('Costo Unitario', places=2)


class ProductoRecetaForm(FlaskForm):
    nombre = StringField('Nombre del producto', [
        validators.DataRequired(message='El nombre es requerido'),
        validators.Length(min=3, max=100)
    ])
    descripcion = StringField('Descripción', [
        validators.Optional(),
        validators.Length(max=255)
    ])
    precio = DecimalField('Precio de venta', [
        validators.DataRequired(message='El precio es requerido'),
        validators.NumberRange(min=0.01, message='El precio debe ser mayor a 0')
    ], places=2)
    rendimiento = IntegerField('Cantidad que produce (rendimiento)', [
        validators.DataRequired(message='El rendimiento es requerido'),
        validators.NumberRange(min=1, max=10, message='El rendimiento debe ser entre 1 y 10')
    ])

class IngredienteForm(FlaskForm):
    materia_prima_id = SelectField('Ingrediente', 
                                   coerce=int, 
                                   choices=[],
                                   validators=[
                                       validators.DataRequired(message='Selecciona un ingrediente')
                                   ])
    cantidad = DecimalField('Cantidad', [
        validators.DataRequired(message='La cantidad es requerida'),
        validators.NumberRange(min=0.001, message='La cantidad debe ser mayor a 0')
    ], places=3)
    
    def validate_materia_prima_id(self, field):
        if not field.data or field.data <= 0:
            raise ValidationError('Por favor selecciona un ingrediente válido')


class OrdenProduccionForm(FlaskForm):
        receta_id = SelectField('Receta / Producto', coerce=str, validators=[
        validators.DataRequired(message='Selecciona una receta')
    ])
        cantidad = IntegerField('Cantidad a producir', [
        validators.DataRequired(message='La cantidad es requerida'),
        validators.NumberRange(min=1, max=50, message='La cantidad debe estar entre 1 y 50')
    ])
    
    
class SolicitudForm(FlaskForm):
    producto_id = SelectField('Producto a Solicitar', coerce=int, validators=[
        validators.DataRequired(message='Selecciona un producto')
    ])
    cantidad = IntegerField('Cantidad Requerida', [
        validators.DataRequired(message='La cantidad es requerida'),
        validators.NumberRange(min=1, max=50, message='La cantidad debe estar entre 1 y 50')
    ])


from wtforms import TextAreaField

class PedidoSucursalForm(FlaskForm):
    mesa = IntegerField('Mesa', [
        validators.DataRequired(message='La mesa es obligatoria'),
        validators.NumberRange(min=1, max=99, message='Mesa debe estar entre 1 y 99')
    ])
    cliente_id = SelectField('Cliente (opcional)', coerce=int, validators=[
        validators.Optional()
    ])

class CambiarEstadoPedidoForm(FlaskForm):
    estado = SelectField('Nuevo Estado', choices=[
        ('CONFIRMADO',     'Confirmado'),
        ('EN_PREPARACION', 'En Preparación'),
        ('ENTREGADO',      'Entregado'),
        ('CANCELADO',      'Cancelado'),
    ], validators=[validators.DataRequired()])


class SalidaEfectivoForm(FlaskForm):
    concepto = StringField('Concepto', [
        validators.DataRequired(message='El concepto es obligatorio'),
        validators.Length(min=3, max=255)
    ])
    proveedor_id = SelectField('Proveedor relacionado', coerce=int, validators=[
        validators.DataRequired(message='El proveedor es obligatorio')
    ])
    monto = DecimalField('Monto', [
        validators.DataRequired(message='El monto es obligatorio'),
        validators.NumberRange(min=0.01, max=5000, message='El monto debe estar entre 0.01 y 5000')
    ], places=2)


class FiltroFechasForm(FlaskForm):
    fecha_desde = StringField('Desde', [
        validators.DataRequired(message='La fecha inicial es obligatoria')
    ])
    fecha_hasta = StringField('Hasta', [
        validators.DataRequired(message='La fecha final es obligatoria')
    ])

    def validate_fecha_hasta(self, field):
        import datetime
        try:
            d = datetime.date.fromisoformat(self.fecha_desde.data)
            h = datetime.date.fromisoformat(field.data)
            if h < d:
                raise ValidationError('La fecha final no puede ser menor a la inicial.')
        except (ValueError, TypeError):
            raise ValidationError('Formato de fecha inválido. Usa YYYY-MM-DD.')
        

class ProductoForm(FlaskForm):
    nombre = StringField('Nombre', [
        validators.DataRequired(message='El nombre es obligatorio'),
        validators.Length(min=3, max=100, message='Debe tener entre 3 y 100 caracteres')
    ])

    descripcion = TextAreaField('Descripción', [
        validators.Optional(),
        validators.Length(max=500, message='Máximo 500 caracteres')
    ])

    categoria = SelectField('Categoría', choices=[
        ('', '— Selecciona —'),
        ('Pizzas', 'Pizzas'),
        ('Bebidas', 'Bebidas'),
        ('Extras', 'Extras')
    ], validators=[
        validators.DataRequired(message='Debes seleccionar una categoría')
    ])

    precio_online = DecimalField('Precio de venta ($)', [
        validators.DataRequired(message='El precio es obligatorio'),
        validators.NumberRange(min=0.01, max=700, message='El precio debe estar entre 0.01 y 700')
    ], places=2)

    imagen = FileField('Imagen', validators=[
        validators.Optional(),
        FileAllowed(['jpg', 'jpeg', 'png', 'webp'], 'Solo imágenes válidas (JPG, PNG, WEBP)')
    ])

    visible_online = BooleanField('Visible en la tienda online')


class AjusteInventarioForm(FlaskForm):
    id_producto = SelectField('Producto', coerce=str, validators=[
        validators.DataRequired(message='Selecciona un producto')
    ])
    tipo = SelectField('Tipo de ajuste', choices=[
        ('', '— Selecciona —'),
        ('ENTRADA', 'Entrada (suma al stock)'),
        ('SALIDA', 'Salida (resta al stock)')
    ], validators=[
        validators.DataRequired(message='Selecciona un tipo de ajuste')
    ])
    cantidad = IntegerField('Cantidad', [
        validators.DataRequired(message='La cantidad es requerida'),
        validators.NumberRange(min=1, max=100, message='La cantidad debe ser mayor a cero')
    ])
    motivo = TextAreaField('Motivo', [
        validators.DataRequired(message='El motivo es obligatorio'),
        validators.Length(min=3, max=500, message='Mínimo 3 caracteres')
    ])


from wtforms import StringField, validators
from flask_wtf import FlaskForm

class RepartidorForm(FlaskForm):
    nombre = StringField('Nombre', [
        validators.DataRequired(message='El nombre es requerido'),
        validators.Length(min=3, max=100, message='El nombre debe tener entre 3 y 100 caracteres')
    ])
    
    telefono = StringField('Teléfono (Opcional)', [
        validators.Optional(),
        validators.Length(max=10, message='El teléfono debe tener 10 dígitos'),
        validators.Regexp(r'^\d+$', message='El teléfono solo debe contener números')
    ])
    
    vehiculo = StringField('Vehículo', [
        validators.DataRequired(message='El vehículo es requerido'),
        validators.Length(min=3, max=100, message='El vehículo debe tener entre 3 y 100 caracteres')
    ])

from flask_wtf import FlaskForm
from wtforms import SelectField
from wtforms.validators import DataRequired

class AsignarRepartidorForm(FlaskForm):
    id_repartidor = SelectField(
        'Repartidor',
        coerce=int,
        validators=[DataRequired(message="Selecciona un repartidor.")]
    )


class ClienteLoginForm(FlaskForm):
    correo = StringField('Correo Electrónico', [
        validators.DataRequired(message='El correo electrónico es obligatorio.'),
        validators.Email(message='Por favor, ingresa un correo electrónico válido (ejemplo: usuario@dominio.com).')
    ])
    password = PasswordField('Contraseña', [
        validators.DataRequired(message='La contraseña es obligatoria para iniciar sesión.')
    ])

class Verificar2FAForm(FlaskForm):
    codigo = StringField('Código de Verificación', [
        validators.DataRequired(message='El código de verificación es obligatorio.'),
        validators.Length(min=6, max=6, message='El código debe tener exactamente 6 caracteres.'),
        validators.Regexp(r'^\d{6}$', message='El código debe contener únicamente números.')
    ])