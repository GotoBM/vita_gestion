from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from comunidades.models import Comunidad
from . import mfa, roles
from .forms import ClaveForm, DatosUsuarioForm, NuevoUsuarioForm
from .models import CodigoRespaldo, FactorTOTP, PerfilUsuario, RegistroAuditoria

Usuario = get_user_model()
PERMISO = 'accesos.gestionar_usuarios'


def auditar(request, afectado, accion):
    RegistroAuditoria.objects.create(actor=request.user, afectado=afectado, accion=accion[:250],
                                     ip=request.META.get('REMOTE_ADDR'))


def equipo_interno():
    # Las cuentas de los portales de proveedores y residentes se administran desde sus fichas.
    return Usuario.objects.filter(proveedor__isnull=True, residente__isnull=True)


def puede_editar(actor, objetivo):
    """Solo un superusuario modifica a otro superusuario."""
    return actor.is_superuser or not objetivo.is_superuser


def descripcion_cambios(antes, despues):
    cambios = []
    if antes['rol'] != despues['rol']:
        cambios.append(f"rol {antes['rol'] or '—'} → {despues['rol']}")
    if antes['comunidades'] != despues['comunidades']:
        cambios.append('comunidades: ' + (', '.join(sorted(despues['comunidades'])) or 'ninguna'))
    return '; '.join(cambios)


@login_required
@permission_required(PERMISO, raise_exception=True)
def usuarios(request):
    q = request.GET.get('q', '').strip()
    rol = request.GET.get('rol', '')
    comunidad_id = request.GET.get('comunidad', '')
    estado = request.GET.get('estado', 'activos')

    lista = equipo_interno().select_related('perfil', 'factor_mfa').prefetch_related('perfil__comunidades').order_by(
        '-is_active', 'first_name', 'username')
    if q:
        lista = lista.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                             | Q(email__icontains=q))
    if rol == 'sin_rol':
        lista = lista.filter(perfil__isnull=True, is_superuser=False)
    elif rol in roles.ROLES:
        lista = lista.filter(perfil__rol=rol)
    if comunidad_id.isdigit():
        lista = lista.filter(perfil__comunidades__id=int(comunidad_id))
    if estado == 'activos':
        lista = lista.filter(is_active=True)
    elif estado == 'inactivos':
        lista = lista.filter(is_active=False)

    page_obj = Paginator(lista.distinct(), 20).get_page(request.GET.get('page'))
    return render(request, 'accesos/usuarios.html', {
        'usuarios': page_obj, 'page_obj': page_obj, 'total': page_obj.paginator.count,
        'q': q, 'rol': rol, 'comunidad_id': comunidad_id, 'estado': estado,
        'roles': roles.ROLES, 'roles_choices': roles.CHOICES, 'comunidades': Comunidad.objects.order_by('nombre'),
        'sin_rol': equipo_interno().filter(is_active=True, is_superuser=False, perfil__isnull=True).count(),
        'admin_section': 'configuracion',
    })


@login_required
@permission_required(PERMISO, raise_exception=True)
def crear(request):
    form = NuevoUsuarioForm(request.POST or None)
    if form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            usuario = Usuario.objects.create_user(
                username=d['username'], password=d['clave'], first_name=d['first_name'],
                last_name=d['last_name'], email=d['email'], is_staff=False)
            perfil = PerfilUsuario.objects.create(usuario=usuario, rol=d['rol'], cargo=d['cargo'])
            perfil.comunidades.set(d['comunidades'])
            auditar(request, usuario, f"Creó el usuario con rol {perfil.get_rol_display()}"
                    + (f" en {', '.join(c.nombre for c in d['comunidades'])}" if d['comunidades'] else ''))
        messages.success(request, f'Usuario {usuario.username} creado. Entrégale la contraseña por un canal seguro.')
        return redirect('accesos:editar', pk=usuario.pk)
    return render(request, 'accesos/usuario_form.html', {
        'form': form, 'titulo': 'Nuevo usuario', 'roles': roles.ROLES, 'admin_section': 'configuracion'})


@login_required
@permission_required(PERMISO, raise_exception=True)
def editar(request, pk):
    usuario = get_object_or_404(equipo_interno().select_related('perfil'), pk=pk)
    if not puede_editar(request.user, usuario):
        raise PermissionDenied
    perfil = getattr(usuario, 'perfil', None)  # None si aún no tiene rol
    es_uno_mismo = usuario.pk == request.user.pk
    inicial = {
        'first_name': usuario.first_name, 'last_name': usuario.last_name, 'email': usuario.email,
        'cargo': perfil.cargo if perfil else '', 'rol': perfil.rol if perfil else None,
        'comunidades': perfil.comunidades.all() if perfil else [],
    }
    form = DatosUsuarioForm(request.POST or None, initial=inicial)
    if es_uno_mismo:
        # Nadie puede cambiarse su propio rol ni sus comunidades (evita quedarse sin acceso o subirse permisos).
        form.fields['rol'].disabled = True
        form.fields['comunidades'].disabled = True
        if not perfil:
            form.fields['rol'].required = False
    if form.is_valid():
        d = form.cleaned_data
        antes = {'rol': perfil.get_rol_display() if perfil else None,
                 'comunidades': {c.nombre for c in perfil.comunidades.all()} if perfil else set()}
        with transaction.atomic():
            usuario.first_name, usuario.last_name, usuario.email = d['first_name'], d['last_name'], d['email']
            usuario.save(update_fields=['first_name', 'last_name', 'email'])
            if not es_uno_mismo:
                perfil = perfil or PerfilUsuario(usuario=usuario)
                perfil.rol, perfil.cargo = d['rol'], d['cargo']
                perfil.save()
                perfil.comunidades.set(d['comunidades'])
            elif perfil:
                perfil.cargo = d['cargo']
                perfil.save(update_fields=['cargo', 'actualizado'])
            despues = {'rol': perfil.get_rol_display() if perfil else None,
                       'comunidades': {c.nombre for c in perfil.comunidades.all()} if perfil else set()}
            cambios = descripcion_cambios(antes, despues)
            auditar(request, usuario, 'Editó el usuario' + (f': {cambios}' if cambios else ' (datos de contacto)'))
        messages.success(request, 'Usuario actualizado.')
        return redirect('accesos:editar', pk=pk)
    return render(request, 'accesos/usuario_form.html', {
        'form': form, 'usuario_obj': usuario, 'perfil': perfil, 'es_uno_mismo': es_uno_mismo,
        'mfa_exigida': mfa.debe_configurar(usuario),
        'titulo': usuario.get_full_name() or usuario.username, 'roles': roles.ROLES,
        'clave_form': ClaveForm(usuario=usuario),
        'auditoria': RegistroAuditoria.objects.filter(afectado=usuario).select_related('actor')[:15],
        'admin_section': 'configuracion',
    })


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def cambiar_activo(request, pk):
    usuario = get_object_or_404(equipo_interno(), pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, 'No puedes desactivar tu propia cuenta.')
        return redirect('accesos:editar', pk=pk)
    if not puede_editar(request.user, usuario):
        raise PermissionDenied
    usuario.is_active = not usuario.is_active
    usuario.save(update_fields=['is_active'])
    auditar(request, usuario, 'Activó la cuenta' if usuario.is_active else 'Desactivó la cuenta')
    messages.success(request, 'Cuenta activada.' if usuario.is_active else 'Cuenta desactivada: ya no puede iniciar sesión.')
    return redirect('accesos:editar', pk=pk)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def restablecer_clave(request, pk):
    usuario = get_object_or_404(equipo_interno(), pk=pk)
    if not puede_editar(request.user, usuario):
        raise PermissionDenied
    form = ClaveForm(request.POST, usuario=usuario)
    if form.is_valid():
        usuario.set_password(form.cleaned_data['clave'])
        usuario.save(update_fields=['password'])
        if usuario.pk == request.user.pk:
            update_session_auth_hash(request, usuario)  # no cerrar la propia sesión
        auditar(request, usuario, 'Restableció la contraseña')
        messages.success(request, 'Contraseña restablecida. Las sesiones abiertas de esta persona se cerraron.')
    else:
        for errores in form.errors.values():
            for error in errores:
                messages.error(request, error)
    return redirect('accesos:editar', pk=pk)


@login_required
@permission_required(PERMISO, raise_exception=True)
@require_POST
def restablecer_mfa(request, pk):
    """Para quien perdió su teléfono: borra su app vinculada y sus códigos; deberá activarla de nuevo."""
    usuario = get_object_or_404(equipo_interno(), pk=pk)
    if not puede_editar(request.user, usuario):
        raise PermissionDenied
    with transaction.atomic():
        borrados, _ = FactorTOTP.objects.filter(usuario=usuario).delete()
        CodigoRespaldo.objects.filter(usuario=usuario).delete()
    if borrados:
        auditar(request, usuario, 'Restableció la verificación en dos pasos')
        messages.success(request, 'Verificación en dos pasos restablecida. Al entrar, la persona deberá vincular '
                                  'su aplicación otra vez.')
    return redirect('accesos:editar', pk=pk)


@login_required
@permission_required('accesos.view_registroauditoria', raise_exception=True)
def auditoria(request):
    registros = RegistroAuditoria.objects.select_related('actor', 'afectado')
    page_obj = Paginator(registros, 30).get_page(request.GET.get('page'))
    return render(request, 'accesos/auditoria.html', {
        'registros': page_obj, 'page_obj': page_obj, 'admin_section': 'configuracion'})


@login_required
def roles_info(request):
    """Tabla de qué puede hacer cada rol (visible para todo el equipo)."""
    return render(request, 'accesos/roles.html', {'roles': roles.ROLES, 'admin_section': 'configuracion'})
