Option Explicit

Dim fso, shell, root, launcher, pythonw, command
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

root = fso.GetParentFolderName(WScript.ScriptFullName)
launcher = fso.BuildPath(root, "launcher.pyw")
pythonw = fso.BuildPath(root, "venv\Scripts\pythonw.exe")

If Not fso.FileExists(launcher) Then
    MsgBox "No se encontró launcher.pyw en la carpeta del proyecto.", vbCritical, "JurisBot Municipal"
    WScript.Quit 1
End If

If Not fso.FileExists(pythonw) Then
    pythonw = "pythonw.exe"
End If

command = """" & pythonw & """ """ & launcher & """"
On Error Resume Next
shell.Run command, 0, False
If Err.Number <> 0 Then
    MsgBox "No se pudo iniciar Python sin consola. Verifica la instalación de Python para Windows.", _
        vbCritical, "JurisBot Municipal"
    WScript.Quit 1
End If
On Error GoTo 0
