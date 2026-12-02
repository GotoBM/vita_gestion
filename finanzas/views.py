import csv
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accesos.alcance import comunidades_visibles, es_global, exigir_comunidad, movimientos_de
from informes.exportar import texto_seguro
from .forms import AnularForm, ImportarForm, MovimientoForm, PagoForm, PresupuestoForm
from .importar import ErrorImportacion, importar as importar_csv, plantilla_csv
from .models import Importacion, Movimiento, PresupuestoLinea, RegistroFinanzas, Tipo
from .servicio import (
    categorias_visibles, gastos_comunes, morosidad, pendientes_resumen, periodo_de, por_categoria,
    presupuesto_vs_real, registrar, totales,
)

E = Movimiento.Estado
POR_PAGINA = 25


def entero_o_none(valor):
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def contexto(request, seccion):
    """Selector de comunidad y período, compartido por todas las secciones."""
    usuario = request.user
    comunidades = list(comunidades_visibles(usuario).order_by('nombre'))
    comunidad_id = entero_o_none(request.GET.get('comunidad'))
    comunidad = next((c for c in comunidades if c.pk == comunidad_id), None)
    periodo = periodo_de(request.GET.get('periodo', ''))
    base = movimientos_de(usuario)
    if comunidad:
        base = base.filter(comunidad=comunidad)
    seleccion = {k: v for k, v in {'comunidad': comunidad.pk if comunidad else '', 'periodo': periodo.valor}.items() if v}
    return {
        'admin_section': 'finanzas', 'seccion': seccion, 'comunidades': comunidades, 'comunidad': comunidad,
        'periodo': periodo, 'base': base,
        'seleccion_qs': urlencode(seleccion),
        'comunidad_qs': urlencode({'comunidad': comunidad.pk} if comunidad else {}),
        'periodo_anterior': periodo.anterior().valor, 'periodo_siguiente': periodo.siguiente().valor,
        'mes_actual': f'{timezone.localdate():%Y-%m}',
        'ids_comunidades': [comunidad.pk] if comunidad else [c.pk for c in comunidades],
        've_remuneraciones': usuario.has_perm('finanzas.ver_remuneraciones'),
    }


@login_required
@permission_required('finanzas.view_movimiento', raise_exception=True)
def resumen(request):
    ctx = contexto(request, 'resumen')
    base, periodo = ctx['base'], ctx['periodo']
    ctx.update({
        'totales': totales(base, periodo),
        'pendientes': pendientes_resumen(base),
        'categorias': por_categoria(base, periodo),
        'presupuesto': presupuesto_vs_real(request.user, base, ctx['ids_comunidades'], periodo)
        if request.user.has_perm('finanzas.view_presupuestolinea') else None,
        'recientes': base.select_related('comunidad', 'categoria')[:8],
    })
    return render(request, 'finanzas/resumen.html', ctx)


def filtrar_movimientos(request, base, periodo):
    tipo = request.GET.get('tipo', '')
    estado = request.GET.get('estado', '')
    categoria = entero_o_none(request.GET.get('categoria'))
    q = request.GET.get('q', '').strip()
    movimientos = base.filter(fecha__range=(periodo.desde, periodo.hasta))
    if tipo in Tipo.values:
        movimientos = movimientos.filter(tipo=tipo)
    else:
        tipo = ''
    if estado in E.values:
        movimientos = movimientos.filter(estado=estado)
    else:
        estado = ''
    if categoria:
        movimientos = movimientos.filter(categoria_id=categoria)
    if q:
        movimientos = movimientos.filter(
            Q(descripcion__icontains=q) | Q(numero_documento__icontains=q) | Q(proveedor__nombre__icontains=q)
            | Q(unidad__identificador__iexact=q))
    filtros = {k: v for k, v in {'tipo': tipo, 'estado': estado, 'categoria': categoria or '', 'q': q}.items() if v}
    return movimientos.select_related('comunidad', 'categoria', 'unidad', 'proveedor'), filtros


@login_required
@permission_required('finanzas.view_movimiento', raise_exception=True)
def movimientos(request):
    ctx = contexto(request, 'movimientos')
    lista, filtros = filtrar_movimientos(request, ctx['base'], ctx['periodo'])
    sumas = lista.exclude(estado=E.ANULADO).aggregate(
        ingresos=Sum('monto', filter=Q(tipo=Tipo.INGRESO), default=0),
        egresos=Sum('monto', filter=Q(tipo=Tipo.EGRESO), default=0))
    page_obj = Paginator(lista.order_by('-fecha', '-id'), POR_PAGINA).get_page(request.GET.get('page'))
    ctx.update({
        'movimientos': page_obj.object_list, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'sumas': sumas, 'filtros': filtros, 'filtros_qs': urlencode({**filtros}),
        'categorias': categorias_visibles(request.user), 'estados': E.choices, 'tipos': Tipo.choices,
        'export_qs': urlencode({**filtros, 'comunidad': ctx['comunidad'].pk if ctx['comunidad'] else '',
                                'periodo': ctx['periodo'].valor}),
    })
    return render(request, 'finanzas/movimientos.html', ctx)


@login_required
@permission_required('finanzas.view_movimiento', raise_exception=True)
def pendientes(request):
    ctx = contexto(request, 'pendientes')
    tipo = request.GET.get('tipo', '')
    lista = ctx['base'].filter(estado=E.PENDIENTE)
    if tipo in Tipo.values:
        lista = lista.filter(tipo=tipo)
    else:
        tipo = ''
    if request.GET.get('vencidos') == '1':
        lista = lista.filter(vence__lt=timezone.localdate())
    lista = lista.select_related('comunidad', 'categoria', 'unidad', 'proveedor').order_by(
        F('vence').asc(nulls_last=True), 'fecha', 'id')
    page_obj = Paginator(lista, POR_PAGINA).get_page(request.GET.get('page'))
    ctx.update({
        'movimientos': page_obj.object_list, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'resumen_pendientes': pendientes_resumen(ctx['base']), 'tipo': tipo,
        'solo_vencidos': request.GET.get('vencidos') == '1', 'hoy': timezone.localdate(),
        'filtros_qs': urlencode({k: v for k, v in {'tipo': tipo, 'vencidos': request.GET.get('vencidos', '')}.items() if v}),
    })
    return render(request, 'finanzas/pendientes.html', ctx)


@login_required
@permission_required('finanzas.view_movimiento', raise_exception=True)
def gastos(request):
    ctx = contexto(request, 'gastos')
    ctx.update({'gastos': gastos_comunes(ctx['base'], ctx['periodo']), 'morosos': morosidad(ctx['base'])})
    ctx['deuda_total'] = sum(m['deuda'] for m in ctx['morosos'])
    return render(request, 'finanzas/gastos.html', ctx)


@login_required
@permission_required('finanzas.view_presupuestolinea', raise_exception=True)
def presupuesto(request):
    ctx = contexto(request, 'presupuesto')
    comunidad, anio = ctx['comunidad'], ctx['periodo'].anio
    puede_editar = request.user.has_perm('finanzas.change_presupuestolinea')
    form = None
    if comunidad:
        categorias = categorias_visibles(request.user).filter(activa=True).order_by('tipo', 'orden', 'nombre')
        actuales = dict(PresupuestoLinea.objects.filter(comunidad=comunidad, anio=anio).values_list(
            'categoria', 'monto'))
        if request.method == 'POST':
            if not puede_editar:
                raise PermissionDenied('No puedes modificar presupuestos.')
            exigir_comunidad(request.user, comunidad)
            form = PresupuestoForm(request.POST, categorias=categorias, iniciales=actuales)
            if form.is_valid():
                cambios = 0
                with transaction.atomic():
                    for categoria_id, monto in form.montos().items():
                        if actuales.get(categoria_id, 0) != monto:
                            PresupuestoLinea.objects.update_or_create(
                                comunidad=comunidad, anio=anio, categoria_id=categoria_id,
                                defaults={'monto': monto, 'actualizado_por': request.user})
                            cambios += 1
                    if cambios:
                        registrar(request.user, f'Actualizó el presupuesto {anio} ({cambios} categoría(s))', comunidad)
                messages.success(request, f'Presupuesto {anio} guardado.' if cambios else 'No hubo cambios.')
                return redirect(f"{reverse('finanzas:presupuesto')}?comunidad={comunidad.pk}&periodo={anio}")
        else:
            form = PresupuestoForm(categorias=categorias, iniciales=actuales)
        anual = periodo_de(str(anio))
        comparacion = {f['categoria'].pk: f for f in presupuesto_vs_real(request.user, ctx['base'], [comunidad.pk], anual)}
        ctx['grupos'] = [
            (Tipo(tipo).label + 's', [
                {'categoria': c, 'campo': campo, 'real': comparacion.get(c.pk, {}).get('real', 0),
                 'ejecucion': comparacion.get(c.pk, {}).get('ejecucion'), 'alerta': comparacion.get(c.pk, {}).get('alerta')}
                for c, campo in form.filas() if c.tipo == tipo])
            for tipo in Tipo.values]
        ctx['totales_presupuesto'] = {
            tipo: sum(actuales.get(c.pk, 0) for c in categorias if c.tipo == tipo) for tipo in Tipo.values}
    ctx.update({'form': form, 'anio': anio, 'puede_editar': puede_editar})
    return render(request, 'finanzas/presupuesto.html', ctx)


@login_required
@permission_required('finanzas.importar_movimiento', raise_exception=True)
def importar(request):
    ctx = contexto(request, 'importar')
    errores = []
    if request.method == 'POST':
        form = ImportarForm(request.POST, request.FILES, usuario=request.user)
        if form.is_valid():
            comunidad = form.cleaned_data['comunidad']
            exigir_comunidad(request.user, comunidad)
            try:
                imp = importar_csv(form.cleaned_data['archivo'], comunidad, form.cleaned_data['fuente'], request.user)
            except ErrorImportacion as error:
                errores = error.errores
            else:
                registrar(request.user, f'Importó {imp.importadas} movimiento(s) desde {imp.get_fuente_display()} '
                                        f'({imp.nombre_archivo}; {imp.duplicadas} ya existían)', comunidad)
                messages.success(request, f'Se importaron {imp.importadas} movimiento(s).'
                                 + (f' {imp.duplicadas} ya estaban importados y se omitieron.' if imp.duplicadas else ''))
                return redirect(f"{reverse('finanzas:importar')}?comunidad={comunidad.pk}")
    else:
        form = ImportarForm(usuario=request.user, initial={'comunidad': ctx['comunidad']})
    importaciones = Importacion.objects.filter(comunidad_id__in=ctx['ids_comunidades']).select_related(
        'comunidad', 'creado_por')[:20]
    ctx.update({'form': form, 'errores': errores, 'importaciones': importaciones})
    return render(request, 'finanzas/importar.html', ctx)


@login_required
@permission_required('finanzas.importar_movimiento', raise_exception=True)
def plantilla(request):
    respuesta = HttpResponse('﻿' + plantilla_csv(), content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = 'attachment; filename="plantilla_movimientos.csv"'
    return respuesta


@login_required
@permission_required('finanzas.exportar_movimiento', raise_exception=True)
def exportar(request):
    ctx = contexto(request, 'movimientos')
    lista, _ = filtrar_movimientos(request, ctx['base'], ctx['periodo'])
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    nombre = f"movimientos_{ctx['comunidad'].pk if ctx['comunidad'] else 'todas'}_{ctx['periodo'].valor}.csv"
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
    respuesta.write('﻿')  # para que Excel reconozca los acentos
    escritor = csv.writer(respuesta, delimiter=';')
    escritor.writerow(['codigo', 'comunidad', 'fecha', 'tipo', 'categoria', 'descripcion', 'monto', 'estado',
                       'vence', 'fecha_pago', 'unidad', 'proveedor', 'documento', 'origen'])
    filas = 0
    for m in lista.select_related('importacion').order_by('fecha', 'id'):
        escritor.writerow([texto_seguro(v) if isinstance(v, str) else v for v in [
            m.codigo, m.comunidad.nombre, m.fecha.strftime('%d-%m-%Y'), m.get_tipo_display(), m.categoria.nombre,
            m.descripcion, m.monto, m.get_estado_display(), m.vence.strftime('%d-%m-%Y') if m.vence else '',
            m.fecha_pago.strftime('%d-%m-%Y') if m.fecha_pago else '', m.unidad.identificador if m.unidad else '',
            m.proveedor.nombre if m.proveedor else '', m.numero_documento,
            m.get_origen_display() + (f' ({m.importacion.get_fuente_display()})' if m.importacion_id else ''),
        ]])
        filas += 1
    registrar(request.user, f'Exportó {filas} movimiento(s) de {ctx["periodo"].etiqueta.lower()} a CSV',
              ctx['comunidad'])
    return respuesta


def guardar_movimiento(request, movimiento=None):
    usuario = request.user
    if request.method == 'POST':
        form = MovimientoForm(request.POST, instance=movimiento, usuario=usuario)
        if form.is_valid():
            exigir_comunidad(usuario, form.cleaned_data['comunidad'])
            nuevo = movimiento is None
            cambios = [form.fields[c].label for c in form.changed_data]
            with transaction.atomic():
                obj = form.save(commit=False)
                obj.fecha_pago = form.cleaned_data['fecha_pago']
                if nuevo:
                    obj.creado_por = usuario
                obj.save()
                if nuevo:
                    registrar(usuario, f'Registró el {obj.get_tipo_display().lower()} por ${obj.monto:,}'.replace(',', '.'),
                              movimiento=obj)
                elif cambios:
                    registrar(usuario, 'Editó: ' + ', '.join(cambios).lower(), movimiento=obj)
            messages.success(request, 'Movimiento registrado.' if nuevo else 'Movimiento actualizado.')
            if nuevo and request.POST.get('otro'):
                return redirect(f"{reverse('finanzas:crear')}?comunidad={obj.comunidad_id}&tipo={obj.tipo}")
            return redirect('finanzas:detalle', obj.pk)
    else:
        inicial = {'fecha': timezone.localdate()}
        if movimiento is None:
            comunidad = entero_o_none(request.GET.get('comunidad'))
            if comunidad:
                inicial['comunidad'] = comunidad
            if request.GET.get('tipo') in Tipo.values:
                inicial['tipo'] = request.GET['tipo']
        form = MovimientoForm(instance=movimiento, initial=inicial, usuario=usuario)
    categorias = {str(c.pk): c.tipo for c in form.fields['categoria'].queryset}
    return render(request, 'finanzas/movimiento_form.html', {
        'form': form, 'mov': movimiento, 'admin_section': 'finanzas', 'seccion': 'movimientos',
        'titulo': 'Editar movimiento' if movimiento else 'Registrar movimiento', 'categorias_tipo': categorias,
    })


@login_required
@permission_required('finanzas.add_movimiento', raise_exception=True)
def crear(request):
    return guardar_movimiento(request)


def movimiento_modificable(request, pk):
    if not request.user.has_perm('finanzas.change_movimiento'):
        raise PermissionDenied('No puedes modificar movimientos.')
    return get_object_or_404(movimientos_de(request.user), pk=pk)


@login_required
def editar(request, pk):
    mov = movimiento_modificable(request, pk)
    if mov.estado == E.ANULADO:
        messages.error(request, 'Un movimiento anulado no se puede editar.')
        return redirect('finanzas:detalle', mov.pk)
    return guardar_movimiento(request, mov)


@login_required
@permission_required('finanzas.view_movimiento', raise_exception=True)
def detalle(request, pk):
    mov = get_object_or_404(movimientos_de(request.user).select_related(
        'comunidad', 'categoria', 'unidad', 'proveedor', 'documento', 'importacion', 'creado_por'), pk=pk)
    return render(request, 'finanzas/movimiento_detalle.html', {
        'mov': mov, 'admin_section': 'finanzas', 'seccion': 'movimientos',
        'historial': mov.historial.select_related('usuario')[:30],
        'puede_modificar': request.user.has_perm('finanzas.change_movimiento'),
        'pago_form': PagoForm(initial={'fecha_pago': timezone.localdate()}), 'anular_form': AnularForm(),
    })


def volver(request, mov):
    destino = request.POST.get('volver', '')
    if destino.startswith('/gestion/finanzas/') and '//' not in destino:
        return redirect(destino)
    return redirect('finanzas:detalle', mov.pk)


@login_required
@require_POST
def pagar(request, pk):
    mov = movimiento_modificable(request, pk)
    if mov.estado != E.PENDIENTE:
        messages.error(request, 'Solo se marca como pagado un movimiento pendiente.')
        return volver(request, mov)
    form = PagoForm(request.POST)
    if form.is_valid():
        mov.estado, mov.fecha_pago = E.PAGADO, form.cleaned_data['fecha_pago']
        mov.save()
        verbo = 'cobrado' if mov.tipo == Tipo.INGRESO else 'pagado'
        registrar(request.user, f'Marcó como {verbo} el {mov.fecha_pago:%d-%m-%Y}', movimiento=mov)
        messages.success(request, f'{mov.codigo} marcado como {verbo}.')
    else:
        for error in form.errors.get('fecha_pago', []):
            messages.error(request, error)
    return volver(request, mov)


@login_required
@require_POST
def revertir_pago(request, pk):
    mov = movimiento_modificable(request, pk)
    if mov.estado != E.PAGADO:
        messages.error(request, 'Este movimiento no está pagado.')
    else:
        mov.estado, mov.fecha_pago = E.PENDIENTE, None
        mov.save()
        registrar(request.user, 'Revirtió el pago: vuelve a pendiente', movimiento=mov)
        messages.success(request, f'{mov.codigo} volvió a pendiente.')
    return volver(request, mov)


@login_required
@require_POST
def anular(request, pk):
    """Los movimientos no se borran: se anulan con motivo y dejan de sumar."""
    mov = movimiento_modificable(request, pk)
    form = AnularForm(request.POST)
    if mov.estado == E.ANULADO:
        messages.error(request, 'El movimiento ya está anulado.')
    elif form.is_valid():
        mov.estado, mov.motivo_anulacion = E.ANULADO, form.cleaned_data['motivo']
        mov.save()
        registrar(request.user, f'Anuló el movimiento: {mov.motivo_anulacion}', movimiento=mov)
        messages.success(request, f'{mov.codigo} anulado. Ya no suma en los totales.')
    else:
        messages.error(request, 'Indica el motivo de la anulación.')
    return redirect('finanzas:detalle', mov.pk)


@login_required
@permission_required('finanzas.view_registrofinanzas', raise_exception=True)
def bitacora(request):
    ctx = contexto(request, 'bitacora')
    # Los registros de un movimiento siguen su visibilidad (remuneraciones incluidas);
    # los generales (presupuesto, importaciones, exportaciones) la de su comunidad.
    generales = Q(movimiento__isnull=True, comunidad_id__in=ctx['ids_comunidades'])
    if es_global(request.user) and not ctx['comunidad']:
        generales |= Q(movimiento__isnull=True, comunidad__isnull=True)
    registros = RegistroFinanzas.objects.filter(generales | Q(movimiento__in=ctx['base'])).select_related(
        'usuario', 'comunidad', 'movimiento').distinct()
    page_obj = Paginator(registros, 40).get_page(request.GET.get('page'))
    ctx.update({'registros': page_obj.object_list, 'page_obj': page_obj})
    return render(request, 'finanzas/bitacora.html', ctx)
