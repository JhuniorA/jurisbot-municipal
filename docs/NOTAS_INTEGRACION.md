# Notas de integración – Mejora "Portal Web Municipal"

Mejora **aditiva**: no se tocó `db.py`, `init_db.py`, `services/*`, tablas SQLite, cuotas, caché con `corpus_version`, hilos, OCR, ni los paneles `/analista` y `/admin`.

## Cómo aplicarla
Descomprime `jurisbot_portal_mejora.zip` **encima** de la carpeta del proyecto (respeta rutas) y reinicia con `iniciar.bat`. No requiere `init_db.py` ni dependencias nuevas.

## Archivos
| Archivo | Cambio |
|---|---|
| `app.py` | Modificado (ver abajo) |
| `templates/index.html` | **Nuevo**: portada institucional (entrada `/`) |
| `templates/base.html` | Reescrito: cabecera/menú/pie institucional, modales de privacidad, términos y acceso |
| `templates/ciudadano.html` | Modificado: indicador de contexto activo + reanudación de acción pendiente |
| `static/css/portal.css` | **Nuevo**: variables institucionales, tarjetas, vigencia, chat, `@media print` |
| `templates/login.html` | Una línea menos: se quitó su `<script>` de Bootstrap (ahora lo carga `base.html`; cargarlo dos veces rompe los modales) |

`templates/invitado.html` ya no se usa (la consulta de invitado vive en la portada); puedes borrarlo.

## Cambios en `app.py`
- `/` renderiza `index.html` (ya no redirige a usuarios logueados; ven "Ir a mi espacio").
- `GET /api/portal/buscar?q=` buscador público: solo normas **vigentes** (`rag.buscar`), sin IA y sin consumir cuota.
- `POST /api/auth/login` y `POST /api/auth/registro` (JSON, con CSRF) para el modal. Reutilizan `autenticar()` y `registrar_ciudadano()`, las mismas funciones que usan `/login` y `/registro`: mismo bloqueo por 5 intentos, mismas validaciones y mismo log en `eventos_seguridad`. El registro por modal inicia sesión automáticamente.
- `meta_corpus()` (`corpus_version` + fecha de corte), filtro Jinja `fecha_es`, y variables globales de plantilla (`url_transparencia`, `url_sitio`, `panel_url`).
- Sin cambios en `role_required`, `get_owned` (anti-IDOR), cuotas, RAG ni OCR.

## Flujo "acción pendiente" (sin perder lo que hacía el ciudadano)
1. En la portada, el invitado consulta directo (endpoint de invitado, con su cuota por `ip_hash`).
2. Si pide **Revisar mi papeleta**, **Generar borrador** o, siendo ciudadano, consultar desde la portada, `requerirCuenta()` guarda la acción en `sessionStorage` (`jb_pending`, vigencia 30 min). La foto se reduce a 1600 px en el navegador.
3. Invitado → se abre el modal Ingresar/Crear cuenta. Ciudadano con sesión → pasa directo a `/ciudadano`.
4. Tras autenticarse, `/ciudadano` reanuda: envía la consulta, analiza la foto (crea el expediente, con `.docx` y PDF/imprimir listos) o guía a subir el documento. La acción se borra al leerse.
5. Cuentas `analista_municipal` / `admin_normativo` no usan este flujo: al ingresar por el modal se descarta la acción pendiente.

## Configuración opcional (`.env`)
- `URL_TRANSPARENCIA` (por defecto `https://www.transparencia.gob.pe/`): cámbiala por el portal de transparencia de la Municipalidad.
- `URL_MUNICIPALIDAD`: si la defines, aparece el enlace "Sitio institucional" en la franja superior.

## Pendientes de contenido (no de código)
- Reemplazar el emblema provisional (SVG en `base.html`) por el escudo oficial y los textos de Privacidad/Términos por los oficiales.
- Los accesos rápidos (Licencias, Tributación, Fiscalización, Mesa de Partes) lanzan preguntas a JurisBot; sin normas cargadas sobre esos temas, JurisBot se abstendrá y derivará a Mesa de Partes (comportamiento esperado).
- La franja superior dice "prototipo piloto… no es el sitio web oficial": mantenla mientras sea un piloto.

## Verificación realizada
Regresión completa de la versión anterior (roles, CSRF, anti-IDOR, cuotas, abstención, error de API honesto, caché por `corpus_version`, OCR y borrado de temporales, `.docx`) y pruebas nuevas: portada y contenido desde BD, buscador, login/registro por modal, bloqueo por intentos, acceso de staff, rutas protegidas, indicador de contexto. No se pudo probar con Gemini real ni visualmente en navegador.
