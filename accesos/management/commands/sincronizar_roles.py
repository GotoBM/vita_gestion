from django.core.management.base import BaseCommand

from accesos.models import PerfilUsuario
from accesos.roles import ROLES, nombre_grupo, sincronizar_grupos


class Command(BaseCommand):
    help = 'Recalcula los permisos de cada rol (accesos/roles.py) y reasigna los grupos de todos los perfiles.'

    def handle(self, *args, **opciones):
        sincronizar_grupos()
        for perfil in PerfilUsuario.objects.select_related('usuario'):
            perfil.aplicar_grupo()
        for rol in ROLES:
            self.stdout.write(f'  {nombre_grupo(rol)}')
        self.stdout.write(self.style.SUCCESS('Roles sincronizados.'))
