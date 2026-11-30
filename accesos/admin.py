from django.contrib import admin

from .models import PerfilUsuario, RegistroAuditoria


@admin.register(PerfilUsuario)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'rol', 'cargo')
    list_filter = ('rol', 'comunidades')
    filter_horizontal = ('comunidades',)
    search_fields = ('usuario__username', 'usuario__first_name', 'usuario__last_name')


@admin.register(RegistroAuditoria)
class AuditoriaAdmin(admin.ModelAdmin):
    list_display = ('creado', 'actor', 'afectado', 'accion', 'ip')
    readonly_fields = ('creado', 'actor', 'afectado', 'accion', 'ip')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False  # la auditoría no se edita ni se borra desde la aplicación
