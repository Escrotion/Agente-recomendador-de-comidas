import json
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

# las rutas se calculan a partir de la carpeta donde esta este archivo,
# asi el programa funciona aunque se ejecute desde otra carpeta
CARPETA_BASE = Path(__file__).resolve().parent
RUTA_COMIDAS = CARPETA_BASE / "data" / "comidas.json"
RUTA_HISTORIAL = CARPETA_BASE / "data" / "historial.json"
RUTA_PREFERENCIAS = CARPETA_BASE / "data" / "preferencias.json"
RUTA_DESPENSA = CARPETA_BASE / "data" / "despensa.json"
DIAS_MINIMOS = 3
# aprendizaje de gustos: cuanto sube un plato al elegirlo, cuanto baja al descartarlo
# y hasta donde puede llegar el ajuste
AJUSTE_ELEGIR = 0.3
AJUSTE_DESCARTAR = -0.1
AJUSTE_MAXIMO = 2
# variedad: cada plato tiene un "tipo" (bocadillo, pasta...) y se restan estos puntos
# por cada vez que has comido OTRO plato de ese mismo tipo en los ultimos DIAS_MINIMOS dias
TIPOS = ["bocadillo", "tostada", "pasta", "arroz", "carne", "pescado", "legumbre", "huevo", "pizza",
         "dulce", "otro"]
PENALIZACION_TIPO = 1.5
# elegido / comido: al elegir un plato queda "elegido" hasta que confirmas que te lo has comido.
# Pasadas estas horas sin confirmar se te pregunta una vez; pasadas las otras, se da por comido.
HORAS_PARA_PREGUNTAR = 3
HORAS_PARA_DAR_POR_COMIDO = 48
MOMENTOS_VALIDOS = ["desayuno", "comida", "cena"]
NUM_OPCIONES = 3

# funcion que carga las comidas del archivo .json
# "ruta" es la ruta donde se encuentra el listado de comidas
def cargar_comidas(ruta):
    with open(ruta, "r", encoding="utf-8") as f:
        comidas = json.load(f)
        return comidas

# funcion que guarda datos en un archivo .json de forma segura:
# primero escribe un archivo temporal y luego lo cambia por el bueno,
# asi si algo falla a medias no se pierde el archivo
def guardar_json(ruta, datos, indent=2):
    ruta = Path(ruta)
    temporal = ruta.with_suffix(".tmp")
    with open(temporal, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=indent)
    temporal.replace(ruta)

# funcion que guarda el catalogo de comidas en el archivo .json
def guardar_comidas(ruta, comidas):
    guardar_json(ruta, comidas, indent=4)

# ---------- aprendizaje de gustos ----------
# data/preferencias.json guarda un ajuste por plato: {"lasaña": 0.6, "fajitas": -0.2}
# el "gusto" que pusiste en comidas.json no se toca nunca

def cargar_preferencias(ruta):
    if not Path(ruta).exists():
        return {}
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)

def guardar_preferencias(ruta, preferencias):
    guardar_json(ruta, preferencias)

# suma "cambio" al ajuste de un plato, sin pasarse de los limites
def ajustar_preferencia(preferencias, nombre, cambio):
    nuevo = preferencias.get(nombre, 0) + cambio
    nuevo = max(-AJUSTE_MAXIMO, min(AJUSTE_MAXIMO, nuevo))
    preferencias[nombre] = round(nuevo, 2)

# el gusto que se usa al puntuar: el tuyo mas lo aprendido, entre 1 y 10
def gusto_efectivo(comida, preferencias=None):
    ajuste = (preferencias or {}).get(comida["nombre"], 0)
    return max(1, min(10, comida["gusto"] + ajuste))

# ---------- ingredientes y despensa ----------
# cada plato puede tener "ingredientes": ["huevos", "patatas"] (solo los importantes)
# data/despensa.json guarda solo lo que FALTA: {"faltan": ["huevos"]}

# convierte un ingrediente en una clave para comparar:
# minusculas, sin tildes, sin espacios de mas y en singular simple
# ("Huevos" = "huevo", "Jamón York" = "jamon york", "patatas" = "patata")
def clave_ingrediente(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    palabras = texto.split()
    return " ".join(p[:-1] if len(p) > 3 and p.endswith("s") else p for p in palabras)

def cargar_despensa(ruta):
    if not Path(ruta).exists():
        return {"faltan": []}
    with open(ruta, "r", encoding="utf-8") as f:
        return json.load(f)

def guardar_despensa(ruta, despensa):
    guardar_json(ruta, despensa)

# apunta ingredientes como que faltan; devuelve los que eran nuevos
def apuntar_faltan(despensa, ingredientes):
    nuevos = []
    claves = {clave_ingrediente(i) for i in despensa["faltan"]}
    for ingrediente in ingredientes:
        if clave_ingrediente(ingrediente) not in claves:
            despensa["faltan"].append(ingrediente)
            claves.add(clave_ingrediente(ingrediente))
            nuevos.append(ingrediente)
    return nuevos

# quita ingredientes de la lista de lo que falta; devuelve los que se han quitado
def apuntar_tengo(despensa, ingredientes):
    quitar = {clave_ingrediente(i) for i in ingredientes}
    quitados = [i for i in despensa["faltan"] if clave_ingrediente(i) in quitar]
    despensa["faltan"] = [i for i in despensa["faltan"] if clave_ingrediente(i) not in quitar]
    return quitados

# ingredientes de un plato que estan en la lista de lo que falta
def ingredientes_que_faltan(comida, faltan):
    claves = {clave_ingrediente(i) for i in faltan or []}
    return [i for i in comida.get("ingredientes", []) if clave_ingrediente(i) in claves]

# lista de la compra: lo que falta y cuantos platos se desbloquean al comprarlo
# devuelve [(ingrediente, [platos que lo usan])], primero lo que mas platos desbloquea
def lista_compra(comidas, faltan):
    lista = []
    for ingrediente in faltan:
        clave = clave_ingrediente(ingrediente)
        platos = [c["nombre"] for c in comidas
                  if clave in {clave_ingrediente(i) for i in c.get("ingredientes", [])}]
        lista.append((ingrediente, platos))
    lista.sort(key=lambda x: (-len(x[1]), clave_ingrediente(x[0])))
    return lista

# funcion que busca una comida por nombre (sin importar mayusculas ni espacios de mas)
# devuelve la comida si existe o None si no
def buscar_comida(comidas, nombre):
    nombre = " ".join(nombre.lower().split())
    for comida in comidas:
        if comida["nombre"].lower() == nombre:
            return comida
    return None

# funcion que devuelve el catalogo sin la comida de ese nombre
# si no estaba, devuelve None (asi se sabe que no se ha borrado nada)
def quitar_comida(comidas, nombre):
    restantes = [c for c in comidas if c["nombre"] != nombre]
    if len(restantes) == len(comidas):
        return None
    return restantes

# cuando un plato cambia de nombre, el historial y los gustos aprendidos
# siguen apuntando al nombre viejo: esta funcion los pasa al nombre nuevo
def renombrar_en_datos(historial, preferencias, viejo, nuevo):
    for entrada in historial:
        if entrada["nombre_comida"] == viejo:
            entrada["nombre_comida"] = nuevo
    if viejo in preferencias:
        preferencias[nuevo] = preferencias.pop(viejo)

# funcion que crea el diccionario de una comida nueva con el mismo formato que el catalogo
def crear_comida(nombre, momento, saciedad, tiempo, esfuerzo, gusto, ingredientes=None, tipo=None):
    comida = {
        "nombre": " ".join(nombre.lower().split()),
        "momento": momento,
        "saciedad": saciedad,
        "tiempo": tiempo,
        "esfuerzo": esfuerzo,
        "gusto": gusto,
    }
    if tipo:
        comida["tipo"] = tipo
    if ingredientes:
        comida["ingredientes"] = ingredientes
    return comida

# funcion que carga el historial del archivo .json
# si el archivo no existe todavia, se empieza con un historial vacio
# "ruta" es la ruta donde se encuentra el historial
def cargar_historial(ruta):
    if not Path(ruta).exists():
        return []
    with open(ruta, "r", encoding="utf-8") as f:
        historial = json.load(f)
        return historial

# funcion que actualiza el historial del archivo .json
# "ruta" es la ruta donde se encuentra el historial
# "historial" es el fichero con el historial de comidas
def actualizar_historial(ruta, historial):
    guardar_json(ruta, historial)

# funcion que imprime por pantalla la informacion relacionada con una comida
# "comida" es el diccionario del que se lee
def imprimir_comida(comida):
    atributos = ["nombre", "saciedad", "tiempo", "esfuerzo", "gusto"]
    for clave in atributos:
        print(clave.capitalize() + ":", comida[clave])
    print()

# funcion que valida si una comida viola la restricción de los dias minimos o no
# "comida" es el diccionario del que se lee
# "historial" es el fichero con el historial de comidas
# "fecha_actual_str" es la fecha del momento en el que se hace la consulta
# "dias_minimos" es el limite de dias que pueden pasar entre la misma comida
def viola_regla_dias(comida, historial, fecha_actual_str, dias_minimos):
    ultima_fecha_str = None

    # 1. Buscar la fecha más reciente de esa comida en el historial
    #    (el historial guarda todas las veces que se ha comido)
    for entrada in historial:
        if entrada["nombre_comida"] == comida["nombre"]:
            if ultima_fecha_str is None or entrada["fecha"] > ultima_fecha_str:
                ultima_fecha_str = entrada["fecha"]

    # 2. Si nunca se ha comido (no hay fecha), no viola la regla
    if ultima_fecha_str is None:
        return False

    # 3. Convertir strings a objetos date (YYYY-MM-DD)
    fecha_actual = date.fromisoformat(fecha_actual_str)
    fecha_ultima = date.fromisoformat(ultima_fecha_str)

    # 4. Calcular diferencia en días
    dias_pasados = (fecha_actual - fecha_ultima).days

    # 5. Decidir si viola la regla
    return dias_pasados < dias_minimos

# funcion que puntua cuanto se ajusta un plato a un maximo tolerable
# si el plato no pasa del maximo, puntuacion completa (3)
# por cada punto que se pasa, se restan 2
def puntuar_maximo(valor_plato, maximo):
    exceso = max(0, valor_plato - maximo)
    return 3 - 2 * exceso

# funcion que calcula el score de cada comida para elegir las mejores candidatas
# "comida" es el diccionario del que se lee
# "hambre" es un entero (1-3) que indica el hambre que tiene el usuario
# "cansancio" es un entero (1-3) que indica el cansancio que tiene el usuario
# "rapidez" es un entero (1-3) que indica la prisa que tiene el usuario
# "preferencias" son los ajustes aprendidos (opcional)
def calcula_score(comida, hambre, cansancio, rapidez, preferencias=None):
    # la saciedad si debe parecerse al hambre: ni quedarse corto ni pasarse
    p_saciedad = 3 - abs(hambre - comida["saciedad"])

    # esfuerzo y tiempo son limites: mucho cansancio -> esfuerzo maximo bajo,
    # mucha prisa -> tiempo maximo bajo. Un plato facil nunca se penaliza.
    esfuerzo_maximo = 4 - cansancio
    p_esfuerzo = puntuar_maximo(comida["esfuerzo"], esfuerzo_maximo)

    tiempo_maximo = 4 - rapidez
    p_rapidez = puntuar_maximo(comida["tiempo"], tiempo_maximo)

    # el gusto se suma (entre 0.5 y 5 puntos), asi pesa mas que antes
    p_gusto = gusto_efectivo(comida, preferencias) / 2.0

    return p_saciedad + p_esfuerzo + p_rapidez + p_gusto

# funcion que se encarga de la entrada de datos numericos
# mensaje es el input
# maximo y minimo son los limites
def pedir_entero_en_rango(mensaje, minimo, maximo):
    while True:
        try:
            valor = int(input(mensaje))
            if minimo <= valor <= maximo:
                return valor
            else:
                print(f"Por favor, introduce un número entre {minimo} y {maximo}.")
        except ValueError:
            print("Por favor, introduce un número válido.")

# funcion que pide el momento del dia hasta que sea uno valido
# acepta mayusculas y espacios de mas ("  Cena " -> "cena")
def pedir_momento():
    opciones = "/".join(MOMENTOS_VALIDOS)
    while True:
        momento = input(f"¿Cuál es el momento del día? ({opciones}): ").strip().lower()
        if momento in MOMENTOS_VALIDOS:
            return momento
        print(f"Momento no válido. Escribe uno de estos: {opciones}.")

# ---------- variedad ----------
# Regla: si en los ultimos DIAS_MINIMOS dias (hoy incluido) has comido platos de un tipo,
# los demas platos de ese tipo bajan PENALIZACION_TIPO puntos por cada vez.
# El propio plato no cuenta, porque a ese ya lo aparta la regla de los dias.
# Ejemplo: bocadillo de pavo ayer y bocadillo de atun hoy -> el bocadillo de lomo baja 3 puntos,
# y el bocadillo de pavo baja 1.5 (solo cuenta el de atun).

def contar_recientes(historial, comidas, fecha_hoy_str):
    tipo_de = {c["nombre"]: c.get("tipo") for c in comidas}
    hoy = date.fromisoformat(fecha_hoy_str)
    por_tipo, por_nombre = Counter(), Counter()
    for entrada in historial:
        dias = (hoy - date.fromisoformat(entrada["fecha"])).days
        # los platos que propone Gemini y no se guardan en el catalogo llevan el tipo en el historial
        tipo = tipo_de.get(entrada["nombre_comida"]) or entrada.get("tipo")
        if 0 <= dias < DIAS_MINIMOS and tipo:
            por_tipo[tipo] += 1
            por_nombre[entrada["nombre_comida"]] += 1
    return por_tipo, por_nombre

def penalizacion_variedad(comida, recientes):
    por_tipo, por_nombre = recientes
    tipo = comida.get("tipo")
    if not tipo:
        return 0
    return PENALIZACION_TIPO * (por_tipo[tipo] - por_nombre[comida["nombre"]])

# funcion que crea la lista de candidatas (comida, score)
# si "respetar_dias" es False, se ignora la regla de los dias minimos
# "faltan" es la lista de ingredientes que no hay: los platos que los necesitan
# no se quitan, pero van despues de todos los que si se pueden hacer
def buscar_candidatas(comidas, historial, momento_dia, hambre, cansancio,
                      rapidez, fecha_hoy, respetar_dias, preferencias=None, faltan=None):
    candidatas = []
    recientes = contar_recientes(historial, comidas, fecha_hoy)
    for comida in comidas:
        if comida["momento"] != momento_dia:
            continue
        if respetar_dias and viola_regla_dias(comida, historial, fecha_hoy, DIAS_MINIMOS):
            continue
        score_comida = calcula_score(comida, hambre, cansancio, rapidez, preferencias)
        score_comida -= penalizacion_variedad(comida, recientes)
        candidatas.append((comida, score_comida))
    candidatas.sort(key=lambda x: (bool(ingredientes_que_faltan(x[0], faltan)), -x[1]))
    return candidatas

# funcion que guarda la comida elegida en el historial
# cada eleccion es una entrada nueva, asi queda el historial completo
# por consola se apunta directamente como comida; el bot la apunta como "elegido"
# (con "elegido_en", la fecha y hora exactas, que sirve tambien para identificarla)
# devuelve la entrada creada
def registrar_eleccion(historial, comida_elegida, fecha_hoy, estado="comido", ahora=None):
    entrada = {
        "nombre_comida": comida_elegida["nombre"],
        "fecha": fecha_hoy,
        "momento": comida_elegida["momento"]
    }
    if estado == "elegido":
        entrada["estado"] = "elegido"
        entrada["elegido_en"] = (ahora or datetime.now()).isoformat(timespec="seconds")
    historial.append(entrada)
    return entrada

# ---------- elegido / comido ----------
# las entradas antiguas no tienen "estado": cuentan como comidas
# las "elegido" sin confirmar cuentan como comidas para la regla de dias y la variedad

def estado_de(entrada):
    return entrada.get("estado", "comido")

def buscar_eleccion(historial, id_eleccion):
    for entrada in historial:
        if entrada.get("elegido_en") == id_eleccion:
            return entrada
    return None

# marca como comida una eleccion; devuelve la entrada (o None si ya no esta)
def confirmar_comido(historial, id_eleccion):
    entrada = buscar_eleccion(historial, id_eleccion)
    if entrada is not None:
        entrada["estado"] = "comido"
        entrada.pop("preguntado", None)
    return entrada

# quita una eleccion que al final no se comio; devuelve la entrada quitada (o None)
def quitar_eleccion(historial, id_eleccion):
    entrada = buscar_eleccion(historial, id_eleccion)
    if entrada is not None and estado_de(entrada) == "elegido":
        historial.remove(entrada)
        return entrada
    return None

# las elecciones sin confirmar con mas de 48 h pasan a comidas; devuelve cuantas
def dar_por_comidos(historial, ahora):
    limite = ahora - timedelta(hours=HORAS_PARA_DAR_POR_COMIDO)
    cambiadas = 0
    for entrada in historial:
        if estado_de(entrada) == "elegido" and datetime.fromisoformat(entrada["elegido_en"]) <= limite:
            entrada["estado"] = "comido"
            entrada.pop("preguntado", None)
            cambiadas += 1
    return cambiadas

# elecciones sin confirmar con mas de 3 h por las que todavia no se ha preguntado
def pendientes_de_preguntar(historial, ahora):
    limite = ahora - timedelta(hours=HORAS_PARA_PREGUNTAR)
    return [e for e in historial
            if estado_de(e) == "elegido" and not e.get("preguntado")
            and datetime.fromisoformat(e["elegido_en"]) <= limite]

# funcion que resume lo comido: los ultimos 7 dias agrupados por dia (mas reciente primero)
# y los 3 platos que mas se repiten en los ultimos 30 dias
# devuelve (dias, top) con dias = [(fecha, [entradas])] y top = [(nombre, veces)]
def resumen_semana(historial, fecha_hoy_str):
    hoy = date.fromisoformat(fecha_hoy_str)
    hace_7 = (hoy - timedelta(days=6)).isoformat()
    hace_30 = (hoy - timedelta(days=29)).isoformat()

    por_dia = {}
    for entrada in historial:
        if hace_7 <= entrada["fecha"] <= fecha_hoy_str:
            por_dia.setdefault(entrada["fecha"], []).append(entrada)
    orden = {m: i for i, m in enumerate(MOMENTOS_VALIDOS)}
    dias = [(fecha, sorted(por_dia[fecha], key=lambda e: orden.get(e["momento"], 9)))
            for fecha in sorted(por_dia, reverse=True)]

    veces = Counter(e["nombre_comida"] for e in historial if hace_30 <= e["fecha"] <= fecha_hoy_str)
    top = sorted(veces.items(), key=lambda x: (-x[1], x[0]))[:3]
    return dias, top

# aqui ya pasamos al main
def main():
    # cargo todos los datos necesarios
    comidas = cargar_comidas(RUTA_COMIDAS)
    historial = cargar_historial(RUTA_HISTORIAL)
    preferencias = cargar_preferencias(RUTA_PREFERENCIAS)
    faltan = cargar_despensa(RUTA_DESPENSA)["faltan"]

    # la fecha se toma automaticamente del sistema
    fecha_hoy = date.today().isoformat()

    # Pedimos al usuario los datos de entrada
    momento_dia = pedir_momento()
    hambre = pedir_entero_en_rango("¿Cuánta hambre tienes? (1-3): ", 1, 3)
    cansancio = pedir_entero_en_rango("¿Cuánto cansancio tienes? (1-3): ", 1, 3)
    rapidez = pedir_entero_en_rango("¿Cuánta prisa tienes? (1-3): ", 1, 3)

    candidatas = buscar_candidatas(comidas, historial, momento_dia, hambre,
                                   cansancio, rapidez, fecha_hoy, respetar_dias=True,
                                   preferencias=preferencias, faltan=faltan)

    # si todo se ha comido hace poco, se permite repetir
    if not candidatas:
        print("Todo lo de este momento se ha comido hace poco, así que incluyo repeticiones.")
        candidatas = buscar_candidatas(comidas, historial, momento_dia, hambre,
                                       cansancio, rapidez, fecha_hoy, respetar_dias=False,
                                       preferencias=preferencias, faltan=faltan)

    # si aun asi no hay nada, es que el catalogo no tiene platos para ese momento
    if not candidatas:
        print(f"No hay ninguna comida de tipo '{momento_dia}' en el catálogo.")
        return

    num_opciones = min(NUM_OPCIONES, len(candidatas))
    print(f"Este es el top {num_opciones} de las comidas que te recomiendo:")
    print()
    for i in range(num_opciones):
        print("Opción", i + 1, ":")
        imprimir_comida(candidatas[i][0])
        falta = ingredientes_que_faltan(candidatas[i][0], faltan)
        if falta:
            print("Te falta:", ", ".join(falta))
            print()

    opcion = pedir_entero_en_rango(f"Elige una opción (1-{num_opciones}): ", 1, num_opciones)
    comida_elegida = candidatas[opcion - 1][0]

    registrar_eleccion(historial, comida_elegida, fecha_hoy)
    actualizar_historial(RUTA_HISTORIAL, historial)
    ajustar_preferencia(preferencias, comida_elegida["nombre"], AJUSTE_ELEGIR)
    guardar_preferencias(RUTA_PREFERENCIAS, preferencias)
    print(f"Apuntado: {comida_elegida['nombre']} ({fecha_hoy}). ¡Que aproveche!")


if __name__ == "__main__":
    main()
