@echo off
cd /d "%~dp0"
if errorlevel 1 exit /b 1
setlocal
title JURISBOT MUNICIPAL - Reset de datos operativos

echo.
echo JURISBOT MUNICIPAL - Reset de datos operativos
echo Se conservaran las cuentas internas y todas las normas y el corpus RAG.
echo Se eliminaran usuarios ciudadano y sus registros dependientes.
echo Tambien se limpiaran expedientes, sesiones, cuotas, cache, auditoria, reportes, temporales y logs.
echo Las nuevas contrasenas se solicitaran de forma oculta si no estan configuradas.
echo Cierra el panel de control primero. El script solo detendra un servidor reconocido en el puerto 5001.
echo.
choice /C SN /N /M "Confirma la limpieza? S = continuar, N = cancelar: "
if errorlevel 2 goto cancelled

if not exist ".\venv\Scripts\python.exe" goto missing_python

echo.
echo Verificando y liberando el puerto 5001 si corresponde.
".\venv\Scripts\python.exe" -B reset_tool.py stop-server
if errorlevel 1 goto failed

echo.
echo Limpiando datos operativos y archivos temporales autorizados.
".\venv\Scripts\python.exe" -B reset_tool.py operational --confirm LIMPIAR
if errorlevel 1 goto failed

echo.
echo Reset operativo completado.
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
