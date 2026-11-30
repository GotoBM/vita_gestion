from django.contrib import admin
from .models import Comunidad, Unidad

class UnidadInline(admin.TabularInline):
    model = Unidad
    extra = 0

@admin.register(Comunidad)
class ComunidadAdmin(admin.ModelAdmin):
    list_display = ('nombre','comuna','cantidad_unidades','estado')
    list_filter = ('estado','tipo','region')
    search_fields = ('nombre','comuna','direccion')
    inlines = [UnidadInline]

admin.site.register(Unidad)
