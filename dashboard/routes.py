from dashboard import dashboard_bp
from decorators import roles_required
from flask import render_template, current_app, redirect, url_for, flash, request
from flask_login import login_required, current_user, logout_user
from models import db
from sqlalchemy import text
import json
import datetime

def _call_view(view_name, params=None):
    try:
        if params:
            placeholders = ', '.join([f':{k}' for k in params.keys()])
            result = db.session.execute(text(f'SELECT * FROM {view_name} WHERE {placeholders}'), params)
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


def _call_view_scalar(view_name, params=None, default=None):
    try:
        result = _call_view(view_name, params)
        if result and len(result) > 0:
            return result[0]
        return default
    except Exception as e:
        current_app.logger.warning(f'Vista scalar fallida {view_name}: {e}')
        return default


def _call_sp(sp_name, params=None):
    try:
        if params:
            result = db.session.execute(text(f'CALL {sp_name}(:{", :".join(params.keys())})'), params)
        else:
            result = db.session.execute(text(f'CALL {sp_name}()'))
        
        rows = result.fetchall()
        
        if rows:
            keys = result.keys()
            return [dict(zip(keys, row)) for row in rows]
        return []
    except Exception as e:
        current_app.logger.warning(f'SP fallido {sp_name}: {e}')
        return []


def _call_sp_scalar(sp_name, params=None, default=None):
    try:
        result = _call_sp(sp_name, params)
        if result and len(result) > 0:
            return result[0]
        return default
    except Exception as e:
        current_app.logger.warning(f'SP scalar fallido {sp_name}: {e}')
        return default


@dashboard_bp.route('/dashboard')
@login_required
@roles_required('ADMINISTRADOR')
def dashboard():
    rol = current_user.rol.nombre
    stats = _call_view_scalar('vw_dashboard_stats', default={
        'ventas_hoy': 0, 'pedidos_hoy': 0,
        'insumos_en_minimo': 0, 'utilidad_hoy': 0
    })
    
    fecha_desde = None
    fecha_hasta = None
    filtro_activo = False
    ventas_7dias = []
    ventas_mensual = []
    top_productos = []
    alertas_insumos = []
    utilidad_tabla = []
    
    if rol == 'ADMINISTRADOR':
        hoy = datetime.date.today()
        
        _desde_str = request.args.get('desde', '').strip()
        _hasta_str = request.args.get('hasta', '').strip()
        
        try:
            fecha_desde = datetime.date.fromisoformat(_desde_str) if _desde_str else None
        except ValueError:
            fecha_desde = None
        
        try:
            fecha_hasta = datetime.date.fromisoformat(_hasta_str) if _hasta_str else None
        except ValueError:
            fecha_hasta = None
        
        if fecha_desde or fecha_hasta:
            filtro_activo = True
            _desde = fecha_desde or datetime.date(hoy.year, 1, 1)
            _hasta = fecha_hasta or hoy
            
            ventas_7dias = _call_sp('sp_ventas_por_rango', {'p_desde': str(_desde), 'p_hasta': str(_hasta)})
            
            ventas_mensual = _call_sp('sp_ventas_mensuales_por_rango', {'p_desde': str(_desde), 'p_hasta': str(_hasta)})
            
            top_productos = _call_sp('sp_top_5_productos_por_rango', {'p_desde': str(_desde), 'p_hasta': str(_hasta)})
        else:
            ventas_7dias_data = _call_view('vw_ventas_diarias')
            hoy_str = str(hoy)
            hace_7_dias = hoy - datetime.timedelta(days=6)
            ventas_7dias = [
                {'dia': r.get('fecha'), 'total': r.get('total_ventas', 0), 'pedidos': r.get('cantidad_pedidos', 0)}
                for r in ventas_7dias_data 
                if r.get('fecha') and r.get('fecha') >= hace_7_dias
            ]
            for v in ventas_7dias:
                fecha_val = v.get('dia')
                if isinstance(fecha_val, (datetime.date, datetime.datetime)):
                    v['dia'] = fecha_val.strftime('%d/%m')
                elif isinstance(fecha_val, str):
                    try:
                        v['dia'] = datetime.datetime.strptime(fecha_val, '%Y-%m-%d').strftime('%d/%m')
                    except:
                        pass
            
            ventas_mensual_data = _call_view('vw_ventas_mensuales_rango')
            anio_actual = hoy.year
            meses_es = {
                'Jan': 'Ene', 'Feb': 'Feb', 'Mar': 'Mar', 'Apr': 'Abr',
                'May': 'May', 'Jun': 'Jun', 'Jul': 'Jul', 'Aug': 'Ago',
                'Sep': 'Sep', 'Oct': 'Oct', 'Nov': 'Nov', 'Dec': 'Dic'
            }
            meses_orden = ['Ene','Feb','Mar','Abr','May','Jun',
                        'Jul','Ago','Sep','Oct','Nov','Dic']
            ventas_dict = {}
            for r in ventas_mensual_data:
                if r.get('anio') == anio_actual:
                    mes_abr = str(r.get('mes', '')).split(' ')[0]
                    mes_es  = meses_es.get(mes_abr, mes_abr)
                    ventas_dict[mes_es] = float(r.get('total_ventas', 0))

            ventas_mensual = [
                {'mes': mes, 'total': ventas_dict.get(mes, 0)}
                for mes in meses_orden
            ]
            
            top_productos_data = _call_view('vw_top_productos_rango')
            top_productos = sorted(top_productos_data, key=lambda x: x.get('total_vendido', 0), reverse=True)[:5]
        
        utilidad_tabla = _call_view('vw_utilidad_producto')
        utilidad_tabla = sorted(utilidad_tabla, key=lambda x: x.get('margen_porcentaje', 0), reverse=True)
        
        alertas_insumos = _call_view('vw_alertas_insumos')
    
    chart_7dias = {
        'labels': [r.get('dia', '') for r in ventas_7dias],
        'ventas': [float(r.get('total', 0)) for r in ventas_7dias],
    }
    chart_mensual = {
        'labels': [r.get('mes', '') for r in ventas_mensual],
        'ventas': [float(r.get('total', 0)) for r in ventas_mensual],
    }
    chart_top = {
        'labels': [r.get('nombre', '') for r in top_productos],
        'valores': [int(r.get('total_vendido', 0)) for r in top_productos],
    }
    
    return render_template(
        'dashboard/dashboard.html',
        stats=stats,
        chart_7dias=json.dumps(chart_7dias),
        chart_mensual=json.dumps(chart_mensual),
        chart_top=json.dumps(chart_top),
        utilidad_tabla=utilidad_tabla,
        alertas_insumos=alertas_insumos,
        rol=rol,
        filtro_activo=filtro_activo,
        fecha_desde=fecha_desde.isoformat() if fecha_desde else '',
        fecha_hasta=fecha_hasta.isoformat() if fecha_hasta else '',
    )