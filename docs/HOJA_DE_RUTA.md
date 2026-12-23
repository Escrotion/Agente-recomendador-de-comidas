# Hoja de ruta del recomendador de comidas

Lista de ideas del proyecto. Se marcan con [x] conforme se van terminando.

## Hecho

- [x] Núcleo del recomendador por consola (`main.py`)
- [x] Arreglos de robustez: momento válido, fecha automática, puntuación con máximos, rutas
- [x] Bot de Telegram con botones (`/comer`)
- [x] Avisos diarios (`/aviso`, `/avisos`, `/quitaravisos`)
- [x] Avisos a cualquier hora con botones; el aviso ya sabe si toca desayuno, comida o cena; quitar avisos sueltos
- [x] Lenguaje natural por reglas, gratis y sin internet (`interpretar.py`)
- [x] Gestionar el catálogo desde Telegram: `/nueva`, `/platos`, `/borrar` y `/cancelar`
- [x] Menú de comandos en Telegram
- [x] Historial completo (cada comida se apunta, sin pisar la anterior) y `/semana`
- [x] Aprender de tus gustos (lo que eliges sube, lo que descartas baja)
- [x] Ingredientes: apuntar lo que falta (`/falta`, `/tengo`, `/despensa`, «se acabaron los huevos») y recomendar primero lo que se puede hacer; `/ingredientes` para cambiarlos
- [x] `/compra`: lista de la compra, primero lo que más platos desbloquea
- [x] `/editar` un plato: cualquier dato, y si cambia el nombre se conservan su historial y lo aprendido
- [x] Más variedad: cada plato tiene un tipo (bocadillo, pasta…) y los del mismo tipo bajan si has comido de ese tipo en los últimos 3 días
- [x] Separar «elegido» de «comido»: al elegir se confirma con ✅ / ❌; si no contestas, se pregunta una vez a las 3 h y a las 48 h se da por comido
- [x] Gemini gratis para entender frases: primero las reglas y Gemini solo rellena los huecos, con un reintento y las reglas de respaldo si falla
- [x] Recomendar directamente si la frase dice algo de hambre, cansancio o prisa (lo demás se supone normal) y botón «Ajustar»
- [x] Gemini propone platos nuevos: si no convence ninguno del catálogo, «✨ Proponme algo nuevo» da 3 ideas y se puede guardar la que te comas

## Pendiente

- [ ] Funcionar con el PC apagado (servidor gratuito) · descartado de momento: Oracle pide tarjeta
- [ ] Arranque automático del bot al encender el PC · de momento a mano: doble clic en scripts\iniciar_bot.vbs
