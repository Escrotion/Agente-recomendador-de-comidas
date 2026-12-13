import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from interprete import interpretar_descripcion


def datos(frase):
    r = interpretar_descripcion(frase)
    return (r["momento"], r["hambre"], r["cansancio"], r["rapidez"])


def test_ejemplo_de_las_notas():
    assert datos("Quiero cenar algo rápido, tengo mucha hambre y estoy muy cansado.") == ("cena", 3, 3, 3)


def test_negaciones_no_se_confunden():
    assert datos("No tengo mucha hambre")[1] == 1
    assert datos("no estoy cansado")[2] == 1
    assert datos("no tengo prisa")[3] == 1
    assert datos("sin prisa")[3] == 1


def test_expresiones_coloquiales():
    assert datos("estoy reventado")[2] == 3
    assert datos("me muero de hambre")[1:3] == (3, None)  # "muero de hambre" no es cansancio
    assert datos("hecho polvo y sin ganas de cocinar")[2] == 3
    assert datos("algo ligero para picar")[1] == 1
    assert datos("un poco cansada")[2] == 2
    assert datos("tengo hambre")[1] == 2
    assert datos("me comería un caballo")[1] == 3
    assert datos("prisa ninguna")[3] == 1


def test_momentos():
    assert datos("qué desayuno hoy")[0] == "desayuno"
    assert datos("para la comida de hoy")[0] == "comida"
    assert datos("a mediodía")[0] == "comida"
    assert datos("esta noche")[0] == "cena"
    assert datos("comida para la cena")[0] == "cena"   # "cena" manda sobre "comida"


def test_lo_que_no_se_dice_queda_vacio():
    assert datos("hola") == (None, None, None, None)
    assert datos("tengo prisa") == (None, None, None, 3)


if __name__ == "__main__":
    # para ejecutarlo sin pytest: py antiguo\test_interprete.py
    for nombre, funcion in list(globals().items()):
        if nombre.startswith("test_"):
            funcion()
            print("OK", nombre)
