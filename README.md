# Vita Gestión · Plataforma de administración de comunidades

Aplicación web Django para construir progresivamente la plataforma de gestión definida para Vita Gestión. Se reutiliza la base del prototipo anterior (catálogo institucional y CRUD de servicios/categorías) y se incorpora una nueva interfaz administrativa que seguirá el diseño acordado: sidebar clara, verde bosque, sage, marfil, terracota, tipografía editorial y navegación modular.

## Estado de desarrollo

- [x] Base Django 4.2 y SQLite para desarrollo.
- [x] Sitio institucional y catálogo de servicios existentes.
- [x] CRUD de servicios y categorías con permisos Django.
- [x] Primer dashboard administrativo, con indicadores de demostración.
- [x] Navegación visual para módulos.
- [ ] Modelos de negocio reales (comunidades, unidades, residentes, tareas, incidencias, mantenciones, etc.).
- [ ] Roles y permisos de Vita Gestión.
- [ ] Formularios y operaciones reales en módulos.
- [ ] Pruebas y despliegue.

**Importante:** los números, actividades y agenda del dashboard son datos ficticios de prototipo. No se conectan aún a modelos reales.

## Requisitos

- Python 3.11
- Django 4.2 (ver `requirements.txt`)

## Instalación en Windows

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Abre `http://127.0.0.1:8000/gestion/` para el panel administrativo. El inicio de sesión se realiza con una cuenta Django existente.

## Rutas

- `/` sitio institucional
- `/catalogo/` catálogo público de servicios
- `/gestion/` dashboard administrativo nuevo
- `/gestion/<modulo>/` pantallas temporales de módulos
- `/panel/servicios/` administración existente del catálogo
- `/admin/` administración Django

## Configuración de entorno

Copia `.env.example` y configura las variables antes de despliegues. La configuración actual lee directamente variables de entorno; no requiere un paquete adicional para `.env`.

## Pruebas

```powershell
python manage.py test servicios
```

## Próxima etapa

Sprint 1: revisar y estabilizar la base del proyecto, autentificación y permisos; luego crear la estructura modular de comunidades, unidades y residentes. Construiremos cada módulo sobre el mismo sistema visual.

## Sprint 2 – Comunidades

Se incorporó la aplicación `comunidades` con modelos de Comunidad y Unidad, migración inicial, administración Django, listado con búsqueda y filtro por estado, creación/edición, ficha de comunidad y alta de unidades. El indicador de comunidades del dashboard consulta ahora la base de datos; los demás indicadores se muestran como pendientes y ya no usan cifras ficticias.

### Aplicar migraciones y probar

```powershell
python manage.py migrate
python manage.py check
python manage.py test
```

El módulo requiere iniciar sesión. Para crear y editar comunidades o unidades, el usuario debe tener los permisos Django correspondientes; el superusuario los tiene automáticamente.

### Rutas
- `/gestion/comunidades/` – listado
- `/gestion/comunidades/nueva/` – crear
- `/gestion/comunidades/<id>/` – ficha y unidades
- `/gestion/comunidades/<id>/editar/` – editar
- `/gestion/comunidades/<id>/unidades/nueva/` – agregar unidad


## Módulo Residentes (incorporado)

El directorio permite registrar y editar personas, buscar por nombre/correo/teléfono/unidad, filtrar por comunidad y estado, y consultar una ficha con sus relaciones vigentes e históricas. Las personas se almacenan por separado de las unidades; una persona puede vincularse a varias unidades y cada unidad a varias personas. Los vínculos distinguen propietario/a, arrendatario/a y ocupante autorizado/a, con fechas de inicio y término.

Rutas: `/gestion/residentes/`, `/gestion/residentes/nuevo/` y ficha `/gestion/residentes/<id>/`.

## Preparar y ejecutar

En la carpeta que contiene `manage.py`, ejecutar:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py check
python manage.py test
python manage.py runserver
```

Usa únicamente datos ficticios durante desarrollo. El módulo aún requiere pruebas funcionales en un entorno con Django instalado antes de considerarlo listo para producción.

## Módulo Operaciones (incorporado)

Gestión de tareas por comunidad con vista **Lista** (filtros y paginación) y vista **Kanban** por estado. Cada tarea tiene título, comunidad, categoría, prioridad, responsable interno (usuario) o proveedor externo, fechas de inicio y límite, comentarios e historial de cambios.

- Estados: pendiente, en proceso, en revisión, completada y cancelada (la cancelación exige motivo).
- Indicadores: pendientes, en proceso, atrasadas (fecha límite vencida) y completadas.
- Si una tarea "requiere revisión", al completarla pasa a *En revisión* hasta que alguien con el permiso `operaciones.validar_tarea` valide el cierre.
- El responsable interno puede cambiar el estado y comentar su tarea aunque no tenga permiso de edición.
- El dashboard muestra las tareas abiertas, la actividad reciente y las próximas fechas límite.

Rutas: `/gestion/operaciones/`, `/gestion/operaciones/nueva/` y ficha `/gestion/operaciones/<id>/`.

Pendiente: adjuntos de archivos y vínculo con Incidencias, Mantenciones y Proveedores cuando existan esos módulos.

## Módulo Incidencias (incorporado)

Registro de problemas en las comunidades con ubicación, unidad relacionada, categoría (agua, electricidad, infraestructura, seguridad, aseo u otra), prioridad, quién reporta y responsable.

- Ciclo: reportada → en evaluación → asignada → en resolución → resuelta → cerrada; "no procede" exige justificación. El cierre definitivo lo hace quien tiene permiso de edición; el responsable asignado puede avanzar los demás estados.
- **Fotografías privadas** (antes, después y evidencia): JPG, PNG o WEBP, hasta 6 por carga y 5 MB cada una, con vista previa. Se valida el contenido real del archivo, no solo la extensión. Se guardan en `privado/` (fuera de `static` y `media`, ignorada por git) con nombres aleatorios y solo se entregan a usuarios con sesión. En producción, la ruta se cambia con la variable `DJANGO_PRIVATE_MEDIA_ROOT`.
- **Generar tarea**: crea una tarea de Operaciones con los datos precargados y vinculada a la incidencia (que pasa a "Asignada").
- Comentarios, historial de cambios e indicadores (abiertas, urgentes, en resolución, resueltas del mes). El dashboard muestra las incidencias abiertas y su actividad.

Rutas: `/gestion/incidencias/`, `/gestion/incidencias/nueva/` y ficha `/gestion/incidencias/<id>/`.

Pendiente: portal para que los residentes reporten y vean sus propias incidencias, categorías configurables y vínculo con Mantenciones y Proveedores.

## Módulo Mantenciones (incorporado)

Se organiza en **planes** (qué se mantiene, dónde y cada cuánto) y **mantenciones** (cada fecha concreta).

- Vistas **Lista** y **Calendario** mensual, con filtros por comunidad, categoría y estado.
- Categorías: ascensores, seguridad, electricidad, agua/climatización, espacios comunes y otra. Tipo preventiva o programada.
- Frecuencias: única, mensual, trimestral, semestral, anual o cada *N* meses (fin de mes respetado: 31-01 + 1 mes = 28-02).
- Estados: por confirmar, programada, en ejecución, en revisión, completada y cancelada. *Próxima* y *Vencida* se calculan según la fecha y los días de aviso del plan.
- **Generación con revisión administrativa:** las fechas futuras (hasta 90 días) se proponen solas en estado *Por confirmar*; nada se ejecuta ni se compromete con el proveedor hasta que alguien con el permiso `mantenciones.confirmar_mantencion` las confirma (y autoriza el presupuesto si el plan lo exige). Al completar una mantención se propone la siguiente.
- Registro de la intervención: fecha, técnico, costo y observaciones; fotos y **certificados PDF** privados (misma validación y almacenamiento que Incidencias). Quien no puede confirmar deja la ejecución *En revisión* para que un administrador la valide.
- Vínculos: se puede **programar una mantención desde una incidencia** y **generar tareas** de Operaciones desde una mantención.
- El dashboard muestra mantenciones próximas (30 días) y las suma a la actividad y la agenda.

Para proponer fechas automáticamente cada día (además del botón "Proponer próximas fechas"), programa este comando con el Programador de tareas de Windows o cron:

```powershell
.venv\Scripts\python.exe manage.py generar_mantenciones
```

Rutas: `/gestion/mantenciones/` (`?vista=calendario`), `/gestion/mantenciones/planes/nuevo/` y ficha `/gestion/mantenciones/<id>/`.

Pendiente: vínculo con el módulo Proveedores y categorías configurables.

## Módulo Proveedores (incorporado)

Directorio en tarjetas (filtros por servicio, comunidad y estado) y ficha con pestañas **General**, **Servicios y comunidades**, **Trabajos**, **Documentos** y **Evaluación**.

- Empresa o persona natural, con **RUT validado** (dígito verificador) y único; contacto, dirección, servicios y comunidades.
- **Categorías configurables** desde `/admin/` (se cargan 12 iniciales: ascensores, gasfitería, seguridad, etc.).
- **Documentos privados** (contratos, cotizaciones, certificados, tributarios) con fecha de vencimiento y aviso de *vencido* / *por vencer* (30 días).
- **Evaluación** de cumplimiento y calidad (1 a 5) con observaciones e historial; nota promedio en la tarjeta y la ficha.
- **Desactivar** exige motivo, conserva todo el historial, oculta al proveedor al asignar trabajos nuevos y bloquea su acceso al portal.
- Las tareas y mantenciones pueden asignarse a un **proveedor registrado** (o seguir usando un nombre libre).

### Portal del proveedor (`/portal/`)

Desde la ficha, la administración crea una cuenta para el proveedor (sin permisos de gestión). Al iniciar sesión, el proveedor:

- Ve **solo** sus tareas y mantenciones confirmadas (las fechas "por confirmar" no se muestran).
- Marca tareas en proceso o terminadas (si requieren revisión, quedan "En revisión"), y escribe mensajes a la administración.
- Inicia mantenciones, informa la ejecución (queda siempre "En revisión" para la administración) y sube fotos y certificados.
- No puede entrar al panel, al admin de Django, a residentes, a otras comunidades ni a trabajos de otros proveedores: `proveedores.middleware.PortalProveedorMiddleware` lo mantiene dentro del portal.

## Roles, permisos y aislamiento entre comunidades (incorporado)

Cuatro roles internos, definidos en `accesos/roles.py` y aplicados como grupos de Django (se sincronizan solos en cada `migrate`, o con `python manage.py sincronizar_roles`):

| Rol | Ve | Puede |
|---|---|---|
| Administrador general | Todas las comunidades | Todo, incluida la gestión de usuarios y la auditoría |
| Administrador de comunidad | Sus comunidades asignadas | Gestionar residentes, tareas, incidencias y mantenciones; confirmar y validar; evaluar proveedores |
| Personal administrativo | Sus comunidades asignadas | Registrar y editar; no confirma mantenciones ni valida cierres |
| Personal operativo | Solo lo que tiene asignado | Actualizar lo asignado y reportar incidencias |

- **Aislamiento (RNF-15):** todas las vistas pasan sus consultas por `accesos/alcance.py`. Un registro de otra comunidad responde *404* aunque se escriba su id en la URL, y los selectores de los formularios solo ofrecen las comunidades propias. Lo asignado a una persona (responsable o creador) siempre es visible para ella.
- Una cuenta **sin rol** solo ve lo que tiene asignado (por seguridad). El **superusuario** ve todo.
- **Configuración → Usuarios** (`/gestion/configuracion/usuarios/`): alta, edición, rol, comunidades, activar/desactivar y restablecer contraseña. Nadie puede cambiar su propio rol ni desactivarse; solo un superusuario edita a otro superusuario.
- **Auditoría** de cada cambio de cuentas (quién, a quién, qué, IP); no se puede editar ni borrar.
- El menú y los botones se ocultan según permisos, pero la validación real ocurre en el servidor.

Pendiente: portales de **Comité** y **Residente**, y **MFA** para cuentas privilegiadas (exigido por la especificación antes de producción).

## Inicio de sesión

Todo el sitio usa el login propio en `/login/`. El admin de Django (`/admin/`) sigue disponible para usuarios *staff*.
