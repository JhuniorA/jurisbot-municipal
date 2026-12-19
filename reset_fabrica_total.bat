@echo off
cd /d "%~dp0"
if errorlevel 1 exit /b 1
setlocal
title JURISBOT MUNICIPAL - Reset de fabrica total

echo.
echo JURISBOT MUNICIPAL - Reset de fabrica total
echo Se reemplazara jurisbot.db por una base limpia que conserva todas las filas normativas.
echo Se eliminaran .env, cuentas, backups locales, logs, reportes, temporales y __pycache__.
echo La API Key debera configurarse nuevamente desde el panel.
echo Cierra el panel de control antes de continuar.
echo.
choice /C SN /N /M "Primera confirmacion: continuar? S = si, N = cancelar: "
if errorlevel 2 goto cancelled

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$response = Read-Host 'Segunda confirmacion: escribe RESETEAR'; if ($response -cne 'RESETEAR') { exit 1 }"
if errorlevel 1 goto cancelled

if not exist ".\venv\Scripts\python.exe" goto missing_python

set "BACKUP_FLAG="
echo El respaldo completo incluye las cuentas y datos operativos actuales.
choice /C SN /N /M "Crear respaldo externo de la base completa en la carpeta temporal de Windows? S = si, N = no: "
if errorlevel 2 goto skip_backup
set "BACKUP_FLAG=--backup"

:skip_backup
echo.
echo Verificando y liberando el puerto 5001 si corresponde.
".\venv\Scripts\python.exe" -B reset_tool.py stop-server
if errorlevel 1 goto failed

echo.
echo Recreando la base y preservando el corpus normativo.
".\venv\Scripts\python.exe" -B reset_tool.py factory --confirm RESETEAR %BACKUP_FLAG%
if errorlevel 1 goto failed

echo.
echo Reset total completado.
pause
exit /b 0

:cancelled
echo Operacion cancelada. No se modificaron datos.
pause
exit /b 0

:missing_python
echo Error: no se encontro .\venv\Scripts\python.exe.
echo No se modificaron datos.
pause
exit /b 1

:failed
echo.
echo El reset no se completo. Revisa el error anterior; no vuelvas a intentarlo sin verificar el estado.
pause
exit /b 1
