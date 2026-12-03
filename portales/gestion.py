"""Lo que la administración configura de los portales: cuentas de residentes y permisos del comité."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accesos import roles
from accesos.alcance import comunidades_de, exigir_comunidad, residentes_de
from accesos.models import PerfilUsuario
from proveedores.forms import AccesoPortalForm
from .acceso import permisos_de, relaciones_vigentes
from .forms import PermisoComiteForm


def ir_a(residente):
    return redirect('residentes:detalle', pk=residente.pk)


@login_required
@permission_required('residentes.change_residente', raise_exception=True)
@require_POST
def crear_acceso_residente(request, pk):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)
    if residente.usuario_id:
        messages.error(request, 'Este residente ya tiene acceso al portal.')
        return ir_a(residente)
    if residente.estado != residente.Estado.ACTIVO:
        messages.error(request, 'Reactiva al residente antes de darle acceso.')
        return ir_a(residente)
    if not relaciones_vigentes(residente).exists():
        messages.error(request, 'El residente no tiene una relación vigente con una unidad activa.')
        return ir_a(residente)
    form = AccesoPortalForm(request.POST)
    if not form.is_valid():
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
        return ir_a(residente)
    with transaction.atomic():
        # Cuenta sin rol ni permisos de gestión: solo entra a /mi-comunidad/ (PortalesMiddleware).
        usuario = get_user_model().objects.create_user(
            username=form.cleaned_data['usuario'], password=form.cleaned_data['clave'], email=residente.correo,
            first_name=residente.nombres[:150], last_name=residente.apellidos[:150], is_staff=False)
        residente.usuario = usuario
        residente.save(update_fields=['usuario', 'actualizado'])
    messages.success(request, f'Acceso creado. Entrega al residente su usuario "{usuario.username}" y la '
                              'contraseña por un canal seguro; podrá cambiarla desde su portal.')
    return ir_a(residente)


@login_required
@permission_required('residentes.change_residente', raise_exception=True)
@require_POST
def quitar_acceso_residente(request, pk):
    residente = get_object_or_404(residentes_de(request.user), pk=pk)
    if residente.usuario_id:
        usuario = residente.usuario
        usuario.is_active = False  # se desactiva (no se borra) para conservar la trazabilidad
        usuario.save(update_fields=['is_active'])
        residente.usuario = None
        residente.save(update_fields=['usuario', 'actualizado'])
        messages.success(request, 'Acceso al portal desactivado.')
    return ir_a(residente)


@login_required
@permission_required('comunidades.change_comunidad', raise_exception=True)
def comite(request):
    comunidades = list(comunidades_de(request.user).order_by('nombre'))
    if request.method == 'POST':
        comunidad = get_object_or_404(comunidades_de(request.user), pk=request.POST.get('comunidad'))
        exigir_comunidad(request.user, comunidad)
        permisos = permisos_de(comunidad)
        form = PermisoComiteForm(request.POST, instance=permisos, prefix=f'c{comunidad.pk}')
        if form.is_valid():
            guardado = form.save(commit=False)
            guardado.actualizado_por = request.user
            guardado.save()
            messages.success(request, f'Permisos del comité de {comunidad.nombre} actualizados.')
        return redirect('portales:comite')
    miembros = {}
    for perfil in PerfilUsuario.objects.filter(rol=roles.COMITE, usuario__is_active=True).select_related(
            'usuario').prefetch_related('comunidades'):
        for c in perfil.comunidades.all():
            miembros.setdefault(c.pk, []).append(perfil.usuario)
    filas = [{'comunidad': c, 'form': PermisoComiteForm(instance=permisos_de(c), prefix=f'c{c.pk}'),
              'miembros': miembros.get(c.pk, [])} for c in comunidades]
    return render(request, 'portales/gestion_comite.html', {
        'filas': filas, 'admin_section': 'configuracion', 'seccion': 'comite'})
