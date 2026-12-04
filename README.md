# Vita Gestión · Plataforma de administración de comunidades

Aplicación web en Django para administrar condominios y comunidades: residentes, tareas, incidencias, mantenciones, proveedores, documentos y comunicados, con roles y aislamiento de datos entre comunidades. Incluye un sitio institucional con catálogo de servicios y portales separados para proveedores externos, residentes y el comité de administración.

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
| **Comunicaciones** | Comunicados por portal y correo, con aprobación de los importantes, urgentes y masivos, publicación programada y registro de cada envío. |
| **Finanzas** | Ingresos y egresos por comunidad, cuentas por pagar y cobrar, gastos comunes y morosidad por unidad, presupuesto anual contra lo real, importación CSV desde ComunidadFeliz o Swappi y exportación. |
| **Informes** | Informes por módulo y resumen general con filtros, informe mensual de comunidad, impresión a PDF, exportación a Excel y CSV, envío mensual programado por correo e historial de cada generación. |
| **Portal de residentes** | Comunicados que le corresponden, documentos publicados para residentes, mantenciones próximas, reporte de problemas con fotos y seguimiento de sus propias incidencias, y sus datos de contacto. |
| **Portal del comité** | Comunicados, documentos, estado de incidencias y mantenciones e informe mensual de su comunidad, solo en las secciones que la administración habilita. |
| **Usuarios y roles** | Cinco roles, asignación de comunidades, activación y desactivación de cuentas, verificación en dos pasos y auditoría de los cambios. |
| **Dashboard** | Indicadores reales, actividad reciente y agenda con vencimientos de tareas, mantenciones, documentos y comunicados programados. |

## Aspectos técnicos destacados

- **Aislamiento entre comunidades.** Todas las consultas pasan por `accesos/alcance.py`. Un registro de otra comunidad responde *404* aunque se escriba su id en la URL.
- **Permisos en el servidor.** Cada vista valida los permisos de Django en el servidor. El menú y los botones solo se ocultan como ayuda visual.
- **Verificación en dos pasos (MFA).** Códigos TOTP de una aplicación de autenticación, que se vincula escaneando un QR generado en el servidor, y códigos de respaldo. Es obligatoria para las cuentas privilegiadas y opcional para el resto del equipo.
- **Archivos privados.** Fotos, certificados y documentos se guardan fuera de `static` y `media`, con nombres aleatorios. Solo se entregan mediante vistas que exigen sesión y alcance.
- **Validación del contenido real de los archivos.** Se revisan los *magic bytes*, no solo la extensión. Los DOCX y XLSX se abren para verificar su estructura y se rechazan si traen macros.
- **Correos sin exponer datos personales.** Cada residente recibe un correo individual, nunca una lista compartida. La publicación programada no se duplica aunque se ejecute dos veces.
- **Portal aislado para proveedores.** Un middleware mantiene a la cuenta del proveedor dentro de `/portal/`. El proveedor solo ve sus trabajos confirmados. Lo mismo hace otro middleware con residentes (`/mi-comunidad/`) y comité (`/comite/`).
- **Pruebas automatizadas.** 288 tests cubren flujos, permisos, alcance por comunidad y validación de archivos.

## Roles

| Rol | Ve | Puede |
|---|---|---|
| Administrador general | Todas las comunidades | Todo, incluida la gestión de usuarios, la auditoría y las remuneraciones |
| Administrador de comunidad | Sus comunidades asignadas | Gestionar residentes, tareas, incidencias, mantenciones, documentos, comunicados y finanzas (incluidos presupuesto, importación y exportación) e informes, incluidos los envíos programados. También confirma, valida, aprueba y evalúa proveedores |
| Personal administrativo | Sus comunidades asignadas | Registrar, editar y redactar comunicados, registrar movimientos financieros y generar informes. No confirma mantenciones, no valida cierres y no aprueba documentos ni comunicados importantes |
| Personal operativo | Solo lo que tiene asignado | Actualizar lo asignado y reportar incidencias |
| Comité de administración | Su comunidad, en el portal `/comite/` | Consultar las secciones que la administración habilita. Sin datos personales de residentes ni remuneraciones, y sin permisos de gestión |

Los roles se definen en `accesos/roles.py` como grupos de Django. Se sincronizan en cada `migrate`, o a mano con `python manage.py sincronizar_roles`. Una cuenta sin rol solo ve lo que tiene asignado.

## Tecnologías

- Python 3.11 y Django 5.2 LTS
- SQLite en desarrollo
- Plantillas de Django con HTML, CSS propio y JavaScript sin frameworks
- Bootstrap Icons
- segno (códigos QR para la verificación en dos pasos)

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
| `DJANGO_MFA_OBLIGATORIO` | `true` exige la verificación en dos pasos a las cuentas privilegiadas. Por defecto es `true` cuando `DJANGO_DEBUG=false` y `false` en desarrollo |
| `DJANGO_EMAIL_BACKEND` y `DJANGO_EMAIL_*` | Servidor de correo para los comunicados. Por defecto los correos se muestran en la consola en vez de enviarse (ver `.env.example`) |

### Tareas programadas

Programa estos comandos con el Programador de tareas de Windows o con cron:

```powershell
.venv\Scripts\python.exe manage.py generar_mantenciones
.venv\Scripts\python.exe manage.py publicar_comunicados
.venv\Scripts\python.exe manage.py enviar_informes_programados
```

- `generar_mantenciones`: propone las próximas mantenciones. Basta una vez al día.
- `publicar_comunicados`: publica y envía los comunicados programados cuya hora ya llegó. Conviene cada 5 a 15 minutos. Si no está programado, se publican igual la próxima vez que alguien abre el panel o la lista de comunicados.
- `enviar_informes_programados`: envía por correo el informe mensual del mes anterior a los informes programados cuyo día ya llegó. Basta una vez al día; si un día no corre, se pone al día en la siguiente ejecución.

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
| `/gestion/comunicaciones/` | Comunicados (`?vista=lista` para el listado cronológico) |
| `/gestion/finanzas/` | Finanzas: resumen, movimientos, por pagar y cobrar, gastos comunes, presupuesto e importación |
| `/gestion/informes/` | Informes por módulo, informe mensual (`mensual/`), programados e historial |
| `/gestion/configuracion/usuarios/` | Usuarios, roles y auditoría |
| `/portal/` | Portal del proveedor |
| `/mi-comunidad/` | Portal de residentes |
| `/comite/` | Portal del comité |
| `/gestion/portales/comite/` | Secciones habilitadas para el comité de cada comunidad |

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

### Comunicaciones
- Tipos: comunicado general, mantención, urgente, reunión o actividad y convivencia. Vistas en tarjetas y en listado cronológico.
- Destinatarios: una o varias comunidades, y dentro de ellas todos los residentes, solo propietarios, arrendatarios y ocupantes, o unidades específicas. Solo cuentan los residentes activos con una relación vigente y unidades activas.
- Estados: borrador, pendiente de aprobación, programado, publicado, archivado y cancelado. Todo comunicado nace como borrador; en la ficha se ve a cuántos residentes llegará antes de enviarlo.
- Requieren aprobación los de prioridad importante o urgente, los de tipo urgente y los que van a más de una comunidad. Quien tiene el permiso `comunicaciones.aprobar_comunicado` los publica directamente y queda registrada su aprobación.
- Canales: portal de residentes y correo electrónico. El correo registra por residente si se envió, si falló (con el error) o si no tiene correo. Los envíos con error se pueden reintentar. La entrega y la lectura no se registran porque el correo no las informa.
- Hasta 5 adjuntos y 10 MB en total, con la misma validación que Documentos. Viajan en el correo.
- Editar un comunicado pendiente o programado lo devuelve a borrador. Uno publicado ya no se edita: se archiva.
- Un comunicado para varias comunidades lo ve el equipo de cada una, pero solo lo modifica quien tiene acceso a todas. Cada equipo ve solo los envíos de sus propios residentes.

### Finanzas
- Movimientos de ingreso y egreso en pesos chilenos, con categoría, vencimiento, unidad, proveedor y el documento de respaldo de la biblioteca. Estados: pendiente, pagado o cobrado, y anulado (con motivo; no se borran).
- Resumen por mes o por año: ingresos, egresos, resultado, lo efectivamente cobrado y pagado, totales por categoría y presupuesto versus real.
- Por pagar y cobrar con los vencidos y sus días de atraso. Gastos comunes del período por unidad, porcentaje de recaudación y morosidad acumulada.
- Presupuesto anual por categoría. En la vista mensual se compara contra un doceavo y se alerta cuando un egreso supera el 100 % o un ingreso queda bajo el 90 %.
- Importación de CSV exportados de ComunidadFeliz, Swappi o una planilla propia (plantilla descargable). Se valida el archivo completo antes de guardar, se informan los errores por fila y las filas ya importadas se omiten. No se asume ninguna API externa.
- Las remuneraciones requieren el permiso `finanzas.ver_remuneraciones`: sin él no aparecen en listados, totales, exportaciones ni bitácora.
- Toda acción queda en la bitácora del módulo, incluidas las exportaciones. El dashboard solo muestra la cantidad de vencidos, sin montos.

### Informes
- Informes de resumen general, operativo (tareas), incidencias, mantenciones, proveedores y finanzas. Se filtran por comunidad, mes o año, y según el informe por categoría, estado, prioridad, tipo y responsable.
- Cada informe muestra indicadores (cumplimiento de plazos, tiempo medio de resolución, costo ejecutado, nota de proveedores, resultado financiero), desgloses y el detalle con enlace a cada registro.
- Informe mensual de comunidad: resumen ejecutivo, actividad administrativa, incidencias, mantenciones, tareas, proveedores con trabajos en el mes, resumen financiero, comunicados, observaciones escritas al generarlo y acciones pendientes.
- Todo sale de las mismas consultas filtradas por comunidad, y cada sección aparece solo si el rol tiene permiso sobre su módulo. Las remuneraciones no aparecen sin su permiso específico.
- PDF desde una vista de impresión (Imprimir → Guardar como PDF), Excel (.xlsx generado sin dependencias) y CSV con punto y coma. Los textos que parecen fórmulas se neutralizan para evitar inyección en planillas, también en la exportación de Finanzas.
- Informes programados: el informe mensual llega por correo el día elegido. Cada destinatario lo recibe con sus propios permisos, y antes de cada envío se revisa que siga activo, con permiso, con acceso a la comunidad y con correo registrado.
- Cada generación, impresión, exportación y envío queda en el historial del módulo.

### Portales de residentes y comité
- El acceso del residente se crea desde su ficha (usuario y contraseña que la administración entrega por un canal seguro). Exige un residente activo con una relación vigente. Quitar el acceso desactiva la cuenta sin borrarla.
- El residente ve solo los comunicados que le habrían llegado por correo, los documentos vigentes con visibilidad para residentes de sus comunidades y solo sus propias incidencias, con su avance. Puede reportar un problema de su unidad con hasta 3 fotos, cambiar su contraseña y actualizar su correo y teléfono.
- El residente puede dejar de recibir correos; los comunicados urgentes le llegan igual y el envío omitido queda registrado.
- Las cuentas del comité se crean en Usuarios con el rol *Comité de administración* y su comunidad. En `/gestion/portales/comite/` se elige qué ve cada comité: comunicados, documentos, incidencias, mantenciones, informe mensual y, desactivado por defecto, el resumen financiero.
- Los informes del comité usan los mismos cálculos del módulo Informes, sin responsables, sin la unidad de quien reportó y sin costos si Finanzas no está habilitado. Cada consulta queda en el historial de Informes.

### Verificación en dos pasos
- Funciona con Google Authenticator, Microsoft Authenticator, Authy u otra aplicación TOTP (RFC 6238, códigos de 6 dígitos cada 30 segundos). Se activa en *Seguridad de la cuenta*, desde el nombre de usuario en la barra superior (`/cuenta/seguridad/`), escaneando el código QR o ingresando la clave a mano. El QR se genera en el servidor con `segno`, así que el secreto no pasa por servicios externos.
- Es obligatoria para superusuarios, cuentas con acceso al admin de Django, administradores generales y de comunidad, y quien gestiona usuarios. Si una de estas cuentas aún no la tiene, al entrar solo puede activarla o salir. Las cuentas que la activan voluntariamente también la usan siempre.
- Un middleware exige el código antes de cualquier otra ruta, incluido `/admin/`. Al verificar se renueva el identificador de sesión.
- Al activarla se entregan 10 códigos de respaldo de un solo uso, que se muestran una sola vez y se guardan como HMAC. El secreto TOTP se guarda cifrado con una clave derivada de `SECRET_KEY`. Si se rota la clave, la anterior debe quedar en `SECRET_KEY_FALLBACKS`.
- Un código ya usado no se acepta otra vez. Tras 5 intentos fallidos se bloquea 15 minutos y se cierra la sesión.
- Generar nuevos códigos de respaldo o desactivarla pide un código actual. Las cuentas privilegiadas no pueden desactivarla. Si alguien pierde el teléfono, quien gestiona usuarios la restablece desde la ficha y la persona la vincula otra vez al entrar.
- Activar, desactivar, restablecer, usar un código de respaldo y los bloqueos quedan en la auditoría de accesos. `python manage.py check --deploy` advierte si no es obligatoria.

## Estado y próximos pasos

Completado: los módulos de la tabla de funcionalidades, el sistema de roles, el aislamiento entre comunidades y la verificación en dos pasos.

Pendiente según la especificación:
- Despliegue en producción

Todos los datos de desarrollo son ficticios.
