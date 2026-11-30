
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accesos.alcance import comunidades_de
from .forms import ComunidadForm, UnidadForm
from .models import Comunidad, Unidad


@login_required
def lista(request):
    comunidades = comunidades_de(request.user).annotate(
        unidades_registradas=Count(
            'unidades',
            filter=Q(unidades__activa=True),
            distinct=True
        )
    )

    q = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', '').strip()

    if q:
        comunidades = comunidades.filter(
            Q(nombre__icontains=q)
            | Q(comuna__icontains=q)
            | Q(direccion__icontains=q)
        )

    if estado in ('activa', 'inactiva'):
        comunidades = comunidades.filter(estado=estado)

    comunidades = comunidades.order_by('nombre')

    paginator = Paginator(comunidades, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'comunidades/lista.html',
        {
            'comunidades': page_obj,
            'page_obj': page_obj,
            'q': q,
            'estado': estado,
            'total': paginator.count,
            'admin_section': 'comunidades',
        }
    )


@login_required
@permission_required('comunidades.add_comunidad', raise_exception=True)
def crear(request):
    form = ComunidadForm(request.POST or None)

    if form.is_valid():
        comunidad = form.save()
        messages.success(request, 'Comunidad creada correctamente.')
        return redirect('comunidades:detalle', pk=comunidad.pk)

    return render(
        request,
        'comunidades/form.html',
        {
            'form': form,
            'titulo': 'Nueva comunidad',
            'admin_section': 'comunidades',
        }
    )


@login_required
def detalle(request, pk):
    comunidad = get_object_or_404(
        comunidades_de(request.user).prefetch_related('unidades'),
        pk=pk
    )

    unidades = comunidad.unidades.all()

    unidades_activas = unidades.filter(activa=True).count()
    unidades_inactivas = unidades.filter(activa=False).count()

    return render(
        request,
        'comunidades/detalle.html',
        {
            'comunidad': comunidad,
            'unidades': unidades,
            'unidades_activas': unidades_activas,
            'unidades_inactivas': unidades_inactivas,
            'admin_section': 'comunidades',
        }
    )


@login_required
@permission_required('comunidades.change_comunidad', raise_exception=True)
def editar(request, pk):
    comunidad = get_object_or_404(comunidades_de(request.user), pk=pk)
    form = ComunidadForm(request.POST or None, instance=comunidad)

    if form.is_valid():
        form.save()
        messages.success(request, 'Cambios guardados correctamente.')
        return redirect('comunidades:detalle', pk=pk)

    return render(
        request,
        'comunidades/form.html',
        {
            'form': form,
            'titulo': 'Editar comunidad',
            'comunidad': comunidad,
            'admin_section': 'comunidades',
        }
    )


@login_required
@permission_required('comunidades.add_unidad', raise_exception=True)
def crear_unidad(request, pk):
    comunidad = get_object_or_404(comunidades_de(request.user), pk=pk)

    form = UnidadForm(
        request.POST or None,
        comunidad=comunidad
    )

    if form.is_valid():
        unidad = form.save(commit=False)
        unidad.comunidad = comunidad

        try:
            with transaction.atomic():
                unidad.save()

            messages.success(
                request,
                'Unidad agregada correctamente.'
            )
            return redirect('comunidades:detalle', pk=pk)

        except IntegrityError:
            form.add_error(
                'identificador',
                'Ya existe una unidad con ese identificador y torre.'
            )

    return render(
        request,
        'comunidades/unidad_form.html',
        {
            'form': form,
            'comunidad': comunidad,
            'titulo': 'Agregar unidad',
            'admin_section': 'comunidades',
        }
    )


@login_required
@permission_required('comunidades.change_unidad', raise_exception=True)
def editar_unidad(request, pk, unidad_pk):
    comunidad = get_object_or_404(comunidades_de(request.user), pk=pk)

    unidad = get_object_or_404(
        Unidad,
        pk=unidad_pk,
        comunidad=comunidad
    )

    form = UnidadForm(
        request.POST or None,
        instance=unidad,
        comunidad=comunidad
    )

    if form.is_valid():
        try:
            with transaction.atomic():
                form.save()

            messages.success(
                request,
                'Unidad actualizada correctamente.'
            )
            return redirect('comunidades:detalle', pk=pk)

        except IntegrityError:
            form.add_error(
                'identificador',
                'Ya existe una unidad con ese identificador y torre.'
            )

    return render(
        request,
        'comunidades/unidad_form.html',
        {
            'form': form,
            'comunidad': comunidad,
            'unidad': unidad,
            'titulo': 'Editar unidad',
            'admin_section': 'comunidades',
        }
    )


@login_required
@permission_required('comunidades.change_unidad', raise_exception=True)
@require_POST
def cambiar_estado_unidad(request, pk, unidad_pk):
    comunidad = get_object_or_404(comunidades_de(request.user), pk=pk)

    unidad = get_object_or_404(
        Unidad,
        pk=unidad_pk,
        comunidad=comunidad
    )

    unidad.activa = not unidad.activa
    unidad.save(update_fields=['activa'])

    if unidad.activa:
        messages.success(
            request,
            f'La unidad {unidad.identificador} fue reactivada.'
        )
    else:
        messages.success(
            request,
            f'La unidad {unidad.identificador} fue desactivada.'
        )

    return redirect('comunidades:detalle', pk=pk)
