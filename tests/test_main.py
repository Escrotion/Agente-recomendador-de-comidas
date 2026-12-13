import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import (calcula_score, viola_regla_dias, buscar_candidatas, registrar_eleccion,
                  buscar_comida, crear_comida, guardar_comidas, cargar_comidas, quitar_comida,
                  ajustar_preferencia, gusto_efectivo, resumen_semana,
                  clave_ingrediente, apuntar_faltan, apuntar_tengo, ingredientes_que_faltan,
                  lista_compra, renombrar_en_datos, contar_recientes, penalizacion_variedad,
                  estado_de, confirmar_comido, quitar_eleccion, dar_por_comidos, pendientes_de_preguntar,
                  AJUSTE_ELEGIR)


def plato(nombre="x", momento="cena", saciedad=2, tiempo=1, esfuerzo=1, gusto=8):
    return {"nombre": nombre, "momento": momento, "saciedad": saciedad,
            "tiempo": tiempo, "esfuerzo": esfuerzo, "gusto": gusto}


def test_regla_dias():
    historial = [{"nombre_comida": "x", "fecha": "2026-12-10", "momento": "cena"}]
    assert viola_regla_dias(plato(), historial, "2026-12-12", 3)       # 2 dias
    assert not viola_regla_dias(plato(), historial, "2026-12-13", 3)   # 3 dias
    assert not viola_regla_dias(plato(), [], "2026-12-13", 3)          # nunca comido


def test_plato_facil_no_se_penaliza_sin_cansancio():
    facil = plato(esfuerzo=1, tiempo=1)
    dificil = plato(esfuerzo=3, tiempo=3)
    # poco cansancio y sin prisa: ambos aceptables, mismo gusto -> mismo score
    assert calcula_score(facil, 2, 1, 1) == calcula_score(dificil, 2, 1, 1)


def test_plato_dificil_se_penaliza_con_cansancio():
    facil = plato(esfuerzo=1)
    dificil = plato(esfuerzo=3)
    assert calcula_score(facil, 2, 3, 1) > calcula_score(dificil, 2, 3, 1)


def test_gusto_desempata():
    assert calcula_score(plato(gusto=10), 2, 2, 2) > calcula_score(plato(gusto=7), 2, 2, 2)


def test_candidatas_filtra_momento_y_dias():
    comidas = [plato("a"), plato("b"), plato("c", momento="comida")]
    historial = [{"nombre_comida": "a", "fecha": "2026-12-12", "momento": "cena"}]
    c = buscar_candidatas(comidas, historial, "cena", 2, 2, 2, "2026-12-13", True)
    assert [x[0]["nombre"] for x in c] == ["b"]
    c = buscar_candidatas(comidas, historial, "cena", 2, 2, 2, "2026-12-13", False)
    assert len(c) == 2


def test_registrar_eleccion():
    historial = [{"nombre_comida": "a", "fecha": "2026-12-01", "momento": "cena"}]
    registrar_eleccion(historial, plato("a"), "2026-12-13")
    registrar_eleccion(historial, plato("b"), "2026-12-13")
    # cada eleccion se añade: la entrada antigua se conserva
    assert [e["fecha"] for e in historial] == ["2026-12-01", "2026-12-13", "2026-12-13"]
    assert [e["nombre_comida"] for e in historial] == ["a", "a", "b"]


def test_regla_dias_usa_la_fecha_mas_reciente():
    # la entrada reciente esta en medio: no vale quedarse con la primera
    historial = [
        {"nombre_comida": "x", "fecha": "2026-11-01", "momento": "cena"},
        {"nombre_comida": "x", "fecha": "2026-12-12", "momento": "cena"},
        {"nombre_comida": "x", "fecha": "2026-11-20", "momento": "cena"},
    ]
    assert viola_regla_dias(plato(), historial, "2026-12-13", 3)
    assert not viola_regla_dias(plato(), historial, "2026-12-15", 3)


def test_resumen_semana():
    def e(nombre, fecha, momento="cena"):
        return {"nombre_comida": nombre, "fecha": fecha, "momento": momento}
    historial = [
        e("a", "2026-11-01"),                       # fuera de los 30 dias
        e("a", "2026-11-20"), e("b", "2026-11-25"),  # dentro de 30, fuera de 7
        e("b", "2026-12-06"),                       # justo fuera de los 7 dias (7..13)
        e("c", "2026-12-07"),                       # justo dentro
        e("b", "2026-12-13"), e("d", "2026-12-13", "desayuno"),
    ]
    dias, top = resumen_semana(historial, "2026-12-13")
    assert [f for f, _ in dias] == ["2026-12-13", "2026-12-07"]
    assert [x["nombre_comida"] for x in dias[0][1]] == ["d", "b"]  # desayuno antes que cena
    assert top == [("b", 3), ("a", 1), ("c", 1)]
    assert resumen_semana([], "2026-12-13") == ([], [])


def test_ajustes_y_limites():
    prefs = {}
    ajustar_preferencia(prefs, "x", 0.3)
    ajustar_preferencia(prefs, "x", -0.1)
    assert prefs["x"] == 0.2
    for _ in range(20):
        ajustar_preferencia(prefs, "x", 0.3)
    assert prefs["x"] == 2
    for _ in range(50):
        ajustar_preferencia(prefs, "x", -0.1)
    assert prefs["x"] == -2


def test_gusto_efectivo():
    assert gusto_efectivo(plato(gusto=8)) == 8
    assert gusto_efectivo(plato(gusto=8), {"x": 1.5}) == 9.5
    assert gusto_efectivo(plato(gusto=9), {"x": 2}) == 10   # no pasa de 10
    assert gusto_efectivo(plato(gusto=2), {"x": -2}) == 1   # no baja de 1
    # lo aprendido cambia el orden: el de gusto 7 que eliges mucho supera al de 8
    comidas = [plato("a", gusto=8), plato("b", gusto=7)]
    c = buscar_candidatas(comidas, [], "cena", 2, 2, 2, "2026-12-13", True, preferencias={"b": 1.5})
    assert [x[0]["nombre"] for x in c] == ["b", "a"]


def test_clave_ingrediente():
    assert clave_ingrediente("Huevos") == clave_ingrediente("huevo") == "huevo"
    assert clave_ingrediente("  Jamón   York ") == "jamon york"
    assert clave_ingrediente("patatas") == clave_ingrediente("patata")
    assert clave_ingrediente("pan") == "pan" and clave_ingrediente("atún") == "atun"
    assert clave_ingrediente("jamón") != clave_ingrediente("jamón york")


def test_apuntar_faltan_y_tengo():
    despensa = {"faltan": []}
    assert apuntar_faltan(despensa, ["huevos", "leche"]) == ["huevos", "leche"]
    assert apuntar_faltan(despensa, ["Huevo"]) == []          # ya estaba (singular/plural)
    assert apuntar_tengo(despensa, ["HUEVO", "pan"]) == ["huevos"]
    assert despensa["faltan"] == ["leche"]


def test_platos_con_faltantes_van_al_final():
    comidas = [plato("tortilla", gusto=10) | {"ingredientes": ["huevos", "patatas"]},
               plato("pasta", gusto=6) | {"ingredientes": ["pasta"]},
               plato("sin lista", gusto=5)]
    c = buscar_candidatas(comidas, [], "cena", 2, 2, 2, "2026-12-13", True, faltan=["huevo"])
    assert [x[0]["nombre"] for x in c] == ["pasta", "sin lista", "tortilla"]   # no se quita, va al final
    c = buscar_candidatas(comidas, [], "cena", 2, 2, 2, "2026-12-13", True)
    assert c[0][0]["nombre"] == "tortilla"
    assert ingredientes_que_faltan(comidas[0], ["Huevos"]) == ["huevos"]
    assert ingredientes_que_faltan(comidas[2], ["huevos"]) == []


def test_lista_compra():
    comidas = [plato("a") | {"ingredientes": ["huevos", "pan"]},
               plato("b") | {"ingredientes": ["huevo"]},
               plato("c") | {"ingredientes": ["pan"]},
               plato("d") | {"ingredientes": ["huevos"]}]
    lista = lista_compra(comidas, ["pan", "Huevos", "sal"])
    assert [(i, len(p)) for i, p in lista] == [("Huevos", 3), ("pan", 2), ("sal", 0)]


def test_renombrar_en_datos():
    historial = [{"nombre_comida": "tortilla", "fecha": "2026-12-01", "momento": "cena"},
                 {"nombre_comida": "pizza", "fecha": "2026-12-02", "momento": "cena"},
                 {"nombre_comida": "tortilla", "fecha": "2026-12-05", "momento": "cena"}]
    prefs = {"tortilla": 0.6, "pizza": -0.1}
    renombrar_en_datos(historial, prefs, "tortilla", "tortilla de patatas")
    assert [e["nombre_comida"] for e in historial] == ["tortilla de patatas", "pizza", "tortilla de patatas"]
    assert prefs == {"tortilla de patatas": 0.6, "pizza": -0.1}


def test_variedad_sin_historial_no_cambia_nada():
    comidas = [plato("a", gusto=9) | {"tipo": "bocadillo"}, plato("b", gusto=7) | {"tipo": "pasta"}]
    c = buscar_candidatas(comidas, [], "cena", 2, 2, 2, "2026-12-13", True)
    assert [x[1] for x in c] == [calcula_score(comidas[0], 2, 2, 2), calcula_score(comidas[1], 2, 2, 2)]


def test_tres_bocadillos_seguidos_bajan_los_bocadillos():
    comidas = [plato("bocadillo de lomo", gusto=10) | {"tipo": "bocadillo"},
               plato("bocadillo de pavo", gusto=9) | {"tipo": "bocadillo"},
               plato("bocadillo de atun", gusto=9) | {"tipo": "bocadillo"},
               plato("macarrones", gusto=7) | {"tipo": "pasta"},
               plato("sin tipo", gusto=6)]
    historial = [{"nombre_comida": "bocadillo de pavo", "fecha": "2026-12-11", "momento": "cena"},
                 {"nombre_comida": "bocadillo de atun", "fecha": "2026-12-12", "momento": "cena"},
                 {"nombre_comida": "bocadillo de pavo", "fecha": "2026-12-13", "momento": "cena"}]
    recientes = contar_recientes(historial, comidas, "2026-12-13")
    assert penalizacion_variedad(comidas[0], recientes) == 4.5   # 3 bocadillos de otros
    assert penalizacion_variedad(comidas[1], recientes) == 1.5   # el suyo no cuenta: solo el de atun
    assert penalizacion_variedad(comidas[3], recientes) == 0
    assert penalizacion_variedad(comidas[4], recientes) == 0     # sin tipo, sin penalizacion
    # sin el historial, el bocadillo de lomo (gusto 10) iria primero; con el, la pasta le gana
    c = buscar_candidatas(comidas, historial, "cena", 2, 2, 2, "2026-12-13", True)
    assert [x[0]["nombre"] for x in c][0] == "macarrones"
    # lo comido hace 3 dias o mas ya no cuenta
    recientes = contar_recientes(historial, comidas, "2026-12-16")
    assert penalizacion_variedad(comidas[0], recientes) == 0


AHORA = datetime(2026, 12, 13, 21, 0)


def test_entradas_antiguas_cuentan_como_comidas():
    antigua = {"nombre_comida": "x", "fecha": "2026-07-01", "momento": "cena"}
    assert estado_de(antigua) == "comido"
    historial = [antigua]
    assert dar_por_comidos(historial, AHORA) == 0 and pendientes_de_preguntar(historial, AHORA) == []
    assert historial == [{"nombre_comida": "x", "fecha": "2026-07-01", "momento": "cena"}]  # sin tocar


def test_elegir_y_confirmar():
    historial = []
    e = registrar_eleccion(historial, plato("a"), "2026-12-13", estado="elegido", ahora=AHORA)
    assert estado_de(e) == "elegido" and e["elegido_en"] == "2026-12-13T21:00:00"
    assert confirmar_comido(historial, e["elegido_en"]) is e and estado_de(e) == "comido"
    assert quitar_eleccion(historial, e["elegido_en"]) is None      # ya comido: no se quita
    assert confirmar_comido(historial, "no-existe") is None
    # por consola se apunta como comido, sin campos nuevos
    c = registrar_eleccion(historial, plato("b"), "2026-12-13")
    assert c == {"nombre_comida": "b", "fecha": "2026-12-13", "momento": "cena"}


def test_al_final_no_quita_y_deshace_el_gusto():
    historial, prefs = [], {}
    e = registrar_eleccion(historial, plato("a"), "2026-12-13", estado="elegido", ahora=AHORA)
    ajustar_preferencia(prefs, "a", AJUSTE_ELEGIR)
    assert quitar_eleccion(historial, e["elegido_en"]) is e and historial == []
    ajustar_preferencia(prefs, "a", -AJUSTE_ELEGIR)
    assert prefs["a"] == 0


def test_recordatorio_a_las_3_horas_y_comido_a_las_48():
    historial = []
    e = registrar_eleccion(historial, plato("a"), "2026-12-13", estado="elegido", ahora=AHORA)
    assert pendientes_de_preguntar(historial, AHORA + timedelta(hours=2, minutes=59)) == []
    assert pendientes_de_preguntar(historial, AHORA + timedelta(hours=3)) == [e]
    e["preguntado"] = True
    assert pendientes_de_preguntar(historial, AHORA + timedelta(hours=5)) == []   # solo una vez
    assert dar_por_comidos(historial, AHORA + timedelta(hours=47)) == 0
    assert dar_por_comidos(historial, AHORA + timedelta(hours=48)) == 1
    assert estado_de(e) == "comido" and "preguntado" not in e


def test_regla_dias_cuenta_los_elegidos():
    historial = []
    registrar_eleccion(historial, plato("x"), "2026-12-12", estado="elegido", ahora=AHORA)
    assert viola_regla_dias(plato("x"), historial, "2026-12-13", 3)


def test_buscar_y_crear_comida():
    nueva = crear_comida("  Tortilla   de PATATAS ", "cena", 3, 2, 2, 9)
    assert nueva == plato("tortilla de patatas", "cena", 3, 2, 2, 9)
    assert buscar_comida([nueva], "TORTILLA de patatas") is nueva
    assert buscar_comida([nueva], "tortilla") is None


def test_quitar_comida():
    comidas = [plato("a"), plato("b")]
    assert quitar_comida(comidas, "a") == [plato("b")]
    assert quitar_comida(comidas, "z") is None
    assert len(comidas) == 2  # no cambia la lista original


def test_guardar_comidas():
    with tempfile.TemporaryDirectory() as carpeta:
        ruta = Path(carpeta) / "comidas.json"
        guardar_comidas(ruta, [plato("lasaña")])
        assert cargar_comidas(ruta) == [plato("lasaña")]
        assert not ruta.with_suffix(".tmp").exists()


# permite ejecutar los tests sin instalar nada: python tests/test_main.py
if __name__ == "__main__":
    tests = [f for nombre, f in list(globals().items()) if nombre.startswith("test_")]
    for test in tests:
        test()
        print("OK", test.__name__)
    print(f"{len(tests)} tests correctos")
