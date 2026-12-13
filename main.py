import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

# las rutas se calculan a partir de la carpeta donde esta este archivo,
# asi el programa funciona aunque se ejecute desde otra carpeta
CARPETA_BASE = Path(__file__).resolve().parent
RUTA_COMIDAS = CARPETA_BASE / "data" / "comidas.json"
RUTA_HISTORIAL = CARPETA_BASE / "data" / "historial.json"
RUTA_PREFERENCIAS = CARPETA_BASE / "data" / "preferencias.json"
DIAS_MINIMOS = 3
# aprendizaje de gustos: cuanto sube un plato al elegirlo, cuanto baja al descartarlo
# y hasta donde puede llegar el ajuste
AJUSTE_ELEGIR = 0.3
AJUSTE_DESCARTAR = -0.1
AJUSTE_MAXIMO = 2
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

# funcion que crea el diccionario de una comida nueva con el mismo formato que el catalogo
def crear_comida(nombre, momento, saciedad, tiempo, esfuerzo, gusto):
    return {
        "nombre": " ".join(nombre.lower().split()),
        "momento": momento,
        "saciedad": saciedad,
        "tiempo": tiempo,
        "esfuerzo": esfuerzo,
        "gusto": gusto,
    }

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

# funcion que crea la lista de candidatas (comida, score)
# si "respetar_dias" es False, se ignora la regla de los dias minimos
def buscar_candidatas(comidas, historial, momento_dia, hambre, cansancio,
                      rapidez, fecha_hoy, respetar_dias, preferencias=None):
    candidatas = []
    for comida in comidas:
        if comida["momento"] != momento_dia:
            continue
        if respetar_dias and viola_regla_dias(comida, historial, fecha_hoy, DIAS_MINIMOS):
            continue
        score_comida = calcula_score(comida, hambre, cansancio, rapidez, preferencias)
        candidatas.append((comida, score_comida))
    candidatas.sort(key=lambda x: x[1], reverse=True)
    return candidatas

# funcion que guarda la comida elegida en el historial
# cada eleccion es una entrada nueva, asi queda el historial completo
def registrar_eleccion(historial, comida_elegida, fecha_hoy):
    historial.append({
        "nombre_comida": comida_elegida["nombre"],
        "fecha": fecha_hoy,
        "momento": comida_elegida["momento"]
    })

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

    # la fecha se toma automaticamente del sistema
    fecha_hoy = date.today().isoformat()

    # Pedimos al usuario los datos de entrada
    momento_dia = pedir_momento()
    hambre = pedir_entero_en_rango("¿Cuánta hambre tienes? (1-3): ", 1, 3)
    cansancio = pedir_entero_en_rango("¿Cuánto cansancio tienes? (1-3): ", 1, 3)
    rapidez = pedir_entero_en_rango("¿Cuánta prisa tienes? (1-3): ", 1, 3)

    candidatas = buscar_candidatas(comidas, historial, momento_dia, hambre,
                                   cansancio, rapidez, fecha_hoy, respetar_dias=True,
                                   preferencias=preferencias)

    # si todo se ha comido hace poco, se permite repetir
    if not candidatas:
        print("Todo lo de este momento se ha comido hace poco, así que incluyo repeticiones.")
        candidatas = buscar_candidatas(comidas, historial, momento_dia, hambre,
                                       cansancio, rapidez, fecha_hoy, respetar_dias=False,
                                       preferencias=preferencias)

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

    opcion = pedir_entero_en_rango(f"Elige una opción (1-{num_opciones}): ", 1, num_opciones)
    comida_elegida = candidatas[opcion - 1][0]

    registrar_eleccion(historial, comida_elegida, fecha_hoy)
    actualizar_historial(RUTA_HISTORIAL, historial)
    ajustar_preferencia(preferencias, comida_elegida["nombre"], AJUSTE_ELEGIR)
    guardar_preferencias(RUTA_PREFERENCIAS, preferencias)
    print(f"Apuntado: {comida_elegida['nombre']} ({fecha_hoy}). ¡Que aproveche!")


if __name__ == "__main__":
    main()
