from django.core.management.base import BaseCommand

from mantenciones.models import HORIZONTE_DIAS, PlanMantencion


class Command(BaseCommand):
    help = (
        f'Propone las próximas fechas de los planes de mantención activos (hasta {HORIZONTE_DIAS} días). '
        'Las fechas quedan "Por confirmar": un administrador debe revisarlas. '
        'Pensado para ejecutarse una vez al día con el Programador de tareas de Windows o cron.'
    )

    def handle(self, *args, **opciones):
        total = 0
        for plan in PlanMantencion.objects.filter(activo=True):
            creadas = plan.generar_proximas()
            total += len(creadas)
            for m in creadas:
                self.stdout.write(f'  {m.codigo} · {plan.nombre} · {m.fecha_programada:%d-%m-%Y}')
        self.stdout.write(self.style.SUCCESS(f'Fechas propuestas: {total}'))
