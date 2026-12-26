# Historial de Cambios (changeLog) — comercial-kit

## [1.3.0] - 2026-12-25

### 1. Intención
Que un servicio pueda usar la marca Agora completa, con pantallas y administrador iguales, claros y accesibles.

### 2. Estado Actual
- `COMERCIAL_KIT_MARCA = "agora"` activa el tema. Sin ese ajuste todo se ve igual que en `v1.2.0`.
- Tokens del brandbook v0.1.0, tema claro y oscuro, fuentes propias, logo, iconos y favicon.
- Base de página con barra lateral desde 1024 px y menú plegado en pantallas menores.
- Componentes: botón, campo, tarjeta, tabla, aviso, vacío, paginación, confirmación, estado, estimado y sin dato. Se ven en `/_componentes` (solo en desarrollo).
- Administrador con los mismos colores y el mismo selector de tema.

### 3. Estado Deseado
Que cada servicio suba la versión y active la marca en su `settings.py`. No hay migraciones; para volver atrás basta quitar el ajuste o fijar `v1.2.0`.

### 4. Cambios que un servicio debe revisar
- Quien no active la marca no tiene que hacer nada.
- Con la marca activa, una plantilla `admin/base_site.html` propia del servicio gana a la del kit: hay que quitarla.
- Una marca desconocida se avisa con `comercial_kit.E001` en `manage.py check`.

### 5. Iteraciones Realizadas
Revisión en 320, 390, 820 y 1440 px, claro y oscuro, con teclado, zoom de 200 %, escala de grises y sin JavaScript.

### 6. Evidencia de Verificación
Pruebas de contraste, de archivos de marca y de pantallas en la CI del PR; axe sin faltas serias ni críticas.

## [1.2.0] - 2026-12-25

### 1. Intención
Que `/v1/salud` diga la verdad sobre las fuentes sin mostrar errores internos, y que `/v1/diagnostico` pida identidad.

### 2. Estado Actual
- `/v1/salud` responde `{estado, bd, version, hora}`. `degradado` (una fuente no responde) da 200; `caido` (sin base de datos), 503. El error queda solo en el log.
- `/v1/diagnostico` pide token de lectura y agrega `fuentes` y `avisos_abiertos`. Oculta los parámetros cuya clave contenga `token`, `clave`, `secreto` o `password`, y toda referencia `op://`.
- `comercial_kit.salud.consultar_fuentes({nombre: url})` pide todas las fuentes a la vez, con 2 segundos como máximo en total.
- El estado de las fuentes se guarda 60 segundos y lo refresca una sola petición.

### 3. Estado Deseado
Que cada servicio declare sus fuentes en `HEALTH_CHECK_SOURCES_FN` (función o ruta en texto) con el formato `{nombre: {estado, ms, ultima_ok, motivo}}`. Para volver atrás basta fijar `v1.1.0`; no hay migraciones.

### 4. Cambios que un servicio debe revisar
- **Cambian los campos de `/v1/salud`:** `status` pasa a `estado`, `db` a `bd` y `timestamp` a `hora`. Ya no trae `servicio` ni `fuentes`.
- **`/v1/diagnostico` sin identidad responde 401.** Revisa los monitores que lo lean.
- La caché es la `default` de Django, que en memoria es de cada proceso. Con varios procesos, indica una compartida en `HEALTH_CHECK_CACHE`.

### 5. Iteraciones Realizadas
Pruebas con fuentes y base de datos simuladas.

### 6. Evidencia de Verificación
Pruebas y cobertura en la CI del PR; `makemigrations --check` sin cambios.

## [1.1.0] - 2026-12-25

### 1. Intención
Avisos sin duplicados, con cierre y motivo, y envío real al canal de notificaciones. Agrega el logo y los iconos de Agora.

### 2. Estado Actual
- `Aviso.registrar`, `Aviso.cerrar` y `Aviso.resolver`, con una sola fila sin cerrar por problema.
- `HubAlertasAdapter.enviar_critico` publica con el contrato v=1 y devuelve `True` solo si el canal lo acepta (2xx).
- 1Password Connect: dirección por defecto con nombre de host y caché de 15 minutos.
- Logo e iconos de Agora v0.1.0 en `static/comercial_kit/svg/agora/`. Ninguna plantilla los usa todavía.

### 3. Estado Deseado
Que cada servicio suba la versión en su propio `pyproject.toml`. La migración `0002` solo agrega columnas; para volver atrás basta fijar `v1.0.0`.

### 4. Cambios que un servicio debe revisar
- **`Aviso.save()` ya no envía nada.** El servicio llama a `enviar_critico` cuando corresponde.
- El envío necesita los parámetros `alertas.url` y `alertas.token_ref` (referencia `op://`). Sin ellos no envía y devuelve `False`.
- La acción «cerrar» del administrador guarda quién cerró y un motivo fijo.
- Los avisos abiertos anteriores se reconocen por origen, código y objeto, y reciben su huella al registrarse de nuevo.

### 5. Iteraciones Realizadas
Pruebas con un servidor HTTP falso local; ninguna llama al canal real.

### 6. Evidencia de Verificación
Pruebas y cobertura en la CI del PR; `makemigrations --check` sin cambios.

## [1.0.0] - 2026-11-03

### 1. Intención
Implementar la versión inicial `v1.0.0` de `comercial-kit` que establece el estándar común K1–K7 para los servicios comerciales de Navarino (Precios y Promociones), cumpliendo con la épica #279.

### 2. Estado Actual
Paquete Django reusable implementado, probado y validado con 36 pruebas automatizadas en verde y cobertura del 94% sobre todo el código.

### 3. Estado Deseado
Disponer del tag `v1.0.0` instalable desde git por el servicio Precios (`PK2 / G1`) y Promociones (`PK1`), permitiendo arrancar servicios con solo 4 variables de entorno.

### 4. Problemas Encontrados y Soluciones
- Contención en content-negotiation de DRF para errores RFC 9457: resuelta con `ProblemJsonRenderer` desacoplado y configuración correcta de `EXCEPTION_HANDLER`.
- Template override de Django Admin: resuelto priorizando `comercial_kit` antes de `django.contrib.admin` en `INSTALLED_APPS`.
- Aislamiento no bloqueante de avisos críticos: implementado en `Aviso.save()` con captura de excepciones para garantizar que ningún fallo de red en el hub bloquee operaciones.

### 5. Iteraciones Realizadas
- Creación de estructura inicial de repo con `repo-orden`.
- Módulos K1 a K7 desarrollados con tipado y documentación.
- Suite de pruebas completa (`tests/test_k*.py`, `test_op_connect.py`, `test_admin.py`, `test_example_project.py`).
- Verificación con `coverage run -m pytest`.

### 6. Evidencia de Verificación
- 36 tests unitarios pasando al 100%.
- Cobertura global de 94%.
- `kit_check_env` validado con entorno de 4 variables.
