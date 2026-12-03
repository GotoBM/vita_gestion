from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AccesosConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accesos'
    verbose_name = 'Usuarios y accesos'

    def ready(self):
        from . import checks  # noqa: F401  (registra la revisión de MFA para --deploy)
        from .roles import sincronizar_grupos
        # Después de cada migrate existen todos los permisos: se recalculan los grupos de rol.
        post_migrate.connect(sincronizar_grupos, sender=self, dispatch_uid='accesos_sincronizar_grupos')
