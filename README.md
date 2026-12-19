# JurisBot Municipal – Piloto Municipalidad Provincial de Cañete

## Inicio rápido (Windows)
Haz doble clic en `iniciar_jurisbot.vbs` para abrir el Panel de Control sin una ventana de CMD. También puedes abrir `launcher.pyw` directamente. Desde el panel puedes preparar dependencias, iniciar/detener/reiniciar Waitress (por defecto) o Flask, ver sus logs y abrir el sitio local; el puerto se lee de `.env` (actualmente `5001`). El servidor usa el Python de `venv` y la GUI se ejecuta con `pythonw.exe`.

## Instalación manual (Windows PowerShell)
```powershell
cd jurisbot_municipal
python -m venv venv
.\venv\Scripts\Activate.ps1      # si PowerShell bloquea: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
Copy-Item .env.example .env       # edita .env: SECRET_KEY, GEMINI_API_KEY, IP_HASH_SALT
python init_db.py                 # crea jurisbot.db y usuarios internos (anota las contraseñas mostradas)
python app.py
```

## Acceso por LAN
1. En el Panel de Control, abre **Configuración** y selecciona **Activar acceso por red LAN**; reinicia el servidor si ya estaba iniciado. La selección se guarda en `launcher_config.json`, sin cambiar `.env`.
2. Usa el enlace LAN detectado por el panel. El botón de Firewall muestra y copia el comando para ejecutarlo manualmente en PowerShell como administrador; la regla se limita al perfil privado. No habilites acceso desde redes públicas.
3. En el celular conectado al mismo Wi-Fi, abre el enlace LAN mostrado por el panel. Para volver a restringir el servidor a esta PC, selecciona **Solo este equipo** y reinícialo.

La API Key vive solo en el servidor (`.env`); los celulares nunca la ven.
Bootstrap y Chart.js se cargan por CDN: los dispositivos necesitan internet (o descarga los archivos a `static/`).
La cámara en celulares exige HTTPS en algunos navegadores; el selector `capture` abre la cámara/galería en la mayoría de equipos.

## Usuarios
- `admin@canete.local` (admin_normativo) y `analista@canete.local` (analista_municipal): contraseñas mostradas por `init_db.py`.
- Ciudadanos: se registran en `/login`. Invitados: entran a `/` sin cuenta.
- Las normas sembradas son de DEMOSTRACIÓN: reemplázalas por textos oficiales desde `/admin`.

## Generar documentos
En el panel, abre **Preparar un escrito** para elegir un trámite y una variante, editar el borrador y revisar la hoja A4 en tiempo real. Puedes cambiar el diseño, copiar el texto, descargarlo en Word o imprimirlo/guardarlo como PDF desde el navegador. Los borradores no se presentan automáticamente; verifica los requisitos y la normativa vigente antes de usarlos.

## Panel de Control Local
El launcher usa únicamente `tkinter` y `sqlite3` de la biblioteca estándar de Python para la interfaz y el mantenimiento local. No requiere `customtkinter` ni `Pillow`. `requirements.txt` incluye Waitress; si está disponible en `venv`, el panel lo usa por defecto con ocho threads. **Preparar dependencias** instala los paquetes del servidor en el entorno virtual. Las contraseñas de administradores se restablecen con `werkzeug.security.generate_password_hash` y nunca se muestran en logs.

Si falta `.env` o `GEMINI_API_KEY`, el panel solicita únicamente la API Key, oculta por defecto, y crea `.env` de forma atómica usando los valores de `.env.example`; `SECRET_KEY` e `IP_HASH_SALT` se generan automáticamente. La pestaña **Configuración** permite rotar la API Key y solicitar el reinicio del servidor para aplicarla. El valor no se muestra ni se registra en logs. El puerto predeterminado del ejemplo es `5001`.

## Reinicios controlados
Ejecuta estos scripts desde la carpeta del proyecto y confirma solo después de revisar el alcance. Cierra el panel de control primero. Ambos intentan detener únicamente el servidor reconocido que escucha en el puerto `5001`; si otro proceso ocupa el puerto, cancelan la limpieza.

| Script | Conserva | Limpia |
|---|---|---|
| `reset_datos_operativos.bat` | `.env`, `venv`, `jurisbot.db`, todas las cuentas y todas las normas | Expedientes, conversaciones y mensajes, cuotas, caché RAG, auditoría, eventos de seguridad, archivos en `reports/`, `uploads_tmp/`, `logs/` y cachés `__pycache__` |
| `reset_fabrica_total.bat` | `venv`, código y todas las filas de `normativas` con su índice FTS5 | `.env`, cuentas y demás datos SQLite; contenido de `backups/`, `logs/`, `reports/`, `uploads_tmp/` y cachés `__pycache__` |

El reset total reemplaza `jurisbot.db` por una base nueva que conserva el corpus normativo; la base vuelve a existir después del reset. Solicita dos confirmaciones y permite guardar, con autorización, un respaldo completo fuera del proyecto en la carpeta temporal de Windows. Ese respaldo incluye los datos y cuentas actuales. La configuración de API deberá completarse nuevamente desde el panel.

Para generar un ejecutable sin consola, desde PowerShell en la carpeta del proyecto:
```powershell
.\venv\Scripts\python.exe -m pip install pyinstaller
.\venv\Scripts\python.exe -m PyInstaller --noconsole --onefile --distpath . --workpath .build\pyinstaller --specpath .build --name JurisBotPanel launcher.pyw
```
Deja `JurisBotPanel.exe` en la carpeta del proyecto, junto a `app.py` y `venv`, para que el panel encuentre la aplicación y su base de datos.
