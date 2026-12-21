# Tests de Gemini con la llamada por internet simulada: nunca se conecta de verdad.

import asyncio
import io
import json
import logging
import sys
import tempfile
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot
import gemini
from interpretar import interpretar_descripcion
from main import contar_recientes

NOCHE = datetime(2026, 12, 13, 21, 0)
CLAVE = "clave-secreta-de-prueba"
FRASE = "me comería una vaca entera pero ni me hables de la cocina"


def respuesta_con(texto):
    return {"candidates": [{"content": {"parts": [{"text": texto}]}, "finishReason": "STOP"}]}


def datos_json(momento=None, hambre=None, cansancio=None, rapidez=None):
    return json.dumps({"momento": momento, "hambre": hambre, "cansancio": cansancio, "rapidez": rapidez})


# llama a interpretar_con_gemini con internet simulado
# devuelve (resultado, simulacro de urlopen, lo que se ha escrito en el log)
def probar(respuesta=None, error=None, clave=CLAVE, frase=FRASE, llamadas=0):
    salida = io.StringIO()
    manejador = logging.StreamHandler(salida)
    gemini.registro.addHandler(manejador)
    gemini.registro.propagate = False
    gemini.contador.update(dia=date.today(), llamadas=llamadas)
    try:
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "gemini_key.txt"
            if clave is not None:
                ruta.write_text(clave, encoding="utf-8")
            with patch.object(gemini, "RUTA_CLAVE", ruta), \
                    patch("gemini.time.sleep"), \
                    patch("gemini.urllib.request.urlopen") as urlopen:
                if error:
                    urlopen.side_effect = error
                else:
                    cuerpo = respuesta if isinstance(respuesta, bytes) else json.dumps(respuesta).encode()
                    urlopen.return_value.__enter__.return_value.read.return_value = cuerpo
                resultado = gemini.interpretar_con_gemini(frase)
    finally:
        gemini.registro.removeHandler(manejador)
        gemini.registro.propagate = True
        gemini.contador.update(dia=None, llamadas=0)
    return resultado, urlopen, salida.getvalue()


def error_http(codigo):
    return urllib.error.HTTPError(gemini.URL, codigo, f"error {CLAVE}", {}, io.BytesIO(b"{}"))


def test_respuesta_valida():
    resultado, urlopen, log = probar(respuesta_con(datos_json("cena", 3, 3, None)))
    assert resultado == {"momento": "cena", "hambre": 3, "cansancio": 3, "rapidez": None}
    assert urlopen.call_args.kwargs["timeout"] == 6
    assert log == ""


def test_solo_se_envia_la_frase():
    _, urlopen, _ = probar(respuesta_con(datos_json()))
    peticion = urlopen.call_args.args[0]
    cuerpo = json.loads(peticion.data)
    assert cuerpo["contents"] == [{"role": "user", "parts": [{"text": FRASE}]}]
    assert set(cuerpo) == {"systemInstruction", "contents", "generationConfig"}
    assert CLAVE not in peticion.full_url and CLAVE not in peticion.data.decode()
    assert peticion.get_header("X-goog-api-key") == CLAVE


def test_respuestas_raras_se_descartan():
    raras = [
        b"esto no es json",
        {},
        {"candidates": []},
        {"candidates": [{"finishReason": "SAFETY"}]},
        respuesta_con("tampoco es json"),
        respuesta_con("[1, 2]"),
        respuesta_con('{"hambre": 3}'),
        respuesta_con(datos_json(hambre=4)),
        respuesta_con(datos_json(cansancio=0)),
        respuesta_con(datos_json(rapidez="3")),
        respuesta_con(datos_json(hambre=True)),
        respuesta_con(datos_json(hambre=2.5)),
        respuesta_con(datos_json(momento="merienda")),
        respuesta_con(datos_json(momento=["cena"])),
    ]
    for rara in raras:
        resultado, _, log = probar(rara)
        assert resultado is None, rara
        assert "Gemini no disponible" in log, rara


def test_fallos_de_red_y_cuota():
    fallos = [TimeoutError(), urllib.error.URLError("sin internet"), ConnectionResetError(),
              error_http(429), error_http(401), error_http(500)]
    for fallo in fallos:
        resultado, _, log = probar(error=fallo)
        assert resultado is None and "Gemini no disponible" in log, fallo
    assert "429" in probar(error=error_http(429))[2]


# urlopen falla con "error" la primera vez y responde bien la segunda
def segundo_intento_bueno(error):
    buena = MagicMock()
    buena.__enter__.return_value.read.return_value = json.dumps(respuesta_con(datos_json(hambre=3))).encode()
    return [error, buena]


def test_reintenta_una_vez_si_el_fallo_es_pasajero():
    for fallo in (error_http(503), TimeoutError(), urllib.error.URLError("corte"), ConnectionResetError()):
        resultado, urlopen, log = probar(error=segundo_intento_bueno(fallo))
        assert resultado["hambre"] == 3 and urlopen.call_count == 2 and log == "", fallo
        resultado, urlopen, _ = probar(error=fallo)
        assert resultado is None and urlopen.call_count == 2, fallo   # nunca un tercero


def test_no_reintenta_si_no_sirve_de_nada():
    for codigo in (400, 401, 403, 404, 429):
        _, urlopen, _ = probar(error=error_http(codigo))
        assert urlopen.call_count == 1, codigo
    # el reintento tambien cuenta para el limite diario
    _, urlopen, _ = probar(error=error_http(503), llamadas=gemini.LLAMADAS_POR_DIA - 1)
    assert urlopen.call_count == 1


def test_sin_clave_no_llama():
    for clave in (None, "", "  \n"):
        resultado, urlopen, _ = probar(respuesta_con(datos_json(hambre=3)), clave=clave)
        assert resultado is None and not urlopen.called


def test_limite_diario():
    resultado, urlopen, log = probar(respuesta_con(datos_json(hambre=3)), llamadas=gemini.LLAMADAS_POR_DIA)
    assert resultado is None and not urlopen.called and "limite diario" in log
    gemini.contador.update(dia=date(2000, 1, 1), llamadas=gemini.LLAMADAS_POR_DIA)
    assert gemini.gastar_llamada() and gemini.contador["llamadas"] == 1   # dia nuevo


def test_ni_clave_ni_frase_en_el_log():
    for fallo in (error_http(400), ValueError(f"{CLAVE} {FRASE}"), urllib.error.URLError(CLAVE)):
        _, _, log = probar(error=fallo)
        assert log and CLAVE not in log and FRASE not in log
    _, _, log = probar(respuesta_con(FRASE))
    assert log and FRASE not in log


def test_rellena_huecos_sin_pisar_las_reglas():
    reglas = interpretar_descripcion("cenar algo ligero", ahora=NOCHE)
    datos = gemini.completar_huecos(reglas, {"momento": "desayuno", "hambre": 3, "cansancio": 2, "rapidez": None})
    assert (datos["momento"], datos["hambre"], datos["cansancio"], datos["rapidez"]) == ("cena", 1, 2, None)
    assert datos["con_ia"] == ["cansancio"]


def test_momento_adivinado_es_un_hueco():
    reglas = interpretar_descripcion("hola", ahora=NOCHE)
    datos = gemini.completar_huecos(reglas, {"momento": "comida", "hambre": None, "cansancio": None, "rapidez": None})
    assert datos["momento"] == "comida" and not datos["momento_adivinado"]
    assert datos["con_ia"] == ["momento"]


def test_cuando_hace_falta():
    assert gemini.hace_falta_gemini(interpretar_descripcion("hola", ahora=NOCHE))
    assert gemini.hace_falta_gemini(interpretar_descripcion("algo rápido", ahora=NOCHE))
    assert not gemini.hace_falta_gemini(interpretar_descripcion("estoy reventado, algo rápido", ahora=NOCHE))


PLATOS = [{"nombre": f"plato {i}", "momento": m, "saciedad": 2, "tiempo": 1, "esfuerzo": 1, "gusto": 8,
           "tipo": "otro", "ingredientes": []} for i, m in enumerate(["desayuno", "comida", "cena"])]


# el bot sin Telegram, con un catalogo de prueba en una carpeta temporal (no toca tus datos)
class BotDePrueba:
    def __init__(self, de_gemini=None, ideas=None):
        self.ud = {}
        self.de_gemini = de_gemini
        self.ideas = ideas
        self.temporal = tempfile.TemporaryDirectory()
        self.carpeta = Path(self.temporal.name)
        self.guardar("comidas.json", PLATOS)

    def guardar(self, archivo, datos):
        (self.carpeta / archivo).write_text(json.dumps(datos), encoding="utf-8")

    def leer(self, archivo):
        ruta = self.carpeta / archivo
        return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None

    def ejecutar(self, funcion, update):
        with patch.multiple(bot, RUTA_COMIDAS=self.carpeta / "comidas.json", RUTA_HISTORIAL=self.carpeta / "h.json",
                            RUTA_PREFERENCIAS=self.carpeta / "p.json", RUTA_DESPENSA=self.carpeta / "d.json"), \
                patch.object(bot, "es_dueno", return_value=True), \
                patch.object(bot, "proponer_platos", return_value=self.ideas) as self.proponer, \
                patch.object(bot, "interpretar_con_gemini", return_value=self.de_gemini) as self.gemini:
            asyncio.run(funcion(update, SimpleNamespace(user_data=self.ud)))

    def guardar_respuesta(self, llamada):
        self.texto = llamada.args[0]
        teclado = llamada.kwargs.get("reply_markup")
        self.botones = [b.callback_data for fila in teclado.inline_keyboard for b in fila] if teclado else []

    def escribir(self, frase):
        responder = AsyncMock()
        self.ejecutar(bot.texto_libre, SimpleNamespace(message=SimpleNamespace(text=frase, reply_text=responder)))
        self.guardar_respuesta(responder.call_args)

    def pulsar(self, dato):
        query = SimpleNamespace(data=dato, answer=AsyncMock(), edit_message_text=AsyncMock())
        self.ejecutar(bot.boton, SimpleNamespace(callback_query=query))
        self.guardar_respuesta(query.edit_message_text.call_args)


def test_bot_usa_gemini_y_recomienda_directamente():
    b = BotDePrueba({"momento": None, "hambre": 1, "cansancio": 3, "rapidez": None})
    b.escribir("me comería una vaca, voy a cenar")
    b.gemini.assert_called_once_with("me comería una vaca, voy a cenar")
    # el hambre (mucha) es de las reglas; el cansancio, de Gemini; la prisa no se ha dicho
    assert "Entendido: cena, hambre: mucha, cansancio: mucho (con IA), prisa: normal (supuesto)." in b.texto
    assert "Te recomiendo" in b.texto and "aj" in b.botones


def test_bot_no_llama_si_las_reglas_bastan():
    b = BotDePrueba()
    b.escribir("quiero cenar algo rápido, estoy reventado")
    assert not b.gemini.called and "(con IA)" not in b.texto
    assert "hambre: normal (supuesto), cansancio: mucho, prisa: mucha." in b.texto and "Te recomiendo" in b.texto


def test_bot_recomienda_aunque_gemini_falle():
    b = BotDePrueba(None)
    b.escribir("cenar algo rápido")
    assert b.gemini.called
    assert "hambre: normal (supuesto), cansancio: medio (supuesto), prisa: mucha." in b.texto
    assert "Te recomiendo" in b.texto


def test_bot_pregunta_si_no_se_dice_nada():
    for frase in ("hola", "quiero cenar"):
        b = BotDePrueba(None)
        b.escribir(frase)
        assert "¿Cuánta hambre tienes?" in b.texto and "supuesto" not in b.texto
    for dato in ("p:0:3", "p:1:1", "p:2:2"):
        b.pulsar(dato)
    assert "Te recomiendo" in b.texto and "aj" not in b.botones


def test_ajustar():
    b = BotDePrueba({"momento": None, "hambre": None, "cansancio": None, "rapidez": 3})
    b.escribir("cenar, me muero de hambre")
    b.pulsar("aj")
    assert b.botones == ["aj:0", "aj:1", "aj:2", "aj:volver"]
    b.pulsar("aj:1")
    assert b.texto == "¿Cuánto cansancio tienes?" and b.botones == ["aj:1:1", "aj:1:2", "aj:1:3"]
    b.pulsar("aj:1:3")
    assert b.ud["cansancio"] == 3 and b.ud["momento"] == "cena"
    assert "hambre: mucha, cansancio: mucho, prisa: mucha (con IA)." in b.texto and "Te recomiendo" in b.texto
    b.pulsar("aj:2:1")
    assert "prisa: sin prisa." in b.texto and "con IA" not in b.texto
    b.pulsar("aj:volver")
    assert "Te recomiendo" in b.texto and "aj" in b.botones


def test_ajustar_caducado_y_comer_sigue_con_preguntas():
    b = BotDePrueba()
    b.pulsar("aj:1:3")
    assert "caducado" in b.texto and b.ud == {}
    b.pulsar("m:cena")
    assert "¿Cuánta hambre tienes?" in b.texto

# ---------- platos nuevos ----------

def idea(nombre="ensalada de pasta", **cambios):
    return {"nombre": nombre, "tipo": "pasta", "saciedad": 2, "tiempo": 1, "esfuerzo": 1,
            "ingredientes": ["pasta", "atún"], "descripcion": "Pasta fría con atún.", **cambios}


PETICION = {"momento": "cena", "hambre": 3, "cansancio": 2, "rapidez": 1}


# como probar(), pero pidiendo platos; "ideas" es lo que responde Gemini
def probar_ideas(ideas=None, catalogo=(), ya_propuestos=(), **opciones):
    respuesta = respuesta_con(json.dumps(ideas))
    with patch.object(gemini, "interpretar_con_gemini",
                      lambda _: gemini.proponer_platos(PETICION, catalogo, ya_propuestos)):
        return probar(respuesta, **opciones)


def test_ideas_validas_y_sin_repetidas():
    ideas = [idea("Tortilla de Patata"), idea("arroz con pollo"), idea("ensalada de pasta"),
             idea("ensaladas de pasta"), idea("crema"), idea("wok"), idea("pisto")]
    resultado, urlopen, log = probar_ideas(ideas, catalogo=["tortilla de patatas"], ya_propuestos=["pollo con arroz"])
    assert [i["nombre"] for i in resultado] == ["ensalada de pasta", "crema", "wok"] and log == ""
    assert urlopen.call_args.kwargs["timeout"] == 15


def test_ideas_invalidas_se_descartan():
    malas = [idea(""), idea("x" * 41), idea(tipo="sopa"), idea(tipo=["pasta"]), idea(saciedad=4), idea(tiempo="1"),
             idea(esfuerzo=True), idea(ingredientes=["pan"]), idea(ingredientes=[str(n) for n in range(7)]),
             idea(ingredientes=["pan", 3]), idea(ingredientes="pan"), idea(descripcion=None), "hola", None]
    resultado, _, _ = probar_ideas([*malas, idea("buena")])
    assert [i["nombre"] for i in resultado] == ["buena"]
    for respuesta in (malas, [], {"platos": []}, None):
        resultado, _, log = probar_ideas(respuesta)
        assert resultado is None and "Gemini no disponible" in log


def test_al_pedir_ideas_no_se_envia_el_catalogo():
    _, urlopen, _ = probar_ideas([idea()], catalogo=["plato secreto"], ya_propuestos=["gazpacho"])
    enviado = urlopen.call_args.args[0].data.decode()
    texto = json.loads(enviado)["contents"][0]["parts"][0]["text"]
    assert texto == "Momento: cena\nHambre: mucha\nCansancio: medio\nPrisa: sin prisa\nYa propuestos: gazpacho"
    assert "secreto" not in enviado and CLAVE not in enviado


def test_ideas_con_fallos():
    for fallo in (error_http(429), error_http(503), TimeoutError()):
        assert probar_ideas(error=fallo)[0] is None
    resultado, urlopen, _ = probar_ideas([idea()], clave=None)
    assert resultado is None and not urlopen.called


FRASE_COMPLETA = "quiero cenar rápido, estoy reventado y muerto de hambre"


def test_boton_de_ideas_solo_tras_ninguna_o_al_final():
    b = BotDePrueba(ideas=[idea()])
    b.escribir(FRASE_COMPLETA)
    assert "ia" in b.botones and "mas" not in b.botones   # solo hay un plato: ya no queda mas que enseñar
    b.guardar("comidas.json", [{**PLATOS[2], "nombre": f"cena {n}"} for n in range(7)])
    b.escribir(FRASE_COMPLETA)
    assert "mas" in b.botones and "ia" not in b.botones
    b.pulsar("mas")
    assert "mas" in b.botones and "ia" in b.botones
    b.pulsar("mas")
    assert "mas" not in b.botones and "ia" in b.botones
    assert not b.proponer.called


def test_pedir_ideas_y_otras_ideas():
    b = BotDePrueba(ideas=[idea("wok"), idea("crema")])
    b.guardar("d.json", {"faltan": ["atún"]})
    b.escribir(FRASE_COMPLETA)
    b.pulsar("ia")
    peticion, catalogo, ya = b.proponer.call_args.args
    assert peticion == {"momento": "cena", "hambre": 3, "cansancio": 3, "rapidez": 3}
    assert "plato 2" in catalogo and ya == []
    assert "1. Wok" in b.texto and "te falta: atún" in b.texto and "Pasta fría con atún." in b.texto
    assert b.botones == ["ia:0", "ia:1", "ia", "ia:volver", "cancelar"]
    b.ideas = [idea("pisto")]
    b.pulsar("ia")
    assert b.proponer.call_args.args[2] == ["wok", "crema"] and "Pisto" in b.texto
    b.pulsar("ia:volver")
    assert "Te recomiendo" in b.texto


def test_si_no_hay_ideas_vuelve_a_tus_platos():
    b = BotDePrueba(ideas=None)
    b.escribir(FRASE_COMPLETA)
    b.pulsar("ia")
    assert b.texto.startswith("Ahora no puedo proponer platos nuevos") and "Te recomiendo" in b.texto
    assert "e:0" in b.botones


def test_momento_sin_platos_en_el_catalogo():
    b = BotDePrueba(ideas=None)
    b.guardar("comidas.json", PLATOS[:1])
    b.escribir(FRASE_COMPLETA)
    assert "No hay ninguna comida" in b.texto and b.botones == ["ia"]
    b.pulsar("ia")
    assert "Ahora no puedo" in b.texto and b.botones == ["ia"]
    b.ideas = [idea("wok")]
    b.pulsar("ia")
    assert b.botones == ["ia:0", "ia", "cancelar"]


# elige la idea "wok" y devuelve el bot y el identificador de la eleccion
def elegir_wok():
    b = BotDePrueba(ideas=[idea("wok")])
    b.escribir(FRASE_COMPLETA)
    b.pulsar("ia")
    b.pulsar("ia:0")
    entrada = b.leer("h.json")[0]
    assert entrada["estado"] == "elegido" and entrada["nombre_comida"] == "wok" and entrada["momento"] == "cena"
    assert b.leer("comidas.json") == PLATOS and b.leer("p.json") is None   # todavia no se guarda
    return b, entrada["elegido_en"]


def test_comerse_una_idea_y_guardarla():
    b, id_eleccion = elegir_wok()
    b.pulsar(f"c:si:{id_eleccion}")
    assert "¿Lo guardo en tu catálogo" in b.texto and b.botones == [f"g:si:{id_eleccion}", f"g:no:{id_eleccion}"]
    b.pulsar(f"g:si:{id_eleccion}")
    assert len(b.botones) == 10 and max(len(x) for x in b.botones) <= 64   # limite de Telegram
    b.pulsar(f"g:9:{id_eleccion}")
    assert b.leer("comidas.json")[-1] == {"nombre": "wok", "momento": "cena", "saciedad": 2, "tiempo": 1, "esfuerzo": 1,
                                          "gusto": 9, "tipo": "pasta", "ingredientes": ["pasta", "atún"]}
    entrada = b.leer("h.json")[0]
    assert entrada["estado"] == "comido" and "plato_nuevo" not in entrada
    b.pulsar(f"g:9:{id_eleccion}")   # pulsar dos veces no lo duplica
    assert "ya estaba guardado" in b.texto and len(b.leer("comidas.json")) == len(PLATOS) + 1


def test_comerse_una_idea_sin_guardarla():
    b, id_eleccion = elegir_wok()
    b.pulsar(f"c:si:{id_eleccion}")
    b.pulsar(f"g:no:{id_eleccion}")
    historial = b.leer("h.json")
    assert b.leer("comidas.json") == PLATOS and historial[0]["nombre_comida"] == "wok"
    # aunque no este en el catalogo, sale en /semana y su tipo cuenta para la variedad
    hoy = historial[0]["fecha"]
    assert "cena: wok" in bot.texto_semana(historial, hoy)
    assert contar_recientes(historial, PLATOS, hoy)[0]["pasta"] == 1
    b.escribir(FRASE_COMPLETA)
    assert "Te recomiendo" in b.texto


def test_al_final_no_me_como_la_idea():
    b, id_eleccion = elegir_wok()
    b.pulsar(f"c:no:{id_eleccion}")
    assert b.leer("h.json") == [] and b.leer("p.json") is None and b.leer("comidas.json") == PLATOS
    b.pulsar("c:otra")
    assert "Te recomiendo" in b.texto


def test_el_recordatorio_tambien_ofrece_guardarla():
    b, id_eleccion = elegir_wok()
    historial = b.leer("h.json")
    hace_4_horas = (datetime.now() - timedelta(hours=4)).isoformat(timespec="seconds")
    historial[0]["elegido_en"] = hace_4_horas
    b.guardar("h.json", historial)
    telegram = SimpleNamespace(send_message=AsyncMock())
    b.ejecutar(lambda *_: bot.revisar_pendientes(1, telegram), None)
    b.guardar_respuesta(telegram.send_message.call_args)
    assert b.botones == [f"c:si:{hace_4_horas}", f"c:no:{hace_4_horas}"]
    b.pulsar(b.botones[0])
    assert "¿Lo guardo en tu catálogo" in b.texto


def test_ideas_caducadas():
    b = BotDePrueba()
    for dato in ("ia", "ia:0", "ia:volver"):
        b.pulsar(dato)
        assert "caducado" in b.texto
    b.pulsar("g:si:2026-01-01T00:00:00")
    assert "no he cambiado nada" in b.texto


if __name__ == "__main__":
    tests = [f for nombre, f in list(globals().items()) if nombre.startswith("test_")]
    for test in tests:
        test()
        print("OK", test.__name__)
    print(f"{len(tests)} tests correctos")
