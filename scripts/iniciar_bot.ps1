# Arranca el bot de Telegram en segundo plano, sin ventana.
# Si ya hay un bot.py en marcha, no hace nada (asi nunca hay dos a la vez).
# La salida del bot queda en bot_log.txt y los errores en bot_err.txt.

# este script esta en scripts\, el bot en la carpeta de arriba (la raiz del proyecto)
$carpeta = Split-Path -Parent $PSScriptRoot

$enMarcha = Get-CimInstance Win32_Process |
    Where-Object { $_.Name -match '^(py|python)\.exe$' -and $_.CommandLine -match 'bot\.py' }
if ($enMarcha) {
    exit 0
}

Start-Process -FilePath py -ArgumentList '-u', 'bot.py' -WorkingDirectory $carpeta -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $carpeta 'bot_log.txt') `
    -RedirectStandardError (Join-Path $carpeta 'bot_err.txt')
