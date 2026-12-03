from django.conf import settings
from django.core.checks import Warning, register


@register('security', deploy=True)
def mfa_en_produccion(app_configs, **kwargs):
    if not getattr(settings, 'VITA_MFA_OBLIGATORIO', False):
        return [Warning(
            'La verificación en dos pasos no es obligatoria para las cuentas privilegiadas.',
            hint='Define DJANGO_MFA_OBLIGATORIO=true (o deja DJANGO_DEBUG=false) antes de publicar.',
            id='accesos.W001')]
    return []
