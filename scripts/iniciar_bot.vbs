' Lanza iniciar_bot.ps1 sin que se vea ninguna ventana (ni siquiera un parpadeo).
' Es lo que ejecuta Windows al iniciar sesion; tambien se puede abrir con doble clic.
Set shell = CreateObject("WScript.Shell")
carpeta = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
shell.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & carpeta & "\iniciar_bot.ps1""", 0, False
