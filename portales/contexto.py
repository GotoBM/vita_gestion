from .acceso import es_comite, permisos_de


def portal_comite(request):
    """Datos del menú del comité para páginas genéricas (p. ej. cambiar contraseña)."""
    if not request.path.startswith('/comite/') or not es_comite(request.user):
        return {}
    comunidades = list(request.user.perfil.comunidades.order_by('nombre'))
    if not comunidades:
        return {}
    elegida = request.GET.get('comunidad')
    comunidad = next((c for c in comunidades if str(c.pk) == elegida), comunidades[0])
    return {'comunidades': comunidades, 'comunidad': comunidad, 'permisos': permisos_de(comunidad),
            'qs': f'comunidad={comunidad.pk}'}
