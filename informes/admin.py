from django.contrib import admin

from .models import InformeProgramado, RegistroInforme


@admin.register(InformeProgramado)
class InformeProgramadoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'comunidad', 'dia', 'activo', 'ultimo_periodo', 'ultimo_envio')
    list_filter = ('activo', 'comunidad')
    filter_horizontal = ('destinatarios',)


@admin.register(RegistroInforme)
class RegistroInformeAdmin(admin.ModelAdmin):
    list_display = ('creado', 'usuario', 'titulo', 'formato', 'comunidad', 'periodo')
    list_filter = ('formato', 'informe')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
