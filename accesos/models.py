from django.conf import settings
from django.contrib.auth.models import Group
from django.db import models

from comunidades.models import Comunidad
from . import roles


class PerfilUsuario(models.Model):
    """Rol y comunidades asignadas a una persona del equipo interno."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='perfil')
    rol = models.CharField('Rol', max_length=20, choices=roles.CHOICES)
    comunidades = models.ManyToManyField(
        Comunidad, verbose_name='Comunidades asignadas', blank=True, related_name='equipo',
        help_text='El administrador general ve todas; los demás roles solo las asignadas.')
    cargo = models.CharField('Cargo', max_length=100, blank=True)
    telefono = models.CharField('Teléfono', max_length=30, blank=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Perfil de usuario'
        verbose_name_plural = 'Perfiles de usuario'
        permissions = [('gestionar_usuarios', 'Puede crear y administrar usuarios, roles y comunidades asignadas')]

    def __str__(self):
        return f'{self.usuario} · {self.get_rol_display()}'

    @property
    def es_global(self):
        return roles.ROLES.get(self.rol, {}).get('global', False)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.aplicar_grupo()

    def aplicar_grupo(self):
        """Deja al usuario en el grupo de su rol y fuera de los demás grupos de rol."""
        grupos_rol = Group.objects.filter(name__startswith='Rol: ')
        self.usuario.groups.remove(*grupos_rol)
        grupo, _ = Group.objects.get_or_create(name=roles.nombre_grupo(self.rol))
        self.usuario.groups.add(grupo)


class RegistroAuditoria(models.Model):
    """Cambios sobre cuentas y accesos (quién hizo qué a quién)."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    afectado = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='auditoria_recibida')
    accion = models.CharField(max_length=250)
    ip = models.GenericIPAddressField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Registro de auditoría'
        verbose_name_plural = 'Auditoría de accesos'

    def __str__(self):
        return self.accion


class FactorTOTP(models.Model):
    """Aplicación de autenticación vinculada a la cuenta (verificación en dos pasos)."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='factor_mfa')
    secreto_cifrado = models.CharField(max_length=200)
    confirmado_en = models.DateTimeField(auto_now_add=True)
    ultimo_paso = models.BigIntegerField(default=0, help_text='Último intervalo de 30 s usado; evita reutilizar un código.')
    ultimo_uso = models.DateTimeField(null=True, blank=True)
    intentos_fallidos = models.PositiveSmallIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Verificación en dos pasos'
        verbose_name_plural = 'Verificaciones en dos pasos'

    def __str__(self):
        return f'MFA de {self.usuario}'

    @property
    def secreto(self):
        from .mfa import descifrar
        return descifrar(self.secreto_cifrado)


class CodigoRespaldo(models.Model):
    """Código de un solo uso para entrar sin el teléfono. Se guarda solo su huella."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='codigos_mfa')
    huella = models.CharField(max_length=64, db_index=True)
    usado_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Código de respaldo'
        verbose_name_plural = 'Códigos de respaldo'
