import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from interpretar import interpretar_descripcion, interpretar_despensa, leer_hora, momento_por_hora

NOCHE = datetime(2026, 12, 13, 21, 0)

# (frase, momento, hambre, cansancio, rapidez)
CASOS = [
    ("Quiero cenar algo rápido, tengo mucha hambre y estoy muy cansado", "cena", 3, 3, 3),
    ("No tengo mucha hambre", "cena", 1, None, None),
    ("no estoy cansado y tengo tiempo", "cena", None, 1, 1),
    ("estoy reventado, algo rápido", "cena", None, 3, 3),
    ("para desayunar algo ligero sin prisa", "desayuno", 1, None, 1),
    ("muerto de hambre, a mediodía", "comida", 3, None, None),
    ("tengo hambre pero no tengo ganas de cocinar", "cena", 2, 3, None),
    ("me apetece cocinar algo elaborado, hoy no tengo prisa", "cena", None, 1, 1),
    ("algo de hambre, un poco cansada", "cena", 2, 2, None),
    ("¿qué ceno? no sé, tengo hambre de lobo", "cena", 3, None, None),
    ("algo fácil que llene", "cena", 3, 3, None),
    ("NO TENGO HAMBRE, ALMUERZO", "comida", 1, None, None),
    ("voy con prisa", "cena", None, None, 3),
    ("me muero de hambre", "cena", 3, None, None),
    ("me muero de ganas de comer", "cena", 3, None, None),
    ("estoy famélico", "cena", 3, None, None),
    ("me rugen las tripas", "cena", 3, None, None),
    ("tengo el estómago rugiendo", "cena", 3, None, None),
    ("rugiendo el estómago", "cena", 3, None, None),
    ("no me muero de hambre", "cena", 1, None, None),
    ("no estoy famélica", "cena", 1, None, None),
    ("no me rugen las tripas", "cena", 1, None, None),
    ("no tengo hambre", "cena", 1, None, None),
    ("hola", "cena", None, None, None),
]


def test_frases():
    for frase, momento, hambre, cansancio, rapidez in CASOS:
        r = interpretar_descripcion(frase, ahora=NOCHE)
        obtenido = (r["momento"], r["hambre"], r["cansancio"], r["rapidez"])
        assert obtenido == (momento, hambre, cansancio, rapidez), f"{frase!r}: {obtenido}"


def test_momento_por_hora():
    r = interpretar_descripcion("algo rápido", ahora=datetime(2026, 12, 13, 9, 0))
    assert r["momento"] == "desayuno" and r["momento_adivinado"]
    r = interpretar_descripcion("algo para cenar", ahora=datetime(2026, 12, 13, 9, 0))
    assert r["momento"] == "cena" and not r["momento_adivinado"]


def test_frases_de_despensa():
    casos = [
        ("se acabaron los huevos", ("falta", ["huevos"])),
        ("Se ha acabado el pan", ("falta", ["pan"])),
        ("no queda leche en la nevera", ("falta", ["leche"])),
        ("no hay tomate", ("falta", ["tomate"])),
        ("me faltan huevos y patatas", ("falta", ["huevos", "patatas"])),
        ("estoy sin pan", ("falta", ["pan"])),
        ("he comprado leche, pan y huevos", ("tengo", ["leche", "pan", "huevos"])),
        ("ya tengo huevos", ("tengo", ["huevos"])),
        ("compré atún", ("tengo", ["atún"])),
        ("ya hay pan de molde", ("tengo", ["pan de molde"])),
    ]
    for frase, esperado in casos:
        assert interpretar_despensa(frase) == esperado, f"{frase!r}: {interpretar_despensa(frase)}"
    # frases de comida o de animo: no deben tocar la despensa
    for frase in ["quiero cenar algo rápido", "no hay prisa", "me falta tiempo", "no tengo hambre",
                  "no me quedan ganas de cocinar", "tengo hambre pero no tengo ganas", "hola",
                  "algo fácil que llene", "no tengo mucha hambre"]:
        assert interpretar_despensa(frase) is None, frase


def test_leer_hora():
    for texto, esperado in [("8:30", "08:30"), ("8.30", "08:30"), ("08h30", "08:30"), ("21:00", "21:00"),
                            ("21", "21:00"), ("8h", "08:00"), (" 14 : 05 ", "14:05"), ("0:00", "00:00")]:
        assert leer_hora(texto) == esperado, texto
    for texto in ["25:00", "12:60", "mañana", "", "8:3", "123"]:
        assert leer_hora(texto) is None, texto


def test_momento_de_cada_hora():
    assert momento_por_hora(8) == "desayuno" and momento_por_hora(11) == "desayuno"
    assert momento_por_hora(12) == "comida" and momento_por_hora(17) == "comida"
    assert momento_por_hora(18) == "cena" and momento_por_hora(23) == "cena"


if __name__ == "__main__":
    tests = [f for nombre, f in list(globals().items()) if nombre.startswith("test_")]
    for test in tests:
        test()
        print("OK", test.__name__)
    print(f"{len(tests)} tests correctos")
