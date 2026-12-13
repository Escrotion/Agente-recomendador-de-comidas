# Interprete de frases en lenguaje natural, sin IA: reglas con palabras clave.
#
# Convierte algo como "quiero cenar algo rapido, tengo mucha hambre y estoy reventado"
# en {"momento": "cena", "hambre": 3, "cansancio": 3, "rapidez": 3}.
#
# Si un dato no aparece en la frase se deja en None, para que el bot lo pregunte
# en vez de inventarlo.
#
# Las reglas de cada dato se prueban en orden y gana la primera que encaja.
# Por eso las negaciones ("no tengo mucha hambre") van antes que las afirmaciones
# ("mucha hambre"): si no, la segunda se colaria dentro de la primera.

import re
import unicodedata


def normalizar(texto):
    """Minusculas y sin tildes, para no tener que escribir cada palabra dos veces."""
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return " ".join(texto.split())


REGLAS_HAMBRE = [
    # poca hambre (incluidas las negaciones)
    (r"\bno (tengo |hay |estoy con |me muero de )?(mucha |tanta |demasiada |casi )?hambre", 1),
    (r"\bsin (mucha )?hambre", 1),
    (r"\b(poca|poquita|un poco de|un poquito de|apenas|nada de) hambre", 1),
    (r"\b(algo )?(ligero|ligera|ligerito|suave)\b", 1),
    (r"\b(picar|picoteo|picotear|poca cosa|algo pequeno|cosa pequena)\b", 1),
    # mucha hambre
    (r"\b(mucha|muchisima|bastante|tremenda|tanta|un|que) hambre\b", 3),
    (r"\bhambre (de lobo|brutal|tremenda|canina)\b", 3),
    (r"\b(muero|muriendo|muerto|muerta|muertos) de hambre", 3),
    (r"\bhambrient[oa]s?\b", 3),
    (r"\bfamelic[oa]s?\b", 3),
    (r"\b(comerme|me comeria|me como) (un|una|a) (caballo|vaca|elefante|toro|buey)", 3),
    (r"\b(contundente|algo que llene|que llene|llenar(me)? bien)\b", 3),
    # hambre normal
    (r"\b(algo de|normal de) hambre|\bhambre normal", 2),
    (r"\bhambre\b", 2),
]

REGLAS_CANSANCIO = [
    # sin ganas de nada: lo comprobamos antes que "con ganas"
    (r"\b(sin|pocas|ningunas|cero) ganas\b", 3),
    (r"\bno (tengo )?(muchas )?ganas de (cocinar|hacer nada|nada|liarme)", 3),
    # poco cansancio (incluidas las negaciones)
    (r"\bno (estoy |me siento |ando |voy |estoy nada )?(muy |tan |demasiado |nada )?(cansad|agotad|reventad)", 1),
    (r"\bnada cansad", 1),
    (r"\b(descansad[oa]s?|con energia|con fuerzas|con ganas|fresc[oa]s?|animad[oa]s?|motivad[oa]s?)\b", 1),
    # mucho cansancio
    (r"\b(muy|super|mega|bastante|tan|demasiado|mazo de|muchisimo) cansad", 3),
    (r"\b(agotad|reventad|destrozad|molid|exhaust|derrotad|baldad)", 3),
    (r"\bmuert[oa]s?\b(?! de hambre)", 3),
    (r"\bhech[oa] (polvo|mierda|un trapo|una mierda)", 3),
    (r"\b(frito|frita|fundido|fundida|sin energia|sin fuerzas|pereza|vagancia|que vago|que vaga)\b", 3),
    # cansancio medio
    (r"\b(un poco|algo|medio|un pelin|un poquito) cansad", 2),
    (r"\bcansad[oa]s?\b|\bcansancio\b", 2),
]

REGLAS_RAPIDEZ = [
    # sin prisa (incluidas las negaciones)
    (r"\bno (tengo |hay |voy con |llevo |me corre )?(mucha |tanta |ninguna |nada de )?prisa", 1),
    (r"\b(sin|nada de|cero) (mucha )?prisa", 1),
    (r"\bprisa (ninguna|cero|nada|0)\b", 1),
    (r"\b(con calma|con tiempo|tengo tiempo|tiempo de sobra|sin agobios|tranquil[oa]s?|tranquilamente)\b", 1),
    (r"\b(elaborad[oa]|currad[oa]|me apetece cocinar|cocinar con calma)\b", 1),
    # algo de prisa
    (r"\b(algo de|un poco de|un poquito de|algo con) prisa", 2),
    # mucha prisa
    (r"\b(mucha|muchisima|bastante|tanta) prisa", 3),
    (r"\b(rapid[oa]s?|rapidit[oa]s?|rapidamente|deprisa|corriendo|volando|pitando|urgente|ya mismo|en nada|en un momento|en un pis pas)\b", 3),
    (r"\b(tengo|llevo|voy con|ando con|con) prisa\b|\bprisa\b", 3),
]

REGLAS_MOMENTO = [
    ("desayuno", r"\b(desayun\w*|por la manana|esta manana|de buena manana)\b"),
    ("cena", r"\b(cena|cenar|ceno|cenamos|cenita|noche|esta noche|por la noche)\b"),
    ("comida", r"\b(almuerzo|almorzar|mediodia|medio dia|la comida|de comida|para comer|hora de comer|al mediodia)\b"),
]


def aplicar_reglas(texto, reglas):
    for patron, valor in reglas:
        if re.search(patron, texto):
            return valor
    return None


def detectar_momento(texto):
    encontrados = [momento for momento, patron in REGLAS_MOMENTO if re.search(patron, texto)]
    # "comida" es la palabra menos clara: si aparece junto a otra, manda la otra
    if len(encontrados) > 1 and "comida" in encontrados:
        encontrados.remove("comida")
    # si sigue habiendo dos (desayuno y cena a la vez), mejor preguntar
    if len(encontrados) == 1:
        return encontrados[0]
    return None


def interpretar_descripcion(descripcion):
    """Devuelve un diccionario con momento, hambre, cansancio y rapidez.
    Cada dato que no se pueda deducir de la frase vale None."""
    texto = normalizar(descripcion)
    return {
        "momento": detectar_momento(texto),
        "hambre": aplicar_reglas(texto, REGLAS_HAMBRE),
        "cansancio": aplicar_reglas(texto, REGLAS_CANSANCIO),
        "rapidez": aplicar_reglas(texto, REGLAS_RAPIDEZ),
    }
