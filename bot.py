# Bot de Telegram para el recomendador de comidas.
# Reutiliza la logica de main.py (filtros, score e historial).
#
# Instalacion (una sola vez):
#   py -m pip install -r requirements.txt
# Uso:
#   1. Pega el token que te da BotFather en un archivo token.txt junto a este archivo.
#   2. py bot.py  (o doble clic en scripts\iniciar_bot.vbs para arrancarlo sin ventana)
#   3. En Telegram, escribe /start a tu bot. El primero que lo haga queda como dueño.

import asyncio
import json
import logging
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from gemini import completar_huecos, hace_falta_gemini, interpretar_con_gemini, proponer_platos
from interpretar import (interpretar_descripcion, interpretar_despensa, leer_hora, momento_por_hora,
                         separar_cosas)

from main import (
    CARPETA_BASE,
    MOMENTOS_VALIDOS,
    NUM_OPCIONES,
    RUTA_COMIDAS,
    RUTA_DESPENSA,
    RUTA_HISTORIAL,
    RUTA_PREFERENCIAS,
    TIPOS,
    AJUSTE_DESCARTAR,
    AJUSTE_ELEGIR,
    actualizar_historial,
    ajustar_preferencia,
    apuntar_faltan,
    apuntar_tengo,
    buscar_candidatas,
    buscar_comida,
    buscar_eleccion,
    cargar_comidas,
    cargar_despensa,
    cargar_historial,
    cargar_preferencias,
    confirmar_comido,
    dar_por_comidos,
    estado_de,
    pendientes_de_preguntar,
    quitar_eleccion,
    crear_comida,
    guardar_comidas,
    guardar_despensa,
    guardar_preferencias,
    renombrar_en_datos,
    ingredientes_que_faltan,
    lista_compra,
    quitar_comida,
    registrar_eleccion,
    resumen_semana,
)

RUTA_TOKEN = CARPETA_BASE / "token.txt"
RUTA_CONFIG_BOT = CARPETA_BASE / "data" / "bot.json"
ZONA_HORARIA = ZoneInfo("Europe/Madrid")

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.WARNING)

# las tres preguntas numericas, en orden: (clave, pregunta, textos de los botones)
PREGUNTAS = [
    ("hambre", "¿Cuánta hambre tienes?", ["Poca", "Normal", "Mucha"]),
    ("cansancio", "¿Cuánto cansancio tienes?", ["Poco", "Medio", "Mucho"]),
    ("rapidez", "¿Cuánta prisa tienes?", ["Sin prisa", "Normal", "Mucha"]),
]

# las preguntas para añadir una comida nueva al catalogo (todas de 1 a 3)
PREGUNTAS_NUEVA = [
    ("saciedad", "¿Cuánto llena?", ["Poco", "Normal", "Mucho"]),
    ("tiempo", "¿Cuánto tiempo lleva prepararla?", ["Poco", "Normal", "Mucho"]),
    ("esfuerzo", "¿Cuánto esfuerzo cuesta?", ["Poco", "Normal", "Mucho"]),
]


# ---------- configuracion guardada (dueño y avisos) ----------

def cargar_config():
    if not RUTA_CONFIG_BOT.exists():
        return {"dueno": None, "avisos": []}
    with open(RUTA_CONFIG_BOT, "r", encoding="utf-8") as f:
        return json.load(f)

def guardar_config(config):
    with open(RUTA_CONFIG_BOT, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

# devuelve True si el mensaje viene del dueño del bot
# (asi nadie mas puede usarlo ni tocar tu historial)
# si todavia no hay dueño, el primero que escriba cualquier cosa lo es
def es_dueno(update: Update):
    config = cargar_config()
    if config["dueno"] is None:
        config["dueno"] = update.effective_chat.id
        guardar_config(config)
        print(f"Dueño registrado: chat {config['dueno']}")
    return update.effective_chat.id == config["dueno"]


# ---------- teclados ----------

def teclado_momentos():
    botones = [InlineKeyboardButton(m.capitalize(), callback_data=f"m:{m}") for m in MOMENTOS_VALIDOS]
    return InlineKeyboardMarkup([botones])

def teclado_pregunta(indice):
    clave, _, textos = PREGUNTAS[indice]
    botones = [InlineKeyboardButton(t, callback_data=f"p:{indice}:{i + 1}") for i, t in enumerate(textos)]
    return InlineKeyboardMarkup([botones])

BOTON_IDEAS = InlineKeyboardButton("✨ Proponme algo nuevo", callback_data="ia")

def texto_y_teclado_opciones(user_data):
    candidatas = user_data["candidatas"]
    inicio = user_data["inicio"]
    tanda = candidatas[inicio:inicio + NUM_OPCIONES]

    lineas = ["Te recomiendo:\n"]
    filas = []
    for i, (comida, _) in enumerate(tanda):
        lineas.append(
            f"{i + 1}. {comida['nombre'].capitalize()}\n"
            f"    saciedad {comida['saciedad']} · tiempo {comida['tiempo']} · "
            f"esfuerzo {comida['esfuerzo']} · gusto {comida['gusto']}"
        )
        falta = ingredientes_que_faltan(comida, user_data.get("faltan"))
        if falta:
            lineas.append(f"    ⚠️ te falta: {', '.join(falta)}")
        filas.append([InlineKeyboardButton(f"{i + 1}. {comida['nombre']}", callback_data=f"e:{inicio + i}")])

    extra = []
    if inicio + NUM_OPCIONES < len(candidatas):
        extra.append(InlineKeyboardButton("Ninguna, ver más", callback_data="mas"))
    extra.append(InlineKeyboardButton("Cancelar", callback_data="cancelar"))
    filas.append(extra)
    # cuando ya has dicho que ninguna, o no queda nada mas que enseñar
    if inicio > 0 or inicio + NUM_OPCIONES >= len(candidatas):
        filas.append([BOTON_IDEAS])
    if user_data.get("ajustable"):
        filas.append([InlineKeyboardButton("⚙️ Ajustar hambre, cansancio o prisa", callback_data="aj")])
    return "\n".join(lineas), InlineKeyboardMarkup(filas)


# ---------- comandos ----------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        await update.message.reply_text("Este bot es privado.")
        return
    await update.message.reply_text(
        "¡Hola! Te ayudo a elegir qué comer.\n\n"
        "Escríbeme cómo estás, por ejemplo: «quiero cenar algo rápido, estoy reventado».\n"
        "Lo que no me digas de hambre, cansancio o prisa lo doy por normal; puedes cambiarlo con ⚙️ Ajustar.\n"
        "Si no te convence ningún plato, pulsa «Ninguna, ver más» y luego ✨ Proponme algo nuevo.\n\n"
        "/comer · pedir una recomendación con botones\n"
        "/nueva · añadir una comida al catálogo\n"
        "/platos · ver todas las comidas del catálogo\n"
        "/borrar · quitar una comida del catálogo\n"
        "/semana · lo que has comido esta semana\n"
        "(al elegir un plato te pido que confirmes si te lo has comido)\n"
        "/falta huevos · apuntar que se ha acabado algo (o «se acabaron los huevos»)\n"
        "/tengo · apuntar que ya lo has comprado (o «he comprado huevos»)\n"
        "/despensa · ver lo que falta\n"
        "/compra · lista de la compra\n"
        "/editar · cambiar cualquier dato de un plato\n"
        "/ingredientes · atajo para cambiar solo los ingredientes\n"
        "/cancelar · cancelar lo que estés haciendo\n"
        "/aviso · recordatorio diario (botones, o /aviso 13:30 para otra hora)\n"
        "/avisos · ver tus recordatorios y quitar uno\n"
        "/quitaravisos · borrar todos los recordatorios"
    )

async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    context.user_data.clear()
    await update.message.reply_text("Cancelado.")

async def comer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    context.user_data.clear()
    await update.effective_message.reply_text("¿Qué toca?", reply_markup=teclado_momentos())


# ---------- botones ----------

async def boton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not es_dueno(update):
        return
    datos = query.data
    ud = context.user_data

    if datos.startswith("ed:"):
        await boton_editar(query, ud, datos)

    elif datos.startswith("ia"):
        await boton_ideas(query, ud, datos)

    elif datos.startswith("g:"):
        await boton_guardar_idea(query, datos)

    elif datos.startswith("aj"):
        await boton_ajustar(query, ud, datos)

    elif datos.startswith("m:"):
        ud["momento"] = datos[2:]
        await preguntar_o_recomendar(query.edit_message_text, ud)

    elif datos.startswith("p:"):
        _, indice, valor = datos.split(":")
        indice = int(indice)
        ud[PREGUNTAS[indice][0]] = int(valor)
        await preguntar_o_recomendar(query.edit_message_text, ud)

    elif datos == "mas":
        if "candidatas" not in ud:
            await query.edit_message_text("Esta consulta ha caducado. Escribe /comer para empezar otra.")
            return
        # los platos que se estaban mostrando y no te han convencido bajan un poco
        preferencias = cargar_preferencias(RUTA_PREFERENCIAS)
        for comida, _ in ud["candidatas"][ud["inicio"]:ud["inicio"] + NUM_OPCIONES]:
            ajustar_preferencia(preferencias, comida["nombre"], AJUSTE_DESCARTAR)
        guardar_preferencias(RUTA_PREFERENCIAS, preferencias)
        ud["inicio"] += NUM_OPCIONES
        texto, teclado = texto_y_teclado_opciones(ud)
        await query.edit_message_text(texto, reply_markup=teclado)

    elif datos.startswith("e:"):
        if "candidatas" not in ud:
            await query.edit_message_text("Esta consulta ha caducado. Escribe /comer para empezar otra.")
            return
        comida = ud["candidatas"][int(datos[2:])][0]
        fecha_hoy = date.today().isoformat()
        historial = cargar_historial(RUTA_HISTORIAL)
        entrada = registrar_eleccion(historial, comida, fecha_hoy, estado="elegido")
        actualizar_historial(RUTA_HISTORIAL, historial)
        # el plato elegido sube un poco en tus gustos
        preferencias = cargar_preferencias(RUTA_PREFERENCIAS)
        ajustar_preferencia(preferencias, comida["nombre"], AJUSTE_ELEGIR)
        guardar_preferencias(RUTA_PREFERENCIAS, preferencias)
        # se guarda lo que pediste, por si al final no te lo comes y quieres otra recomendacion
        peticion = {c: ud.get(c) for c in ("momento", "hambre", "cansancio", "rapidez")}
        ud.clear()
        ud["ultima_peticion"] = peticion
        await query.edit_message_text(
            f"Apuntado: {comida['nombre']}. ¡Que aproveche!\n\n"
            "Cuando te lo comas, confírmamelo (si no, te lo preguntaré más tarde):",
            reply_markup=teclado_confirmar(entrada))

    elif datos.startswith("c:"):
        await boton_confirmar(query, ud, datos)

    elif datos.startswith("n"):
        await boton_nueva(query, ud, datos)

    elif datos.startswith("b:"):
        await boton_borrar(query, ud, datos)

    elif datos.startswith("t:"):
        await boton_tengo(query, datos)

    elif datos.startswith("i:"):
        await boton_ingredientes(query, ud, datos)

    elif datos.startswith("a:"):
        texto = crear_aviso(context.application, update.effective_chat.id, datos[2:])
        await query.edit_message_text(texto)

    elif datos.startswith("q:"):
        await quitar_un_aviso(query, context.application, datos[2:])

    elif datos == "cancelar":
        ud.clear()
        await query.edit_message_text("Vale, cancelado.")

# hace la siguiente pregunta que falte; si no falta ninguna, recomienda
# "responder" es la funcion con la que se contesta (editar el mensaje o enviar uno nuevo)
async def preguntar_o_recomendar(responder, ud, prefijo=""):
    for indice, (clave, pregunta, _) in enumerate(PREGUNTAS):
        if ud.get(clave) is None:
            await responder(prefijo + pregunta, reply_markup=teclado_pregunta(indice))
            return
    await mostrar_recomendaciones(responder, ud, prefijo)

# si la frase dice al menos una de las tres cosas, lo que falte se da por normal (2)
# para recomendar directamente; en "supuestos" queda lo que no ha dicho
def suponer_lo_que_falta(datos):
    claves = [clave for clave, _, _ in PREGUNTAS]
    faltan = [clave for clave in claves if datos[clave] is None]
    if len(faltan) == len(claves):
        return {**datos, "supuestos": []}
    return {**datos, **{clave: 2 for clave in faltan}, "supuestos": faltan, "ajustable": True}

# resumen de lo que se ha entendido de una frase, para que se vea de un vistazo
def resumen_entendido(datos):
    nombres = {clave: textos for clave, _, textos in PREGUNTAS}
    etiquetas = {"hambre": "hambre", "cansancio": "cansancio", "rapidez": "prisa"}
    momento = datos["momento"] + (" (por la hora)" if datos["momento_adivinado"] else "")
    con_ia = datos.get("con_ia", [])   # los datos que ha puesto Gemini
    trozos = [momento + (" (con IA)" if "momento" in con_ia else "")]
    for clave in ("hambre", "cansancio", "rapidez"):
        if datos[clave] is not None:
            marca = " (con IA)" if clave in con_ia else ""
            if clave in datos.get("supuestos", []):
                marca = " (supuesto)"
            trozos.append(f"{etiquetas[clave]}: {nombres[clave][datos[clave] - 1].lower()}{marca}")
    return "Entendido: " + ", ".join(trozos) + ".\n\n"

# cuando se escribe una frase normal (no un comando)
async def texto_libre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    texto = update.message.text
    if context.user_data.get("esperando_nombre"):
        await recibir_nombre(update.message.reply_text, context.user_data, texto)
        return
    if context.user_data.get("esperando_ingredientes"):
        await recibir_ingredientes_nueva(update.message.reply_text, context.user_data, texto)
        return
    if context.user_data.get("editar_texto"):
        await recibir_texto_editar(update.message.reply_text, context.user_data, texto)
        return
    if context.user_data.get("editando_ingredientes"):
        await recibir_ingredientes_editar(update.message.reply_text, context.user_data, texto)
        return
    # "se acabaron los huevos", "he comprado pan"...
    despensa = interpretar_despensa(texto)
    if despensa:
        tipo, cosas = despensa
        respuesta = apuntar_en_despensa(tipo, cosas)
        await update.message.reply_text(respuesta)
        return
    datos = interpretar_descripcion(texto)
    if hace_falta_gemini(datos):
        # en un hilo aparte, para que el bot no se quede parado mientras espera la respuesta
        datos = completar_huecos(datos, await asyncio.to_thread(interpretar_con_gemini, texto))
    datos = suponer_lo_que_falta(datos)
    ud = context.user_data
    ud.clear()
    ud.update(datos)
    await preguntar_o_recomendar(update.message.reply_text, ud, resumen_entendido(datos))

# botones para corregir lo entendido: "aj" (que quieres cambiar), "aj:<indice>" (elegir valor),
# "aj:<indice>:<valor>" (cambiarlo y volver a recomendar) y "aj:volver"
async def boton_ajustar(query, ud, datos):
    if not ud.get("ajustable"):
        await query.edit_message_text("Esta consulta ha caducado. Dime otra vez cómo estás o escribe /comer.")
        return
    trozos = datos.split(":")
    if len(trozos) == 1:
        etiquetas = ["Hambre", "Cansancio", "Prisa"]
        filas = [[InlineKeyboardButton(f"{etiquetas[i]}: {textos[ud[clave] - 1].lower()}", callback_data=f"aj:{i}")]
                 for i, (clave, _, textos) in enumerate(PREGUNTAS)]
        filas.append([InlineKeyboardButton("« Volver", callback_data="aj:volver")])
        await query.edit_message_text("¿Qué quieres cambiar?", reply_markup=InlineKeyboardMarkup(filas))
        return
    if len(trozos) == 2 and trozos[1] != "volver":
        _, pregunta, textos = PREGUNTAS[int(trozos[1])]
        botones = [InlineKeyboardButton(t, callback_data=f"{datos}:{i + 1}") for i, t in enumerate(textos)]
        await query.edit_message_text(pregunta, reply_markup=InlineKeyboardMarkup([botones]))
        return
    if len(trozos) == 3:
        clave = PREGUNTAS[int(trozos[1])][0]
        ud[clave] = int(trozos[2])
        # ahora lo has dicho tu: ni supuesto ni de la IA
        ud["supuestos"] = [c for c in ud["supuestos"] if c != clave]
        ud["con_ia"] = [c for c in ud.get("con_ia", []) if c != clave]
    await mostrar_recomendaciones(query.edit_message_text, ud, resumen_entendido(ud))

async def mostrar_recomendaciones(responder, ud, prefijo=""):
    comidas = cargar_comidas(RUTA_COMIDAS)
    historial = cargar_historial(RUTA_HISTORIAL)
    fecha_hoy = date.today().isoformat()
    preferencias = cargar_preferencias(RUTA_PREFERENCIAS)
    faltan = cargar_despensa(RUTA_DESPENSA)["faltan"]
    argumentos = (comidas, historial, ud["momento"], ud["hambre"], ud["cansancio"], ud["rapidez"], fecha_hoy)

    candidatas = buscar_candidatas(*argumentos, respetar_dias=True, preferencias=preferencias, faltan=faltan)
    aviso = ""
    if not candidatas:
        candidatas = buscar_candidatas(*argumentos, respetar_dias=False, preferencias=preferencias, faltan=faltan)
        aviso = "Todo lo de este momento se ha comido hace poco, así que incluyo repeticiones.\n\n"
    if not candidatas:
        ud["candidatas"], ud["faltan"] = [], faltan
        await responder(f"No hay ninguna comida de tipo '{ud['momento']}' en el catálogo.",
                        reply_markup=InlineKeyboardMarkup([[BOTON_IDEAS]]))
        return

    ud["candidatas"] = candidatas
    ud["faltan"] = faltan
    ud["inicio"] = 0
    texto, teclado = texto_y_teclado_opciones(ud)
    await responder(prefijo + aviso + texto, reply_markup=teclado)


# ---------- platos nuevos propuestos por Gemini ----------

def texto_y_teclado_ideas(ud):
    lineas = ["✨ Ideas nuevas (con IA):\n"]
    filas = []
    for i, idea in enumerate(ud["ideas"]):
        lineas.append(f"{i + 1}. {idea['nombre'].capitalize()}\n"
                      f"    {idea['descripcion']}\n"
                      f"    saciedad {idea['saciedad']} · tiempo {idea['tiempo']} · esfuerzo {idea['esfuerzo']}\n"
                      f"    ingredientes: {', '.join(idea['ingredientes'])}")
        falta = ingredientes_que_faltan(idea, ud.get("faltan"))
        if falta:
            lineas.append(f"    ⚠️ te falta: {', '.join(falta)}")
        filas.append([InlineKeyboardButton(f"{i + 1}. {idea['nombre']}", callback_data=f"ia:{i}")])
    filas.append([InlineKeyboardButton("🔄 Otras ideas", callback_data="ia")])
    ultima = [InlineKeyboardButton("Cancelar", callback_data="cancelar")]
    if ud["candidatas"]:
        ultima.insert(0, InlineKeyboardButton("« Mis platos", callback_data="ia:volver"))
    filas.append(ultima)
    return "\n".join(lineas), InlineKeyboardMarkup(filas)

# "ia" (pedir ideas u otras ideas), "ia:<indice>" (elegir una) y "ia:volver" (a los platos del catalogo)
async def boton_ideas(query, ud, datos):
    if "candidatas" not in ud or (datos not in ("ia", "ia:volver") and "ideas" not in ud):
        await query.edit_message_text("Esta consulta ha caducado. Escribe /comer para empezar otra.")
        return

    if datos == "ia":
        await query.edit_message_text("✨ Pensando ideas nuevas…")
        peticion = {c: ud[c] for c in ("momento", "hambre", "cansancio", "rapidez")}
        catalogo = [c["nombre"] for c in cargar_comidas(RUTA_COMIDAS)]
        ya_propuestos = ud.setdefault("ideas_vistas", [])
        # en un hilo aparte, para que el bot no se quede parado mientras espera la respuesta
        ideas = await asyncio.to_thread(proponer_platos, peticion, catalogo, list(ya_propuestos))
        if ideas:
            ud["ideas"] = ideas
            ya_propuestos.extend(i["nombre"] for i in ideas)
            texto, teclado = texto_y_teclado_ideas(ud)
            await query.edit_message_text(texto, reply_markup=teclado)
            return
        aviso = "Ahora no puedo proponer platos nuevos. Prueba dentro de un rato."
        if not ud["candidatas"]:
            await query.edit_message_text(aviso, reply_markup=InlineKeyboardMarkup([[BOTON_IDEAS]]))
            return
        texto, teclado = texto_y_teclado_opciones(ud)
        await query.edit_message_text(f"{aviso}\n\n{texto}", reply_markup=teclado)
        return

    if datos == "ia:volver":
        texto, teclado = texto_y_teclado_opciones(ud)
        await query.edit_message_text(texto, reply_markup=teclado)
        return

    idea = ud["ideas"][int(datos[3:])]
    plato = {c: idea[c] for c in ("nombre", "tipo", "saciedad", "tiempo", "esfuerzo", "ingredientes")}
    plato["momento"] = ud["momento"]
    historial = cargar_historial(RUTA_HISTORIAL)
    entrada = registrar_eleccion(historial, plato, date.today().isoformat(), estado="elegido")
    # el tipo cuenta para la variedad; "plato_nuevo" son los datos para guardarlo si te lo comes
    entrada["tipo"] = plato["tipo"]
    entrada["plato_nuevo"] = plato
    actualizar_historial(RUTA_HISTORIAL, historial)
    peticion = {c: ud.get(c) for c in ("momento", "hambre", "cansancio", "rapidez")}
    ud.clear()
    ud["ultima_peticion"] = peticion
    await query.edit_message_text(
        f"Apuntado: {plato['nombre']}. ¡Que aproveche!\n{idea['descripcion']}\n"
        f"Ingredientes: {', '.join(plato['ingredientes'])}\n\n"
        "Cuando te lo comas, confírmamelo (si no, te lo preguntaré más tarde) "
        "y podrás guardarlo en tu catálogo:",
        reply_markup=teclado_confirmar(entrada))

# al confirmar un plato que no esta en el catalogo: "g:si:<id>", "g:no:<id>" y "g:<gusto>:<id>"
def teclado_guardar_idea(id_eleccion):
    return InlineKeyboardMarkup([[InlineKeyboardButton("Sí, guárdalo", callback_data=f"g:si:{id_eleccion}"),
                                  InlineKeyboardButton("No", callback_data=f"g:no:{id_eleccion}")]])

async def boton_guardar_idea(query, datos):
    _, respuesta, id_eleccion = datos.split(":", 2)
    historial = cargar_historial(RUTA_HISTORIAL)
    entrada = buscar_eleccion(historial, id_eleccion)
    plato = entrada.get("plato_nuevo") if entrada else None
    if not plato:
        await query.edit_message_text("Este plato ya estaba guardado o descartado, no he cambiado nada.")
        return
    if respuesta == "si":
        botones = [InlineKeyboardButton(str(n), callback_data=f"g:{n}:{id_eleccion}") for n in range(1, 11)]
        await query.edit_message_text(f"¿Cuánto te ha gustado {plato['nombre']}? (1 = poco, 10 = muchísimo)",
                                      reply_markup=InlineKeyboardMarkup([botones[:5], botones[5:]]))
        return

    # el historial se queda con el plato en los dos casos; lo que sobra son los datos para guardarlo
    del entrada["plato_nuevo"]
    if respuesta == "no":
        actualizar_historial(RUTA_HISTORIAL, historial)
        await query.edit_message_text(f"Vale, {plato['nombre']} se queda solo en tu historial.")
        return
    comidas = cargar_comidas(RUTA_COMIDAS)
    if buscar_comida(comidas, plato["nombre"]):
        actualizar_historial(RUTA_HISTORIAL, historial)
        await query.edit_message_text(f"«{plato['nombre']}» ya estaba en el catálogo, no lo añado otra vez.")
        return
    comida = crear_comida(plato["nombre"], plato["momento"], plato["saciedad"], plato["tiempo"],
                          plato["esfuerzo"], int(respuesta), plato["ingredientes"], plato["tipo"])
    comidas.append(comida)
    guardar_comidas(RUTA_COMIDAS, comidas)
    actualizar_historial(RUTA_HISTORIAL, historial)
    await query.edit_message_text("Guardado en el catálogo (se cambia con /editar):\n\n" + resumen_nueva(comida))


# ---------- añadir comidas al catalogo ----------

TECLADO_SOLO_CANCELAR = InlineKeyboardMarkup([[InlineKeyboardButton("Cancelar", callback_data="cancelar")]])

def teclado_nueva_momento():
    botones = [InlineKeyboardButton(m.capitalize(), callback_data=f"nm:{m}") for m in MOMENTOS_VALIDOS]
    return InlineKeyboardMarkup([botones, [InlineKeyboardButton("Cancelar", callback_data="cancelar")]])

def teclado_nueva_pregunta(indice):
    _, _, textos = PREGUNTAS_NUEVA[indice]
    botones = [InlineKeyboardButton(t, callback_data=f"np:{indice}:{i + 1}") for i, t in enumerate(textos)]
    return InlineKeyboardMarkup([botones, [InlineKeyboardButton("Cancelar", callback_data="cancelar")]])

def teclado_tipos(prefijo, extra):
    botones = [InlineKeyboardButton(t.capitalize(), callback_data=f"{prefijo}{t}") for t in TIPOS]
    filas = [botones[i:i + 3] for i in range(0, len(botones), 3)]
    filas.append([extra])
    return InlineKeyboardMarkup(filas)

PREGUNTA_TIPO = "¿De qué tipo es? (sirve para no proponerte, por ejemplo, tres bocadillos seguidos)"

def teclado_nueva_gusto():
    filas = [
        [InlineKeyboardButton(str(n), callback_data=f"ng:{n}") for n in range(1, 6)],
        [InlineKeyboardButton(str(n), callback_data=f"ng:{n}") for n in range(6, 11)],
        [InlineKeyboardButton("Cancelar", callback_data="cancelar")],
    ]
    return InlineKeyboardMarkup(filas)

def resumen_nueva(nueva):
    ingredientes = nueva.get("ingredientes") or []
    return (
        f"{nueva['nombre'].capitalize()} ({nueva['momento']} · {nueva.get('tipo') or 'sin tipo'})\n"
        f"saciedad {nueva['saciedad']} · tiempo {nueva['tiempo']} · "
        f"esfuerzo {nueva['esfuerzo']} · gusto {nueva['gusto']}\n"
        f"ingredientes: {', '.join(ingredientes) if ingredientes else 'ninguno'}"
    )

# convierte "huevos, patatas y cebolla" en ["huevos", "patatas", "cebolla"]
# "ninguno" (o nada) es una lista vacia
def leer_ingredientes(texto):
    if texto.strip().lower() in ("ninguno", "ninguna", "nada", "-"):
        return []
    vistos, ingredientes = set(), []
    for cosa in separar_cosas(texto.lower()):
        if cosa not in vistos and len(cosa) <= 40:
            vistos.add(cosa)
            ingredientes.append(cosa)
    return ingredientes[:10]

PREGUNTA_INGREDIENTES = ("¿Ingredientes principales? Sepáralos con comas, por ejemplo: huevos, patatas.\n"
                         "Si no quieres ponerle, escribe «ninguno».")

# /nueva o /nueva tortilla de patatas
async def nueva(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    ud = context.user_data
    ud.clear()
    ud["nueva"] = {}
    if context.args:
        await recibir_nombre(update.message.reply_text, ud, " ".join(context.args))
    else:
        ud["esperando_nombre"] = True
        await update.message.reply_text("¿Cómo se llama la comida? Escríbeme el nombre.",
                                        reply_markup=TECLADO_SOLO_CANCELAR)

async def recibir_nombre(responder, ud, texto):
    nombre = " ".join(texto.lower().split())
    if not nombre or len(nombre) > 60:
        await responder("Escríbeme un nombre de entre 1 y 60 letras.", reply_markup=TECLADO_SOLO_CANCELAR)
        ud["esperando_nombre"] = True
        return
    existente = buscar_comida(cargar_comidas(RUTA_COMIDAS), nombre)
    if existente:
        await responder(f"«{existente['nombre']}» ya está en el catálogo ({existente['momento']}). "
                        "Escríbeme otro nombre.", reply_markup=TECLADO_SOLO_CANCELAR)
        ud["esperando_nombre"] = True
        return
    ud["esperando_nombre"] = False
    ud["nueva"] = {"nombre": nombre}
    await responder(f"Nueva comida: {nombre}.\n\n¿Para qué momento es?", reply_markup=teclado_nueva_momento())

async def boton_nueva(query, ud, datos):
    nueva = ud.get("nueva")
    if not nueva or "nombre" not in nueva:
        await query.edit_message_text("Esto ha caducado. Escribe /nueva para empezar otra vez.")
        return

    if datos.startswith("nm:"):
        nueva["momento"] = datos[3:]
        await query.edit_message_text(PREGUNTA_TIPO, reply_markup=teclado_tipos(
            "nt:", InlineKeyboardButton("Cancelar", callback_data="cancelar")))

    elif datos.startswith("nt:"):
        nueva["tipo"] = datos[3:]
        await query.edit_message_text(PREGUNTAS_NUEVA[0][1], reply_markup=teclado_nueva_pregunta(0))

    elif datos.startswith("np:"):
        _, indice, valor = datos.split(":")
        indice = int(indice)
        nueva[PREGUNTAS_NUEVA[indice][0]] = int(valor)
        if indice + 1 < len(PREGUNTAS_NUEVA):
            await query.edit_message_text(PREGUNTAS_NUEVA[indice + 1][1],
                                          reply_markup=teclado_nueva_pregunta(indice + 1))
        else:
            await query.edit_message_text("¿Cuánto te gusta? (1 = poco, 10 = muchísimo)",
                                          reply_markup=teclado_nueva_gusto())

    elif datos.startswith("ng:"):
        nueva["gusto"] = int(datos[3:])
        ud["esperando_ingredientes"] = True
        await query.edit_message_text(PREGUNTA_INGREDIENTES, reply_markup=TECLADO_SOLO_CANCELAR)

    elif datos == "nok":
        comidas = cargar_comidas(RUTA_COMIDAS)
        if buscar_comida(comidas, nueva["nombre"]):
            ud.clear()
            await query.edit_message_text(f"«{nueva['nombre']}» ya estaba en el catálogo, no la añado otra vez.")
            return
        comida = crear_comida(nueva["nombre"], nueva["momento"], nueva["saciedad"],
                              nueva["tiempo"], nueva["esfuerzo"], nueva["gusto"], nueva.get("ingredientes"),
                              nueva.get("tipo"))
        comidas.append(comida)
        guardar_comidas(RUTA_COMIDAS, comidas)
        ud.clear()
        await query.edit_message_text("Guardada en el catálogo:\n\n" + resumen_nueva(comida))

async def recibir_ingredientes_nueva(responder, ud, texto):
    nueva = ud.get("nueva") or {}
    if "gusto" not in nueva:
        ud.clear()
        await responder("Esto ha caducado. Escribe /nueva para empezar otra vez.")
        return
    ud["esperando_ingredientes"] = False
    nueva["ingredientes"] = leer_ingredientes(texto)
    teclado = InlineKeyboardMarkup([[
        InlineKeyboardButton("Guardar", callback_data="nok"),
        InlineKeyboardButton("Cancelar", callback_data="cancelar"),
    ]])
    await responder("¿La guardo así?\n\n" + resumen_nueva(nueva), reply_markup=teclado)


# ---------- despensa: lo que falta ----------

# apunta en data/despensa.json lo que falta o lo que ya tienes, y devuelve el texto de respuesta
def apuntar_en_despensa(tipo, cosas):
    despensa = cargar_despensa(RUTA_DESPENSA)
    if tipo == "falta":
        nuevos = apuntar_faltan(despensa, cosas)
        guardar_despensa(RUTA_DESPENSA, despensa)
        if nuevos:
            texto = "Apuntado que falta: " + ", ".join(nuevos) + "."
        else:
            texto = "Ya lo tenía apuntado como que falta."
        return texto + "\nCuando lo compres, dime «ya tengo …» o usa /tengo."
    if [c.lower() for c in cosas] in (["todo"], ["de todo"]):
        quitados = list(despensa["faltan"])
        despensa["faltan"] = []
    else:
        quitados = apuntar_tengo(despensa, cosas)
    guardar_despensa(RUTA_DESPENSA, despensa)
    if not quitados:
        return "No tenía apuntado que faltara eso. Mira lo que falta con /despensa."
    texto = "Perfecto, ya hay: " + ", ".join(quitados) + "."
    if despensa["faltan"]:
        texto += "\nSigue faltando: " + ", ".join(despensa["faltan"]) + "."
    return texto

async def falta(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    cosas = separar_cosas(" ".join(context.args).lower())
    if not cosas:
        await update.message.reply_text("Escribe lo que falta así: /falta huevos, leche\n"
                                        "(o dímelo normal: «se acabaron los huevos»)")
        return
    await update.message.reply_text(apuntar_en_despensa("falta", cosas))

def teclado_tengo(faltan):
    filas = [[InlineKeyboardButton(f"Ya hay {f}", callback_data=f"t:{i}")] for i, f in enumerate(faltan)]
    filas.append([InlineKeyboardButton("Ya hay de todo", callback_data="t:todo"),
                  InlineKeyboardButton("Cerrar", callback_data="cancelar")])
    return InlineKeyboardMarkup(filas)

async def tengo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    cosas = separar_cosas(" ".join(context.args).lower())
    if cosas:
        await update.message.reply_text(apuntar_en_despensa("tengo", cosas))
        return
    faltan = cargar_despensa(RUTA_DESPENSA)["faltan"]
    if not faltan:
        await update.message.reply_text("No tengo apuntado que falte nada.")
        return
    await update.message.reply_text("¿Qué has comprado?", reply_markup=teclado_tengo(faltan))

# botones de /tengo: "t:3" (el ingrediente numero 3 de la lista) o "t:todo"
async def boton_tengo(query, datos):
    despensa = cargar_despensa(RUTA_DESPENSA)
    if datos == "t:todo":
        respuesta = apuntar_en_despensa("tengo", ["todo"])
        await query.edit_message_text(respuesta)
        return
    indice = int(datos[2:])
    if indice >= len(despensa["faltan"]):
        await query.edit_message_text("La lista ha cambiado. Escribe /tengo otra vez.")
        return
    apuntar_en_despensa("tengo", [despensa["faltan"][indice]])
    faltan = cargar_despensa(RUTA_DESPENSA)["faltan"]
    if faltan:
        await query.edit_message_text("Apuntado. ¿Algo más?", reply_markup=teclado_tengo(faltan))
    else:
        await query.edit_message_text("Apuntado. Ya no falta nada.")

async def ver_despensa(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    faltan = cargar_despensa(RUTA_DESPENSA)["faltan"]
    if not faltan:
        await update.message.reply_text("No tengo apuntado que falte nada.\n"
                                        "Si se acaba algo, dímelo: «se acabaron los huevos» o /falta huevos.")
        return
    await update.message.reply_text("Falta:\n" + "\n".join(f"  · {f}" for f in faltan) +
                                    "\n\n/compra para ver qué conviene comprar · /tengo cuando lo compres")

def texto_compra(comidas, faltan):
    if not faltan:
        return "No falta nada, no hay que comprar. 🎉"
    lineas = ["Lista de la compra (primero lo que más platos desbloquea):\n"]
    for ingrediente, platos in lista_compra(comidas, faltan):
        if platos:
            n = len(platos)
            lineas.append(f"· {ingrediente} — {n} {'plato' if n == 1 else 'platos'} ({', '.join(platos)})")
        else:
            lineas.append(f"· {ingrediente} — ningún plato del catálogo")
    return "\n".join(lineas)

async def compra(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    texto = texto_compra(cargar_comidas(RUTA_COMIDAS), cargar_despensa(RUTA_DESPENSA)["faltan"])
    await update.message.reply_text(texto)


# ---------- /editar: cambiar cualquier dato de un plato ----------

# (campo, texto del boton, como se pide el valor)
CAMPOS_EDITAR = [
    ("nombre", "Nombre", "texto"),
    ("momento", "Momento", "botones"),
    ("tipo", "Tipo", "botones"),
    ("saciedad", "Cuánto llena", "botones"),
    ("tiempo", "Tiempo", "botones"),
    ("esfuerzo", "Esfuerzo", "botones"),
    ("gusto", "Gusto", "botones"),
    ("ingredientes", "Ingredientes", "texto"),
]

def teclado_campos_editar():
    botones = [InlineKeyboardButton(texto, callback_data=f"ed:c:{campo}") for campo, texto, _ in CAMPOS_EDITAR]
    filas = [botones[i:i + 2] for i in range(0, len(botones), 2)]
    filas.append([InlineKeyboardButton("Guardar", callback_data="ed:ok"),
                  InlineKeyboardButton("Cancelar", callback_data="cancelar")])
    return InlineKeyboardMarkup(filas)

def menu_editar(ud, aviso=""):
    texto = aviso + "Editando:\n\n" + resumen_nueva(ud["editar"]["plato"]) + \
        "\n\n¿Qué quieres cambiar? Cuando acabes, pulsa Guardar."
    return texto, teclado_campos_editar()

def teclado_valor_editar(campo):
    if campo == "tipo":
        return teclado_tipos("ed:v:tipo:", InlineKeyboardButton("Volver", callback_data="ed:menu"))
    if campo == "momento":
        valores = [(m, m.capitalize()) for m in MOMENTOS_VALIDOS]
    elif campo == "gusto":
        valores = [(n, str(n)) for n in range(1, 11)]
    else:
        valores = [(n, t) for n, t in zip((1, 2, 3), ("Poco", "Normal", "Mucho"))]
    botones = [InlineKeyboardButton(t, callback_data=f"ed:v:{campo}:{v}") for v, t in valores]
    filas = [botones[i:i + 5] for i in range(0, len(botones), 5)]
    filas.append([InlineKeyboardButton("Volver", callback_data="ed:menu")])
    return InlineKeyboardMarkup(filas)

PREGUNTAS_EDITAR = {
    "momento": "¿Para qué momento es?",
    "tipo": PREGUNTA_TIPO,
    "saciedad": "¿Cuánto llena?",
    "tiempo": "¿Cuánto tiempo lleva prepararla?",
    "esfuerzo": "¿Cuánto esfuerzo cuesta?",
    "gusto": "¿Cuánto te gusta? (1 = poco, 10 = muchísimo)",
    "nombre": "Escríbeme el nombre nuevo.",
    "ingredientes": "Escríbeme la lista de ingredientes entera, separada por comas (o «ninguno»).",
}

async def editar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    context.user_data.clear()
    botones = [InlineKeyboardButton(m.capitalize(), callback_data=f"ed:m:{m}") for m in MOMENTOS_VALIDOS]
    teclado = InlineKeyboardMarkup([botones, [InlineKeyboardButton("Cancelar", callback_data="cancelar")]])
    await update.message.reply_text("¿De qué momento es el plato que quieres cambiar?", reply_markup=teclado)

# botones de /editar:
# "ed:m:cena" momento · "ed:x:4" plato · "ed:c:gusto" campo · "ed:v:gusto:9" valor
# "ed:menu" volver al menu · "ed:ok" guardar
async def boton_editar(query, ud, datos):
    if datos.startswith("ed:m:"):
        comidas = cargar_comidas(RUTA_COMIDAS)
        momento = datos[5:]
        delmomento = sorted((c["nombre"], i) for i, c in enumerate(comidas) if c["momento"] == momento)
        if not delmomento:
            await query.edit_message_text(f"No hay comidas de {momento} en el catálogo.")
            return
        filas = [[InlineKeyboardButton(nombre, callback_data=f"ed:x:{i}")] for nombre, i in delmomento]
        filas.append([InlineKeyboardButton("Cancelar", callback_data="cancelar")])
        await query.edit_message_text("¿Qué plato?", reply_markup=InlineKeyboardMarkup(filas))
        return

    if datos.startswith("ed:x:"):
        comidas = cargar_comidas(RUTA_COMIDAS)
        indice = int(datos[5:])
        if indice >= len(comidas):
            await query.edit_message_text("El catálogo ha cambiado. Prueba otra vez con /editar.")
            return
        # se trabaja sobre una copia: no se guarda nada hasta pulsar Guardar
        ud["editar"] = {"original": comidas[indice]["nombre"], "plato": json.loads(json.dumps(comidas[indice]))}
        texto, teclado = menu_editar(ud)
        await query.edit_message_text(texto, reply_markup=teclado)
        return

    if "editar" not in ud:
        await query.edit_message_text("Esto ha caducado. Escribe /editar para empezar otra vez.")
        return
    plato = ud["editar"]["plato"]

    if datos.startswith("ed:c:"):
        campo = datos[5:]
        if campo in ("nombre", "ingredientes"):
            ud["editar_texto"] = campo
            await query.edit_message_text(PREGUNTAS_EDITAR[campo], reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("Volver", callback_data="ed:menu")]]))
        else:
            await query.edit_message_text(PREGUNTAS_EDITAR[campo], reply_markup=teclado_valor_editar(campo))

    elif datos.startswith("ed:v:"):
        _, _, campo, valor = datos.split(":", 3)
        plato[campo] = valor if campo in ("momento", "tipo") else int(valor)
        texto, teclado = menu_editar(ud)
        await query.edit_message_text(texto, reply_markup=teclado)

    elif datos == "ed:menu":
        ud.pop("editar_texto", None)
        texto, teclado = menu_editar(ud)
        await query.edit_message_text(texto, reply_markup=teclado)

    elif datos == "ed:ok":
        texto = guardar_edicion(ud["editar"]["original"], plato)
        ud.clear()
        await query.edit_message_text(texto)

async def recibir_texto_editar(responder, ud, texto):
    campo = ud.pop("editar_texto")
    if "editar" not in ud:
        await responder("Esto ha caducado. Escribe /editar para empezar otra vez.")
        return
    plato = ud["editar"]["plato"]
    aviso = ""
    if campo == "nombre":
        nombre = " ".join(texto.lower().split())
        otro = buscar_comida(cargar_comidas(RUTA_COMIDAS), nombre)
        if not nombre or len(nombre) > 60:
            aviso = "El nombre tiene que tener entre 1 y 60 letras; no lo he cambiado.\n\n"
        elif otro and otro["nombre"] != ud["editar"]["original"]:
            aviso = f"Ya hay otro plato que se llama «{nombre}»; no lo he cambiado.\n\n"
        else:
            plato["nombre"] = nombre
    else:
        lista = leer_ingredientes(texto)
        if lista:
            plato["ingredientes"] = lista
        else:
            plato.pop("ingredientes", None)
    texto_menu, teclado = menu_editar(ud, aviso)
    await responder(texto_menu, reply_markup=teclado)

# guarda el plato editado; si ha cambiado de nombre, tambien el historial y los gustos aprendidos
def guardar_edicion(original, plato):
    comidas = cargar_comidas(RUTA_COMIDAS)
    actual = buscar_comida(comidas, original)
    if actual is None:
        return "No encuentro ese plato (¿lo has borrado?). No he guardado nada."
    otro = buscar_comida(comidas, plato["nombre"])
    if otro is not None and otro is not actual:
        return f"Ya hay otro plato que se llama «{plato['nombre']}». No he guardado nada."
    comidas[comidas.index(actual)] = plato
    guardar_comidas(RUTA_COMIDAS, comidas)
    texto = "Guardado:\n\n" + resumen_nueva(plato)
    if plato["nombre"] != original:
        historial = cargar_historial(RUTA_HISTORIAL)
        preferencias = cargar_preferencias(RUTA_PREFERENCIAS)
        renombrar_en_datos(historial, preferencias, original, plato["nombre"])
        actualizar_historial(RUTA_HISTORIAL, historial)
        guardar_preferencias(RUTA_PREFERENCIAS, preferencias)
        texto += f"\n\nHe pasado tu historial y tus gustos de «{original}» al nombre nuevo."
    return texto


# ---------- /ingredientes: ver y cambiar los ingredientes de un plato ----------

async def ver_ingredientes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    context.user_data.clear()
    botones = [InlineKeyboardButton(m.capitalize(), callback_data=f"i:m:{m}") for m in MOMENTOS_VALIDOS]
    teclado = InlineKeyboardMarkup([botones, [InlineKeyboardButton("Cancelar", callback_data="cancelar")]])
    await update.message.reply_text("¿De qué momento es el plato?", reply_markup=teclado)

# botones de /ingredientes: "i:m:cena" (momento), "i:x:4" (plato numero 4)
async def boton_ingredientes(query, ud, datos):
    comidas = cargar_comidas(RUTA_COMIDAS)
    if datos.startswith("i:m:"):
        momento = datos[4:]
        delmomento = sorted((c["nombre"], i) for i, c in enumerate(comidas) if c["momento"] == momento)
        if not delmomento:
            await query.edit_message_text(f"No hay comidas de {momento} en el catálogo.")
            return
        filas = [[InlineKeyboardButton(nombre, callback_data=f"i:x:{i}")] for nombre, i in delmomento]
        filas.append([InlineKeyboardButton("Cancelar", callback_data="cancelar")])
        await query.edit_message_text("¿De qué plato?", reply_markup=InlineKeyboardMarkup(filas))
    elif datos.startswith("i:x:"):
        indice = int(datos[4:])
        if indice >= len(comidas):
            await query.edit_message_text("El catálogo ha cambiado. Prueba otra vez con /ingredientes.")
            return
        comida = comidas[indice]
        ud["editando_ingredientes"] = comida["nombre"]
        actuales = comida.get("ingredientes") or []
        await query.edit_message_text(
            f"{comida['nombre'].capitalize()}: {', '.join(actuales) if actuales else 'sin ingredientes'}.\n\n"
            "Escríbeme la lista nueva entera, separada por comas (o «ninguno»).",
            reply_markup=TECLADO_SOLO_CANCELAR)

async def recibir_ingredientes_editar(responder, ud, texto):
    nombre = ud.pop("editando_ingredientes")
    comidas = cargar_comidas(RUTA_COMIDAS)
    comida = buscar_comida(comidas, nombre)
    if not comida:
        await responder("No encuentro ese plato. Prueba otra vez con /ingredientes.")
        return
    lista = leer_ingredientes(texto)
    if lista:
        comida["ingredientes"] = lista
    else:
        comida.pop("ingredientes", None)
    guardar_comidas(RUTA_COMIDAS, comidas)
    await responder(f"Guardado. {nombre.capitalize()}: {', '.join(lista) if lista else 'sin ingredientes'}.")


# ---------- ver y borrar comidas del catalogo ----------

# flecha si el bot ha aprendido que un plato te gusta mas (↑) o menos (↓) de lo que pusiste
def flecha_preferencia(ajuste):
    if ajuste >= 0.5:
        return " ↑"
    if ajuste <= -0.5:
        return " ↓"
    return ""

def texto_platos(comidas, preferencias=None):
    preferencias = preferencias or {}
    lineas = []
    for momento in MOMENTOS_VALIDOS:
        nombres = sorted(c["nombre"] for c in comidas if c["momento"] == momento)
        lineas.append(f"{momento.capitalize()} ({len(nombres)}):")
        lineas.extend(f"  · {n}{flecha_preferencia(preferencias.get(n, 0))}" for n in nombres)
        lineas.append("")
    lineas.append("↑ / ↓: te gusta más / menos de lo que pusiste (lo aprendo de lo que eliges)")
    lineas.append("/nueva para añadir · /borrar para quitar")
    return "\n".join(lineas)

async def platos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    texto = texto_platos(cargar_comidas(RUTA_COMIDAS), cargar_preferencias(RUTA_PREFERENCIAS))
    await update.message.reply_text(texto)


# ---------- /semana ----------

DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

def texto_semana(historial, fecha_hoy):
    dias, top = resumen_semana(historial, fecha_hoy)
    if not dias:
        return "No has apuntado nada en los últimos 7 días. Cuando elijas una comida con /comer, aparecerá aquí."
    lineas = ["Lo que has comido estos 7 días:\n"]
    for fecha, entradas in dias:
        dia = date.fromisoformat(fecha)
        lineas.append(f"{DIAS_SEMANA[dia.weekday()].capitalize()} {dia.day}/{dia.month}")
        lineas.extend(f"  · {e['momento']}: {e['nombre_comida']}"
                      f"{' (sin confirmar)' if estado_de(e) == 'elegido' else ''}" for e in entradas)
    lineas.append("\nLo que más repites (últimos 30 días):")
    lineas.extend(f"  {i + 1}. {nombre} ({veces} {'vez' if veces == 1 else 'veces'})"
                  for i, (nombre, veces) in enumerate(top))
    return "\n".join(lineas)

async def semana(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    historial = cargar_historial(RUTA_HISTORIAL)
    await update.message.reply_text(texto_semana(historial, date.today().isoformat()))

async def borrar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    context.user_data.clear()
    botones = [InlineKeyboardButton(m.capitalize(), callback_data=f"b:m:{m}") for m in MOMENTOS_VALIDOS]
    teclado = InlineKeyboardMarkup([botones, [InlineKeyboardButton("Cancelar", callback_data="cancelar")]])
    await update.message.reply_text("¿De qué momento es la comida que quieres borrar?", reply_markup=teclado)

# botones de /borrar: "b:m:cena" (momento), "b:x:4" (comida numero 4), "b:si" (confirmar)
async def boton_borrar(query, ud, datos):
    comidas = cargar_comidas(RUTA_COMIDAS)

    if datos.startswith("b:m:"):
        momento = datos[4:]
        delmomento = sorted((c["nombre"], i) for i, c in enumerate(comidas) if c["momento"] == momento)
        if not delmomento:
            await query.edit_message_text(f"No hay comidas de {momento} en el catálogo.")
            return
        filas = [[InlineKeyboardButton(nombre, callback_data=f"b:x:{i}")] for nombre, i in delmomento]
        filas.append([InlineKeyboardButton("Cancelar", callback_data="cancelar")])
        await query.edit_message_text("¿Cuál borro?", reply_markup=InlineKeyboardMarkup(filas))

    elif datos.startswith("b:x:"):
        indice = int(datos[4:])
        if indice >= len(comidas):
            await query.edit_message_text("El catálogo ha cambiado. Prueba otra vez con /borrar.")
            return
        # se guarda el nombre (no la posicion) para borrar justo la que se ha confirmado
        ud["borrar"] = comidas[indice]["nombre"]
        teclado = InlineKeyboardMarkup([[
            InlineKeyboardButton("Sí, borrar", callback_data="b:si"),
            InlineKeyboardButton("Cancelar", callback_data="cancelar"),
        ]])
        await query.edit_message_text(f"¿Seguro que borro «{ud['borrar']}»?", reply_markup=teclado)

    elif datos == "b:si":
        nombre = ud.pop("borrar", None)
        restantes = quitar_comida(comidas, nombre) if nombre else None
        if restantes is None:
            await query.edit_message_text("No he encontrado esa comida. Prueba otra vez con /borrar.")
            return
        guardar_comidas(RUTA_COMIDAS, restantes)
        await query.edit_message_text(f"He borrado «{nombre}» del catálogo.")


# ---------- elegido / comido ----------

def teclado_confirmar(entrada):
    id_eleccion = entrada["elegido_en"]
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Me lo he comido", callback_data=f"c:si:{id_eleccion}"),
        InlineKeyboardButton("❌ Al final no", callback_data=f"c:no:{id_eleccion}"),
    ]])

# botones "c:si:<id>", "c:no:<id>" y "c:otra" (recomendar otra cosa)
async def boton_confirmar(query, ud, datos):
    if datos == "c:otra":
        peticion = ud.get("ultima_peticion")
        if not peticion or not peticion.get("momento"):
            await query.edit_message_text("Escribe /comer o dime cómo estás y te recomiendo otra cosa.")
            return
        ud.clear()
        ud.update(peticion)
        await preguntar_o_recomendar(query.edit_message_text, ud)
        return

    _, respuesta, id_eleccion = datos.split(":", 2)
    historial = cargar_historial(RUTA_HISTORIAL)
    if respuesta == "si":
        entrada = confirmar_comido(historial, id_eleccion)
        if entrada is None:
            await query.edit_message_text("Esa elección ya no está en el historial.")
            return
        actualizar_historial(RUTA_HISTORIAL, historial)
        texto = f"✅ Anotado: te has comido {entrada['nombre_comida']}."
        if entrada.get("plato_nuevo"):
            await query.edit_message_text(f"{texto}\n\n¿Lo guardo en tu catálogo para otras veces?",
                                          reply_markup=teclado_guardar_idea(id_eleccion))
            return
        await query.edit_message_text(texto)
        return

    entrada = quitar_eleccion(historial, id_eleccion)
    if entrada is None:
        await query.edit_message_text("Ya estaba confirmado o quitado, no he cambiado nada.")
        return
    actualizar_historial(RUTA_HISTORIAL, historial)
    # se deshace lo que subio en tus gustos al elegirlo (los platos de Gemini no suben al elegirlos)
    if not entrada.get("plato_nuevo"):
        preferencias = cargar_preferencias(RUTA_PREFERENCIAS)
        ajustar_preferencia(preferencias, entrada["nombre_comida"], -AJUSTE_ELEGIR)
        guardar_preferencias(RUTA_PREFERENCIAS, preferencias)
    teclado = InlineKeyboardMarkup([[InlineKeyboardButton("¿Te recomiendo otra cosa?", callback_data="c:otra")]])
    await query.edit_message_text(f"Vale, quito {entrada['nombre_comida']} del historial.", reply_markup=teclado)

def cuando_fue(entrada, hoy):
    dias = (hoy - date.fromisoformat(entrada["fecha"])).days
    cuando = {0: "hoy", 1: "ayer"}.get(dias, f"el {date.fromisoformat(entrada['fecha']).day}/"
                                             f"{date.fromisoformat(entrada['fecha']).month}")
    momento = {"desayuno": "en el desayuno", "comida": "en la comida", "cena": "en la cena"}.get(
        entrada["momento"], "")
    return f"{cuando} {momento}".strip()

# antes de atender cualquier mensaje: da por comido lo que lleva mas de 48 h sin confirmar
# y pregunta (una sola vez por plato) por lo que lleva mas de 3 h
async def revisar_pendientes(chat_id, bot_telegram):
    historial = cargar_historial(RUTA_HISTORIAL)
    ahora = datetime.now()
    cambiado = dar_por_comidos(historial, ahora) > 0
    pendientes = pendientes_de_preguntar(historial, ahora)
    for entrada in pendientes:
        entrada["preguntado"] = True
    if cambiado or pendientes:
        actualizar_historial(RUTA_HISTORIAL, historial)
    hoy = date.today()
    for entrada in pendientes:
        await bot_telegram.send_message(
            chat_id, f"Una cosa antes: ¿te comiste {entrada['nombre_comida']} ({cuando_fue(entrada, hoy)})?",
            reply_markup=teclado_confirmar(entrada))

async def revisar_pendientes_al_escribir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat is None or update.effective_chat.id != cargar_config()["dueno"]:
        return
    await revisar_pendientes(update.effective_chat.id, context.bot)


# ---------- avisos diarios ----------

HORAS_TIPICAS = ["08:30", "14:00", "21:00"]
DEL_MOMENTO = {"desayuno": "del desayuno", "comida": "de la comida", "cena": "de la cena"}
PARA_MOMENTO = {"desayuno": "para el desayuno", "comida": "para la comida", "cena": "para la cena"}

# al llegar la hora: el momento se deduce de la hora del aviso
# (antes de las 12 desayuno, antes de las 18 comida, despues cena)
# y se empieza directamente por la primera pregunta
async def enviar_aviso(context: ContextTypes.DEFAULT_TYPE):
    chat_id = context.job.chat_id
    await revisar_pendientes(chat_id, context.bot)
    momento = momento_por_hora(int(context.job.data.split(":")[0]))
    ud = context.user_data
    ud.clear()
    ud.update({"momento": momento, "hambre": None, "cansancio": None, "rapidez": None})

    async def responder(texto, reply_markup=None):
        await context.bot.send_message(chat_id, texto, reply_markup=reply_markup)

    prefijo = (f"¿Qué comemos? Es hora {DEL_MOMENTO[momento]}.\n"
               "(Si prefieres, escríbeme cómo estás, por ejemplo «algo rápido, mucha hambre»).\n\n")
    await preguntar_o_recomendar(responder, ud, prefijo)

def programar_aviso(application, chat_id, hora_texto):
    horas, minutos = map(int, hora_texto.split(":"))
    application.job_queue.run_daily(
        enviar_aviso,
        time(horas, minutos, tzinfo=ZONA_HORARIA),
        chat_id=chat_id,
        user_id=chat_id,  # en un chat privado es la misma persona: asi el aviso usa tus datos de la conversacion
        name=f"aviso-{hora_texto}",
        data=hora_texto,
    )

# guarda y programa un aviso; devuelve el texto de respuesta
def crear_aviso(application, chat_id, hora_texto):
    config = cargar_config()
    if hora_texto in config["avisos"]:
        return f"Ya tenías un aviso a las {hora_texto}."
    config["avisos"].append(hora_texto)
    config["avisos"].sort()
    guardar_config(config)
    programar_aviso(application, chat_id, hora_texto)
    momento = momento_por_hora(int(hora_texto.split(":")[0]))
    return f"Hecho. Te escribiré todos los días a las {hora_texto} {PARA_MOMENTO[momento]}."

async def aviso(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    if not context.args:
        botones = [InlineKeyboardButton(h, callback_data=f"a:{h}") for h in HORAS_TIPICAS]
        teclado = InlineKeyboardMarkup([botones, [InlineKeyboardButton("Cancelar", callback_data="cancelar")]])
        await update.message.reply_text("¿A qué hora te aviso cada día?\n"
                                        "Elige una o escribe /aviso HH:MM para otra hora (por ejemplo /aviso 13:30).",
                                        reply_markup=teclado)
        return
    hora_texto = leer_hora(" ".join(context.args))
    if hora_texto is None:
        await update.message.reply_text("No entiendo esa hora. Escríbela así: /aviso 21:00 (también vale 8.30 u 08h30).")
        return
    await update.message.reply_text(crear_aviso(context.application, update.effective_chat.id, hora_texto))

def texto_y_teclado_avisos(lista):
    if not lista:
        return "No tienes avisos. Crea uno con /aviso", None
    texto = "Tus avisos diarios:\n" + "\n".join(
        f"  · {h} ({momento_por_hora(int(h.split(':')[0]))})" for h in lista)
    filas = [[InlineKeyboardButton(f"Quitar {h}", callback_data=f"q:{h}")] for h in lista]
    filas.append([InlineKeyboardButton("Cerrar", callback_data="cancelar")])
    return texto, InlineKeyboardMarkup(filas)

async def avisos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    texto, teclado = texto_y_teclado_avisos(cargar_config()["avisos"])
    await update.message.reply_text(texto, reply_markup=teclado)

# boton "Quitar HH:MM" de /avisos: quita solo ese aviso
async def quitar_un_aviso(query, application, hora_texto):
    config = cargar_config()
    if hora_texto in config["avisos"]:
        config["avisos"].remove(hora_texto)
        guardar_config(config)
    for job in application.job_queue.get_jobs_by_name(f"aviso-{hora_texto}"):
        job.schedule_removal()
    texto, teclado = texto_y_teclado_avisos(config["avisos"])
    await query.edit_message_text(f"Quitado el aviso de las {hora_texto}.\n\n" + texto, reply_markup=teclado)

async def quitar_avisos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not es_dueno(update):
        return
    for job in context.application.job_queue.jobs():
        job.schedule_removal()
    config = cargar_config()
    config["avisos"] = []
    guardar_config(config)
    await update.message.reply_text("He borrado todos los avisos.")

# al arrancar, vuelve a programar los avisos guardados
async def al_arrancar(application):
    config = cargar_config()
    if config["dueno"] is not None:
        for hora_texto in config["avisos"]:
            programar_aviso(application, config["dueno"], hora_texto)


def main():
    if not RUTA_TOKEN.exists():
        print(f"Falta el archivo {RUTA_TOKEN} con el token de BotFather.")
        return
    token = RUTA_TOKEN.read_text(encoding="utf-8").strip()

    application = Application.builder().token(token).post_init(al_arrancar).build()
    # grupo -1: se ejecuta antes que los demas y no los bloquea
    application.add_handler(MessageHandler(filters.TEXT, revisar_pendientes_al_escribir), group=-1)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("comer", comer))
    application.add_handler(CommandHandler("nueva", nueva))
    application.add_handler(CommandHandler("platos", platos))
    application.add_handler(CommandHandler("borrar", borrar))
    application.add_handler(CommandHandler("cancelar", cancelar))
    application.add_handler(CommandHandler("semana", semana))
    application.add_handler(CommandHandler("falta", falta))
    application.add_handler(CommandHandler("tengo", tengo))
    application.add_handler(CommandHandler("despensa", ver_despensa))
    application.add_handler(CommandHandler("compra", compra))
    application.add_handler(CommandHandler("ingredientes", ver_ingredientes))
    application.add_handler(CommandHandler("editar", editar))
    application.add_handler(CommandHandler("aviso", aviso))
    application.add_handler(CommandHandler("avisos", avisos))
    application.add_handler(CommandHandler("quitaravisos", quitar_avisos))
    application.add_handler(CallbackQueryHandler(boton))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, texto_libre))

    print("Bot en marcha. Pulsa Ctrl+C para pararlo.")
    application.run_polling()


if __name__ == "__main__":
    main()
