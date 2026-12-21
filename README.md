# EZ-Food: recomendador de comidas

Bot de Telegram (y programa de consola) que te ayuda a decidir qué comer cada día.
Le dices cómo estás («quiero cenar algo rápido, estoy reventado») y te propone platos
de tu catálogo según el hambre, el cansancio, la prisa y lo que te gusta, sin repetir
lo que has comido hace poco y variando el tipo de plato (nada de tres bocadillos seguidos). Va aprendiendo de lo que eliges.

Funciona en tu ordenador, gratis y sin internet más allá de Telegram
(y de Gemini, si decides activarlo).

## Instalación (una sola vez)

1. Instala Python desde python.org (incluye el comando `py`).
2. En la carpeta del proyecto:

   ```powershell
   py -m pip install -r requirements.txt
   ```

3. Crea un bot con [@BotFather](https://t.me/BotFather) en Telegram y pega el token
   que te da en un archivo `token.txt` en la carpeta del proyecto.
   Ese archivo está en `.gitignore`: **no lo subas nunca**.

## Gemini (opcional)

Con una clave gratuita de Gemini, la IA de Google, el bot entiende también frases que las
reglas no pillan y te propone platos nuevos. Sin clave, o si Gemini falla, el resto sigue
funcionando con las reglas y tu catálogo.

Si no te convence ningún plato, pulsa «Ninguna, ver más» y luego «✨ Proponme algo nuevo»: te
da 3 ideas que no están en tu catálogo. Si te comes una, al confirmarlo puedes guardarla.

1. Entra en [Google AI Studio](https://aistudio.google.com/apikey) con tu cuenta de Google y
   pulsa «Get API key». Es gratis y no pide tarjeta.
2. Pega la clave en un archivo `gemini_key.txt` en la carpeta del proyecto.
   Está en `.gitignore`: **no la subas nunca**.
3. Comprueba que funciona (si la acabas de crear, puede tardar un minuto en activarse):

   ```powershell
   py scripts/probar_gemini.py
   ```

No hace falta reiniciar el bot. Lo que haya entendido Gemini sale marcado como «(con IA)».

**Privacidad:** en la capa gratuita, Google puede usar lo que se le envía para mejorar sus
productos. El bot solo le envía:

- la frase que escribes, y solo cuando las reglas no entienden al menos dos datos de hambre,
  cansancio y prisa;
- al pedir ideas nuevas: el momento, el hambre, el cansancio, la prisa y los nombres que Gemini
  ya te haya propuesto en esa consulta.

Nunca envía tu historial, tus platos, tus gustos ni tu despensa.

## Arrancar el bot

- Doble clic en `scripts\iniciar_bot.vbs`: lo arranca en segundo plano, sin ventana
  (si ya estaba en marcha, no hace nada).
- O desde PowerShell: `py bot.py`

La salida queda en `bot_log.txt` y los errores en `bot_err.txt`.
La primera persona que escribe `/start` al bot queda como su dueña; el bot no responde a nadie más.

## Comandos

| Comando | Qué hace |
|---|---|
| *(frase normal)* | «quiero cenar algo rápido»: te recomienda directamente; lo que no digas lo da por normal y se cambia con «⚙️ Ajustar» |
| `/comer` | recomendación con botones |
| `/nueva` | añadir un plato al catálogo |
| `/platos` | ver todos los platos (↑ / ↓ según lo aprendido) |
| `/editar` | cambiar cualquier dato de un plato |
| `/borrar` | quitar un plato |
| `/semana` | lo que has comido esta semana y lo que más repites |
| `/falta huevos` | apuntar que se ha acabado algo (o «se acabaron los huevos») |
| `/tengo` | apuntar que ya lo has comprado (o «he comprado huevos») |
| `/despensa` | ver lo que falta |
| `/compra` | lista de la compra, primero lo que más platos desbloquea |
| `/ingredientes` | atajo para cambiar solo los ingredientes de un plato |
| `/aviso` | recordatorio diario: botones con horas típicas, o `/aviso 13:30` para otra hora |
| `/avisos` · `/quitaravisos` | ver los recordatorios y quitar uno, o borrarlos todos |
| `/cancelar` | cancelar lo que estés haciendo |

Al elegir un plato queda como «elegido»: confírmalo con «✅ Me lo he comido» o «❌ Al final no».
Si no contestas, el bot te lo pregunta una vez pasadas 3 horas, y a las 48 horas lo da por comido.

## Por consola

```powershell
py main.py
```

## Tests

```powershell
py tests/test_main.py
py tests/test_interpretar.py
py tests/test_gemini.py
```

## Archivos

- `bot.py`: el bot de Telegram.
- `main.py`: la lógica del recomendador (y la versión por consola).
- `interpretar.py`: entiende frases en lenguaje natural con reglas.
- `gemini.py`: pide ayuda a Gemini para entender frases y proponer platos nuevos.
- `data/comidas.json`: el catálogo de platos. Tu historial, tus gustos aprendidos y la
  configuración del bot también se guardan en `data/`, pero no se suben a GitHub.
- `docs/`: documentación y [hoja de ruta](docs/HOJA_DE_RUTA.md).
- `scripts/`: arranque del bot sin ventana y prueba de la clave de Gemini.
- `antiguo/`: versión anterior del intérprete, ya sin uso.
