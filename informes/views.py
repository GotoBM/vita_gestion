from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accesos.alcance import comunidades_visibles, es_global, exigir_comunidad, ids_comunidades
from finanzas.servicio import periodo_de
from .envio import enviar, periodo_anterior
from .exportar import a_csv, a_xlsx
from .forms import InformeProgramadoForm
from .models import InformeProgramado, RegistroInforme
from .reportes import ETIQUETAS_FILTRO, INFORMES, Filtros, disponibles, informe_mensual, puede_ver

F = RegistroInforme.Formato


def registrar(usuario, informe, titulo, formato, filtros=None, comunidad=None, periodo=''):
    RegistroInforme.objects.create(
        usuario=usuario, informe=informe, titulo=titulo[:120], formato=formato,
        comunidad=comunidad if comunidad is not None else (filtros.comunidad if filtros else None),
        periodo=periodo or (filtros.periodo.valor if filtros else ''),
        filtros=filtros.descripcion() if filtros else '')


def contexto_base(request, seccion):
    return {'admin_section': 'informes', 'seccion': seccion,
            'comunidades': list(comunidades_visibles(request.user).order_by('nombre')),
            'mes_actual': f'{timezone.localdate():%Y-%m}'}


def informe_o_404(usuario, slug):
    informe = INFORMES.get(slug)
    if informe is None:
        raise Http404
    if not puede_ver(usuario, informe):
        raise PermissionDenied
    return informe


@login_required
@permission_required('informes.generar_informe', raise_exception=True)
def indice(request):
    ctx = contexto_base(request, 'indice')
    ctx['informes'] = disponibles(request.user)
    ctx['ultimo_mes'] = periodo_anterior()
    ctx['recientes'] = RegistroInforme.objects.filter(usuario=request.user).select_related('comunidad')[:6]
    return render(request, 'informes/indice.html', ctx)


@login_required
@permission_required('informes.generar_informe', raise_exception=True)
def reporte(request, slug):
    informe = informe_o_404(request.user, slug)
    filtros = Filtros.desde(request.GET, request.user)
    resultado = informe.construir(request.user, filtros)
    imprimir = request.GET.get('formato') == 'pdf'
    registrar(request.user, slug, informe.titulo, F.PDF if imprimir else F.PANTALLA, filtros)
    selectores = []
    for nombre in informe.filtros:
        opciones = resultado.opciones.get(nombre, [])
        actual = str(getattr(filtros, nombre) or '')
        selectores.append({'nombre': nombre, 'etiqueta': informe.etiquetas.get(nombre, ETIQUETAS_FILTRO[nombre]),
                           'opciones': [(str(v), n) for v, n in opciones], 'actual': actual})
    ctx = contexto_base(request, slug)
    ctx.update({
        'informe': informe, 'filtros': filtros, 'r': resultado, 'selectores': selectores,
        'filas': list(zip(resultado.filas, resultado.enlaces)),
        'query': filtros.query(), 'query_sin_periodo': filtros.query(sin_periodo=True),
        'periodo_anterior': filtros.periodo.anterior().valor, 'periodo_siguiente': filtros.periodo.siguiente().valor,
        'hay_filtros': any(s['actual'] for s in selectores),
    })
    return render(request, 'informes/imprimir_reporte.html' if imprimir else 'informes/reporte.html', ctx)


@login_required
@permission_required('informes.generar_informe', raise_exception=True)
def exportar(request, slug, formato):
    informe = informe_o_404(request.user, slug)
    filtros = Filtros.desde(request.GET, request.user)
    resultado = informe.construir(request.user, filtros)
    encabezado = [f'Vita Gestión · Informe {informe.titulo.lower()}', filtros.descripcion(),
                  f'Generado el {timezone.localtime():%d-%m-%Y %H:%M} por '
                  f'{request.user.get_full_name() or request.user.username}']
    if resultado.nota:
        encabezado.append(resultado.nota)
    nombre = f"informe_{slug}_{filtros.comunidad.pk if filtros.comunidad else 'todas'}_{filtros.periodo.valor}"
    if formato == 'csv':
        respuesta = HttpResponse(a_csv(resultado.columnas, resultado.filas, encabezado),
                                 content_type='text/csv; charset=utf-8')
        respuesta['Content-Disposition'] = f'attachment; filename="{nombre}.csv"'
        registrar(request.user, slug, informe.titulo, F.CSV, filtros)
    elif formato == 'xlsx':
        respuesta = HttpResponse(
            a_xlsx(resultado.columnas, resultado.filas, informe.titulo, encabezado),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        respuesta['Content-Disposition'] = f'attachment; filename="{nombre}.xlsx"'
        registrar(request.user, slug, informe.titulo, F.EXCEL, filtros)
    else:
        raise Http404
    return respuesta


@login_required
@permission_required('informes.generar_informe', raise_exception=True)
def mensual(request):
    usuario = request.user
    ctx = contexto_base(request, 'mensual')
    comunidades = ctx['comunidades']
    comunidad_id = request.GET.get('comunidad')
    comunidad = next((c for c in comunidades if str(c.pk) == comunidad_id), None)
    if comunidad is None and len(comunidades) == 1:
        comunidad = comunidades[0]
    valor = request.GET.get('periodo', '')
    periodo = periodo_de(valor) if len(valor) == 7 else periodo_anterior()
    observaciones = (request.GET.get('observaciones') or '').strip()[:1500]
    ctx.update({'comunidad': comunidad, 'periodo': periodo, 'observaciones': observaciones,
                'periodo_anterior': periodo.anterior().valor, 'periodo_siguiente': periodo.siguiente().valor})
    if comunidad is None:
        return render(request, 'informes/mensual.html', ctx)
    imprimir = request.GET.get('formato') == 'pdf'
    ctx.update(informe_mensual(usuario, comunidad, periodo, observaciones))
    registrar(usuario, 'mensual', 'Informe mensual de comunidad', F.PDF if imprimir else F.PANTALLA,
              comunidad=comunidad, periodo=periodo.valor)
    return render(request, 'informes/imprimir_mensual.html' if imprimir else 'informes/mensual.html', ctx)


# ---------------------------------------------------------------------------
# Programados e historial
# ---------------------------------------------------------------------------
def programados_de(usuario):
    consulta = InformeProgramado.objects.select_related('comunidad', 'creado_por').prefetch_related('destinatarios')
    return consulta if es_global(usuario) else consulta.filter(comunidad__in=ids_comunidades(usuario))


@login_required
@permission_required('informes.view_informeprogramado', raise_exception=True)
def programados(request):
    ctx = contexto_base(request, 'programados')
    ctx['programados'] = programados_de(request.user)
    ctx['proximo'] = periodo_anterior()
    return render(request, 'informes/programados.html', ctx)


def guardar_programado(request, programado=None):
    if request.method == 'POST':
        form = InformeProgramadoForm(request.POST, instance=programado, usuario=request.user)
        if form.is_valid():
            exigir_comunidad(request.user, form.cleaned_data['comunidad'])
            nuevo = form.save(commit=False)
            if not nuevo.pk:
                nuevo.creado_por = request.user
            nuevo.save()
            form.save_m2m()
            messages.success(request, f'«{nuevo.nombre}» quedó {"activo" if nuevo.activo else "pausado"}: '
                                      f'se envía el día {nuevo.dia} de cada mes.')
            return redirect('informes:programados')
    else:
        form = InformeProgramadoForm(instance=programado, usuario=request.user)
    ctx = contexto_base(request, 'programados')
    ctx.update({'form': form, 'programado': programado})
    return render(request, 'informes/programado_form.html', ctx)


@login_required
@permission_required('informes.add_informeprogramado', raise_exception=True)
def programar(request):
    return guardar_programado(request)


@login_required
@permission_required('informes.change_informeprogramado', raise_exception=True)
def editar_programado(request, pk):
    return guardar_programado(request, get_object_or_404(programados_de(request.user), pk=pk))


@login_required
@permission_required('informes.change_informeprogramado', raise_exception=True)
@require_POST
def enviar_ahora(request, pk):
    programado = get_object_or_404(programados_de(request.user), pk=pk)
    periodo = periodo_anterior()
    enviados = enviar(programado, periodo)
    messages.success(request, f'Informe de {periodo.etiqueta.lower()} enviado a {enviados} '
                              f'destinatario{"s" if enviados != 1 else ""}. {programado.ultimo_resultado}.')
    return redirect('informes:programados')


@login_required
@permission_required('informes.view_registroinforme', raise_exception=True)
def historial(request):
    usuario = request.user
    registros = RegistroInforme.objects.select_related('usuario', 'comunidad', 'programado')
    if not es_global(usuario):
        registros = registros.filter(Q(usuario=usuario) | Q(comunidad__in=ids_comunidades(usuario)))
    formato = request.GET.get('formato', '')
    if formato in F.values:
        registros = registros.filter(formato=formato)
    ctx = contexto_base(request, 'historial')
    ctx.update({'pagina': Paginator(registros, 30).get_page(request.GET.get('page')), 'formatos': F.choices,
                'formato': formato})
    return render(request, 'informes/historial.html', ctx)
