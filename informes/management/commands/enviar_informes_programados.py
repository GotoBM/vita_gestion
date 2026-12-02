from django.core.management.base import BaseCommand

from informes.envio import enviar_pendientes


class Command(BaseCommand):
    help = 'Envía por correo el informe mensual (del mes anterior) a los informes programados cuyo día ya llegó.'

    def handle(self, *args, **options):
        enviados = enviar_pendientes()
        self.stdout.write(self.style.SUCCESS(f'Informes enviados: {enviados}'))
