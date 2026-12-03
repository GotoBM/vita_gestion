
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from datetime import date

from accesos.alcance import comunidades_de, ids_comunidades, es_global, limitar_unidades, residentes_de
from proveedores.forms import AccesoPortalForm
from .forms import ResidenteForm, RelacionUnidadForm
from .models import Residente, RelacionUnidad
from comunidades.models import Comunidad


def relaciones_de(usuario, residente):
    return relaciones_visibles(usuario).filter(residente=residente)


def relaciones_visibles(usuario):
    relaciones = RelacionUnidad.objects.all()
    if not es_global(usuario):
        relaciones = relaciones.filter(unidad__comunidad__pk__in=ids_comunidades(usuario))
    return relaciones


@login_required
def lista(request):
    qs = residentes_de(request.user).prefetch_related(
        Prefetch('relaciones', queryset=relaciones_visibles(request.user).select_related('unidad__comunidad'))
    )

    q = request.GET.get('q', '').strip()
    comunidad_id = request.GET.get('comunidad', '')
    estado = request.GET.get('estado', '')

    if q:
        qs = qs.filter(
            Q(nombres__icontains=q)
            | Q(apellidos__icontains=q)
            | Q(correo__icontains=q)
            | Q(telefono__icontains=q)
            | Q(relaciones__unidad__identificador__icontains=q)
        ).distinct()

    if comunidad_id.isdigit():
        qs = qs.filter(
            relaciones__unidad__comunidad_id=int(comunidad_id)
        ).distinct()

    if estado in ('activo', 'inactivo'):
        qs = qs.filter(estado=estado)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'residentes/lista.html',
        {
            'residentes': page_obj,
            'page_obj': page_obj,
            'q': q,
            'comunidad_id': comunidad_id,
            'estado': estado,
            'comunidades': comunidades_de(request.user).filter(estado='activa'),
            'total': paginator.count,
            'admin_section': 'residentes',
        }
    )


@login_required
@permission_required('residentes.add_residente', raise_exception=True)
def crear(request):
    form = ResidenteForm(request.POST or None)

    if form.is_valid():
        residente = form.save()

        messages.success(
            request,
            'Residente registrado. Ahora puedes asociarlo a una o más unidades.'
        )

        return redirect('residentes:detalle', pk=residente.pk)

    return render(
        request,
        'residentes/form.html',
        {
            'form': form,
            'titulo': 'Nuevo residente',
            'admin_section': 'residentes',
        }
    )


@login_required
def detalle(request, pk):
    residente = get_object_or_404(
        residentes_de(request.user).prefetch_related(
            'relaciones__unidad__comunidad'
        ),
        pk=pk
    )

    relaciones = relaciones_de(request.user, residente).select_related(
        'unidad__comunidad'
    ).all()

    return render(
        request,
        'residentes/detalle.html',
        {
            'residente': residente,
            'relaciones': relaciones,
            'fecha_hoy': date.today(),
            'admin_section': 'residentes',
            'acceso_form': AccesoPortalForm(initial={'usuario': residente.correo}),
        }
    )


@login_required
@permission_required('residentes.change_residente', raise_exception=True)
def editar(request, pk):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)

    form = ResidenteForm(
        request.POST or None,
        instance=residente
    )

    if form.is_valid():
        form.save()
        messages.success(
            request,
            'Información del residente actualizada.'
        )
        return redirect('residentes:detalle', pk=pk)

    return render(
        request,
        'residentes/form.html',
        {
            'form': form,
            'titulo': 'Editar residente',
            'admin_section': 'residentes',
        }
    )


@login_required
@permission_required('residentes.add_relacionunidad', raise_exception=True)
def agregar_relacion(request, pk):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)

    form = limitar_unidades(RelacionUnidadForm(
        request.POST or None,
        residente=residente
    ), request.user)

    if form.is_valid():
        try:
            with transaction.atomic():
                relacion = form.save(commit=False)
                relacion.residente = residente
                relacion.save()

            messages.success(
                request,
                'Relación con la unidad registrada.'
            )
            return redirect('residentes:detalle', pk=pk)

        except IntegrityError:
            form.add_error(
                'unidad',
                'Ya existe una relación vigente de este tipo para esa unidad.'
            )

    return render(
        request,
        'residentes/relacion_form.html',
        {
            'form': form,
            'residente': residente,
            'admin_section': 'residentes',
        }
    )


@login_required
@permission_required('residentes.change_relacionunidad', raise_exception=True)
def editar_relacion(request, pk, relacion_id):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)

    relacion = get_object_or_404(
        relaciones_de(request.user, residente),
        pk=relacion_id
    )

    form = limitar_unidades(RelacionUnidadForm(
        request.POST or None,
        instance=relacion,
        residente=residente
    ), request.user)

    if form.is_valid():
        try:
            with transaction.atomic():
                form.save()

            messages.success(
                request,
                'Historial de relación actualizado.'
            )
            return redirect('residentes:detalle', pk=pk)

        except IntegrityError:
            form.add_error(
                'unidad',
                'Ya existe una relación vigente de este tipo para esa unidad.'
            )

    return render(
        request,
        'residentes/relacion_form.html',
        {
            'form': form,
            'residente': residente,
            'admin_section': 'residentes',
        }
    )


@login_required
@permission_required('residentes.change_relacionunidad', raise_exception=True)
@require_POST
def finalizar_relacion(request, pk, relacion_id):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)

    relacion = get_object_or_404(
        relaciones_de(request.user, residente),
        pk=relacion_id
    )

    if not relacion.vigente:
        messages.warning(
            request,
            'Esta relación ya tiene una fecha de término.'
        )
        return redirect('residentes:detalle', pk=pk)

    fecha_termino = parse_date(
        request.POST.get('fecha_termino', '')
    )

    if not fecha_termino:
        messages.error(
            request,
            'Debes indicar una fecha de término válida.'
        )
        return redirect('residentes:detalle', pk=pk)

    if fecha_termino < relacion.fecha_inicio:
        messages.error(
            request,
            'La fecha de término no puede ser anterior al inicio de la relación.'
        )
        return redirect('residentes:detalle', pk=pk)

    relacion.fecha_termino = fecha_termino
    relacion.save(update_fields=['fecha_termino'])

    messages.success(
        request,
        'La relación fue finalizada y se conservó en el historial.'
    )

    return redirect('residentes:detalle', pk=pk)


@login_required
@permission_required('residentes.delete_relacionunidad', raise_exception=True)
@require_POST
def eliminar_relacion(request, pk, relacion_id):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)

    relacion = get_object_or_404(
        relaciones_de(request.user, residente),
        pk=relacion_id
    )

    relacion.delete()

    messages.success(
        request,
        'La relación fue eliminada definitivamente.'
    )

    return redirect('residentes:detalle', pk=pk)
