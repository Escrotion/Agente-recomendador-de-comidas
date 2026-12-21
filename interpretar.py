# Interprete de frases en lenguaje natural, basado en reglas (gratis y sin internet).
#
# Recibe una frase como "quiero cenar algo rapido, estoy reventado"
# y devuelve los datos que entiende:
#   {"momento": "cena", "hambre": None, "cansancio": 3, "rapidez": 3}
# Lo que no entiende se queda en None para preguntarlo despues.

import re
import unicodedata
from datetime import datetime

# ---------- reglas ----------
# Cada campo tiene una lista de (patron, valor). Se revisan en orden y gana
# el primero que aparezca, por eso los casos con negacion o matices van antes.
# Los patrones son expresiones regulares sobre el texto en minusculas y sin tildes.

REGLAS_MOMENTO = [
    (r"desayun|por la manana|primera hora", "desayuno"),
    (r"almorz|almuerzo|mediodia|medio dia|la comida|de comida|para comer al mediodia", "comida"),
    (r"\bcen(a|ar|o|amos|are|aremos)\b|por la noche|esta noche", "cena"),
]

REGLAS_HAMBRE = [
    (r"algo de hambre|un poco de hambre|hambre normal|algo de apetito", 2),
    (r"poca hambre|poco hambre|sin hambre|nada de hambre|algo ligero|\bliger[oa]\b|picar algo|\bpicar\b|poco apetito", 1),
    (r"much[ai]sima hambre|mucha hambre|bastante hambre|hambre de lobo|muert[oa] de hambre|hambrient[oa]|hambron|contundente|que llene|me comeria"
     r"|muero de hambre|muero de ganas de comer|famelic"
     r"|\b(estomago|tripas?|barriga)\b.*\brug|\brug\w*.*\b(estomago|tripas?|barriga)\b", 3),
    (r"\bhambre\b|apetito", 2),
]

REGLAS_CANSANCIO = [
    (r"sin ganas|pocas ganas|no tengo ganas|ni ganas|cero ganas", 3),
    (r"algo cansad|un poco cansad|medio cansad", 2),
    (r"descansad|con energia|con ganas|ganas de cocinar|me apetece cocinar|frescos?\b|frescas?\b|animad|elaborad|currad", 1),
    (r"reventad|muy cansad|agotad|destrozad|hech[oa] polvo|fundid|\bvag[oa]\b|pereza|muert[oa](?! de hambre)|sin fuerzas|facil|sencill", 3),
    (r"cansad", 2),
]

REGLAS_RAPIDEZ = [
    (r"algo de prisa|un poco de prisa|prisa normal", 2),
    (r"sin prisa|tranquil|con calma|tiempo de sobra|mucho tiempo|tengo tiempo|sin agobio|sin presion", 1),
    (r"rapid|prisa|corriendo|ya mismo|poco tiempo|en nada|express|en un momento|apurad", 3),
]

# palabras que niegan lo que viene despues (dentro de la misma parte de la frase)
NEGACION = r"\b(no|nada|ni)\b(?:\s+\w+){0,3}?\s+"

# si se niega el hambre, el cansancio o la prisa, el valor pasa a ser 1
CLAVES_NEGABLES = {
    "hambre": r"(?:hambre|apetito|famelic|rug|muero de ganas de comer)",
    "cansancio": r"(?:cansad|agotad|reventad)",
    "rapidez": r"(?:prisa|rapid)",
}


def normalizar(texto):
    # minusculas y sin tildes: "Cenaré RÁPIDO" -> "cenare rapido"
    texto = unicodedata.normalize("NFD", texto.lower())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    # "no se" (no lo sé) no es una negacion de nada, lo quitamos
    texto = re.sub(r"\bno se\b", " ", texto)
    return texto


def partes_de_la_frase(texto):
    # trocea por signos de puntuacion y por "y" / "pero",
    # para que una negacion no afecte a otra parte de la frase
    trozos = re.split(r"[,.;:!?¡¿\n]|\by\b|\bpero\b", texto)
    return [t.strip() for t in trozos if t.strip()]


def buscar(reglas, partes):
    for patron, valor in reglas:
        for parte in partes:
            if re.search(patron, parte):
                return valor
    return None


def buscar_negado(clave, partes):
    patron = NEGACION + r"(?:\w+\s+){0,1}?" + CLAVES_NEGABLES[clave]
    for parte in partes:
        if re.search(patron, parte):
            return True
    return False


def momento_por_hora(hora):
    if hora < 12:
        return "desayuno"
    if hora < 18:
        return "comida"
    return "cena"


# lee una hora escrita de varias formas: "8:30", "8.30", "08h30", "8h", "21"
# devuelve "HH:MM" (con ceros: "08:30") o None si no es una hora valida
def leer_hora(texto):
    encontrado = re.fullmatch(r"\s*(\d{1,2})(?:\s*[:.h]\s*(\d{2})?)?\s*h?\s*", texto.lower())
    if not encontrado:
        return None
    horas, minutos = int(encontrado.group(1)), int(encontrado.group(2) or 0)
    if horas > 23 or minutos > 59:
        return None
    return f"{horas:02d}:{minutos:02d}"


# funcion principal: devuelve un diccionario con los 4 datos (o None si no lo entiende)
# "momento_adivinado" indica si el momento se ha deducido por la hora
def interpretar_descripcion(texto, ahora=None):
    texto = normalizar(texto)
    partes = partes_de_la_frase(texto)

    resultado = {
        "momento": buscar(REGLAS_MOMENTO, partes),
        "hambre": None,
        "cansancio": None,
        "rapidez": None,
        "momento_adivinado": False,
    }

    reglas = {"hambre": REGLAS_HAMBRE, "cansancio": REGLAS_CANSANCIO, "rapidez": REGLAS_RAPIDEZ}
    for clave, lista in reglas.items():
        if buscar_negado(clave, partes):
            resultado[clave] = 1
        else:
            resultado[clave] = buscar(lista, partes)

    if resultado["momento"] is None:
        ahora = ahora or datetime.now()
        resultado["momento"] = momento_por_hora(ahora.hour)
        resultado["momento_adivinado"] = True

    return resultado


# ---------- frases sobre la despensa ----------
# "se acabaron los huevos" -> ("falta", ["huevos"])
# "he comprado leche y pan" -> ("tengo", ["leche", "pan"])
# si la frase no va de eso, devuelve None (y se trata como frase de comida)

PATRON_FALTA = re.compile(
    r"(?:\bse (?:me |nos )?(?:ha|han) acabado|\bse (?:me |nos )?acab(?:o|ó|aron)"
    r"|\bno (?:me |nos )?(?:queda|quedan|hay)(?: m[aá]s)?|\b(?:me|nos) faltan?|^faltan?"
    r"|\b(?:estoy|estamos) sin)\s+(?P<cosas>.+)"
)
PATRON_TENGO = re.compile(
    r"(?:\bya (?:tengo|tenemos|hay)|\bhe comprado|\bhemos comprado|\bcompr(?:e|é|amos))\s+(?P<cosas>.+)"
)

# si lo que "falta" es una de estas palabras, la frase va de como estas, no de la despensa
# ("no hay prisa", "me falta tiempo", "no tengo ganas")
PALABRAS_DE_ANIMO = re.compile(r"\b(hambre|apetito|prisa|tiempo|ganas|energ[ií]a|fuerzas?|sue[nñ]o|paciencia)\b")

ARTICULOS = re.compile(r"^(?:el|la|los|las|un|una|unos|unas|del|de|algo de|nada de|m[aá]s)\s+")
FINALES = re.compile(r"\s+(?:en casa|en la nevera|en la despensa|en el frigo|en el congelador|ya|otra vez)$")


def separar_cosas(texto):
    texto = re.sub(r"[.!?¡¿;:]+", ",", texto)
    trozos = re.split(r",|\by\b|\be\b", texto)
    cosas = []
    for trozo in trozos:
        trozo = " ".join(trozo.split())
        trozo = FINALES.sub("", ARTICULOS.sub("", trozo)).strip()
        if trozo:
            cosas.append(trozo)
    return cosas


def interpretar_despensa(texto):
    texto = " ".join(texto.lower().split())
    for tipo, patron in (("falta", PATRON_FALTA), ("tengo", PATRON_TENGO)):
        encontrado = patron.search(texto)
        if not encontrado:
            continue
        cosas = encontrado.group("cosas")
        if PALABRAS_DE_ANIMO.search(cosas):
            return None
        cosas = separar_cosas(cosas)
        if cosas:
            return tipo, cosas
    return None


# para probarlo a mano: py interpretar.py
if __name__ == "__main__":
    while True:
        frase = input("Frase (Enter para salir): ")
        if not frase:
            break
        print(interpretar_despensa(frase) or interpretar_descripcion(frase))
