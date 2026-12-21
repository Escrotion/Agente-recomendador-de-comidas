# Tests de Gemini con la llamada por internet simulada: nunca se conecta de verdad.

import asyncio
import io
import json
import logging
import sys
import tempfile
import urllib.error
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bot
import gemini
from interpretar import interpretar_descripcion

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


# manda una frase al bot (sin Telegram) y devuelve (respuesta del bot, simulacro de Gemini)
def escribir_al_bot(frase, de_gemini):
    responder = AsyncMock()
    update = SimpleNamespace(message=SimpleNamespace(text=frase, reply_text=responder))
    contexto = SimpleNamespace(user_data={})
    with patch.object(bot, "es_dueno", return_value=True), \
            patch.object(bot, "interpretar_con_gemini", return_value=de_gemini) as simulacro:
        asyncio.run(bot.texto_libre(update, contexto))
    return responder.call_args.args[0], simulacro


def test_bot_usa_gemini_y_lo_dice():
    texto, simulacro = escribir_al_bot("me comería una vaca, voy a cenar",
                                       {"momento": None, "hambre": 1, "cansancio": 3, "rapidez": None})
    simulacro.assert_called_once_with("me comería una vaca, voy a cenar")
    # el hambre (mucha) es de las reglas; el cansancio, de Gemini
    assert "cena, hambre: mucha, cansancio: mucho (con IA)." in texto
    assert "prisa tienes" in texto


def test_bot_no_llama_si_las_reglas_bastan():
    texto, simulacro = escribir_al_bot("quiero cenar algo rápido, estoy reventado", None)
    assert not simulacro.called and "(con IA)" not in texto


def test_bot_sigue_igual_si_gemini_falla():
    texto, simulacro = escribir_al_bot("quiero cenar", None)
    assert simulacro.called
    assert texto.startswith("Entendido: cena.") and "hambre tienes" in texto


if __name__ == "__main__":
    tests = [f for nombre, f in list(globals().items()) if nombre.startswith("test_")]
    for test in tests:
        test()
        print("OK", test.__name__)
    print(f"{len(tests)} tests correctos")
