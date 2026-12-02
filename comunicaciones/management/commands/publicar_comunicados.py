from django.core.management.base import BaseCommand

from comunicaciones.envio import publicar_programados


class Command(BaseCommand):
    help = 'Publica (y envía por correo) los comunicados programados cuya fecha ya llegó.'

    def handle(self, *args, **options):
        publicados = publicar_programados()
        self.stdout.write(self.style.SUCCESS(f'Comunicados publicados: {publicados}'))
