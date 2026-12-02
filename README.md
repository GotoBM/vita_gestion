# Vita Gestión · Plataforma de administración de comunidades

Aplicación web en Django para administrar condominios y comunidades: residentes, tareas, incidencias, mantenciones, proveedores y documentos, con roles y aislamiento de datos entre comunidades. Incluye un sitio institucional con catálogo de servicios y un portal separado para proveedores externos.

Proyecto Integrado · Analista Programador, INACAP (2026).

## Funcionalidades

| Módulo | Qué hace |
|---|---|
| **Comunidades y unidades** | Registro de comunidades y sus unidades, con búsqueda y filtros. |
| **Residentes** | Directorio de personas vinculadas a una o varias unidades como propietario/a, arrendatario/a u ocupante, con fechas de inicio y término. |
| **Operaciones** | Tareas con vista Lista y Kanban, prioridades, responsables, comentarios, historial y validación de cierre. |
| **Incidencias** | Ciclo completo desde el reporte hasta el cierre, con fotos privadas y generación de tareas a partir de la incidencia. |
| **Mantenciones** | Planes recurrentes (mensual, anual, cada *N* meses), calendario mensual, fechas propuestas que un administrador confirma, y registro de la ejecución con certificados. |
| **Proveedores** | Directorio con RUT validado, documentos con vencimiento, evaluación de 1 a 5 y portal propio para el proveedor. |
| **Documentos** | Biblioteca por comunidad con versiones, flujo de aprobación para documentos legales, financieros y comunicaciones, y alertas de vencimiento. |
| **Usuarios y roles** | Cuatro roles, asignación de comunidades, activación y desactivación de cuentas, y auditoría de los cambios. |
| **Dashboard** | Indicadores reales, actividad reciente y agenda con vencimientos de tareas, mantenciones y documentos. |

## Aspectos técnicos destacados

- **Aislamiento entre comunidades.** Todas las consultas pasan por `accesos/alcance.py`. Un registro de otra comunidad responde *404* aunque se escriba su id en la URL.
- **Permisos en el servidor.** Cada vista valida los permisos de Django en el servidor. El menú y los botones solo se ocultan como ayuda visual.
- **Archivos privados.** Fotos, certificados y documentos se guardan fuera de `static` y `media`, con nombres aleatorios. Solo se entregan mediante vistas que exigen sesión y alcance.
- **Validación del contenido real de los archivos.** Se revisan los *magic bytes*, no solo la extensión. Los DOCX y XLSX se abren para verificar su estructura y se rechazan si traen macros.
- **Portal aislado para proveedores.** Un middleware mantiene a la cuenta del proveedor dentro de `/portal/`. El proveedor solo ve sus trabajos confirmados.
- **Pruebas automatizadas.** 182 tests cubren flujos, permisos, alcance por comunidad y validación de archivos.

## Roles

| Rol | Ve | Puede |
|---|---|---|
| Administrador general | Todas las comunidades | Todo, incluida la gestión de usuarios y la auditoría |
| Administrador de comunidad | Sus comunidades asignadas | Gestionar residentes, tareas, incidencias, mantenciones y documentos. También confirma, valida, aprueba y evalúa proveedores |
| Personal administrativo | Sus comunidades asignadas | Registrar y editar. No confirma mantenciones, no valida cierres y no aprueba documentos |
| Personal operativo | Solo lo que tiene asignado | Actualizar lo asignado y reportar incidencias |

Los roles se definen en `accesos/roles.py` como grupos de Django. Se sincronizan en cada `migrate`, o a mano con `python manage.py sincronizar_roles`. Una cuenta sin rol solo ve lo que tiene asignado.

## Tecnologías

- Python 3.11 y Django 5.2 LTS
- SQLite en desarrollo
- Plantillas de Django con HTML, CSS propio y JavaScript sin frameworks
- Bootstrap Icons

## Instalación (Windows)

En la carpeta que contiene `manage.py`:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py cargar_datos
python manage.py createsuperuser
python manage.py runserver
```

Abre `http://127.0.0.1:8000/login/` e ingresa con el superusuario. El panel está en `/gestion/` y el admin de Django en `/admin/`.

### Variables de entorno

Copia `.env.example` como referencia. La aplicación lee estas variables directamente del entorno:

| Variable | Uso |
|---|---|
| `DJANGO_SECRET_KEY` | Clave secreta. Es obligatoria fuera de desarrollo |
| `DJANGO_DEBUG` | `true` o `false` |
| `DJANGO_ALLOWED_HOSTS` | Dominios permitidos, separados por coma |
| `DJANGO_PRIVATE_MEDIA_ROOT` | Carpeta de archivos privados. Por defecto es `privado/` |

### Tareas programadas

Para que las próximas mantenciones se propongan solas cada día, programa este comando con el Programador de tareas de Windows o con cron:

```powershell
.venv\Scripts\python.exe manage.py generar_mantenciones
```

## Pruebas

```powershell
python manage.py check
python manage.py test
```

## Rutas principales

| Ruta | Pantalla |
|---|---|
| `/` y `/catalogo/` | Sitio institucional y catálogo de servicios |
| `/login/` | Inicio de sesión |
| `/gestion/` | Dashboard |
| `/gestion/comunidades/` | Comunidades y unidades |
| `/gestion/residentes/` | Residentes |
| `/gestion/operaciones/` | Tareas (`?vista=kanban`) |
| `/gestion/incidencias/` | Incidencias |
| `/gestion/mantenciones/` | Mantenciones (`?vista=calendario`) |
| `/gestion/proveedores/` | Proveedores |
| `/gestion/documentos/` | Biblioteca documental |
| `/gestion/configuracion/usuarios/` | Usuarios, roles y auditoría |
| `/portal/` | Portal del proveedor |

## Detalle por módulo

### Operaciones
- Estados: pendiente, en proceso, en revisión, completada y cancelada. Cancelar exige un motivo.
- Si una tarea requiere revisión, al completarla queda *En revisión* hasta que alguien con el permiso `operaciones.validar_tarea` valide el cierre.
- El responsable puede cambiar el estado de su tarea y comentarla aunque no tenga permiso de edición.

### Incidencias
- Ciclo: reportada → en evaluación → asignada → en resolución → resuelta → cerrada. "No procede" exige justificación.
- Fotografías de antes, después y evidencia en JPG, PNG o WEBP, de hasta 5 MB cada una.
- Desde una incidencia se puede generar una tarea o programar una mantención, con los datos precargados.

### Mantenciones
- Se organizan en **planes** (qué se mantiene, dónde y cada cuánto) y **mantenciones** (cada fecha concreta).
- Las fechas de los próximos 90 días se proponen en estado *Por confirmar*. Nada se compromete con el proveedor hasta que alguien con el permiso `mantenciones.confirmar_mantencion` las confirma.
- Al completar una mantención se propone la siguiente. Los fines de mes se respetan: 31-01 más un mes da 28-02.

### Proveedores
- La ficha tiene las pestañas General, Servicios y comunidades, Trabajos, Documentos y Evaluación.
- Desactivar un proveedor exige un motivo. Su historial se conserva, pero ya no se le pueden asignar trabajos nuevos ni puede entrar al portal.
- Desde el portal, el proveedor ve solo sus trabajos confirmados. Puede informar avances y subir fotos y certificados, y lo que informa queda en revisión para la administración.

### Documentos
- Se aceptan PDF, DOCX, XLSX, JPG y PNG, hasta 10 archivos de 10 MB por carga. Cada documento tiene un código `DOC-0001`.
- Hay una biblioteca general para todas las comunidades y carpetas por comunidad, con categorías, etiquetas y filtros.
- Cada cambio de archivo crea una versión nueva, y cualquier versión anterior se puede restaurar.
- Los documentos legales, financieros y de comunicaciones quedan *pendientes* hasta que un administrador los aprueba o los rechaza con un motivo.
- Si un documento tiene fecha de vencimiento, aparece como *por vencer* o *vencido* en la biblioteca y en el dashboard.
- Los documentos no se borran: se archivan y conservan su historial.

## Estado y próximos pasos

Completado: los módulos de la tabla de funcionalidades, el sistema de roles y el aislamiento entre comunidades.

Pendiente según la especificación:
- Comunicaciones y Finanzas
- Informes
- Portales de Comité y de Residente
- MFA para cuentas privilegiadas, exigido antes de pasar a producción
- Despliegue en producción

Todos los datos de desarrollo son ficticios.
