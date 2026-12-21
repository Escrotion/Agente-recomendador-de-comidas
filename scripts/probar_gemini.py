# Comprueba que la clave de gemini_key.txt funciona, con una frase de ejemplo.
# Uso:  py scripts/probar_gemini.py
#       py scripts/probar_gemini.py "otra frase"
# Nunca muestra la clave.

import json
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gemini

FRASE = "vengo del gimnasio y me comería una vaca, pero ni me hables de ponerme a cocinar"


def explicar_error_http(error, clave):
    print(f"Gemini ha respondido con el error HTTP {error.code}.")
    if error.code in (400, 401, 403):
        print("Revisa la clave. Si la acabas de crear, espera un minuto y vuelve a probar.")
    elif error.code == 429:
        print("Has llegado al límite de la capa gratuita. El bot seguirá con las reglas.")
    try:
        detalle = json.loads(error.read().decode("utf-8"))["error"]
        # por si Google repite la clave en el mensaje
        print("Detalle:", str(detalle.get("message", "")).replace(clave, "***"))
        for extra in detalle.get("details", []):
            for limite in extra.get("violations", []):
                print("Límite:", limite.get("quotaId"), "=", limite.get("quotaValue"))
    except (ValueError, KeyError, TypeError, AttributeError):
        pass


def main():
    frase = " ".join(sys.argv[1:]) or FRASE
    clave = gemini.leer_clave()
    if not clave:
        print(f"No hay clave: pégala en {gemini.RUTA_CLAVE} (mira el README).")
        return 1
    print("Modelo:", gemini.MODELO)
    print("Frase:", frase)
    try:
        respuesta = gemini.llamar_api(frase, clave)
        datos = gemini.validar_respuesta(respuesta)
    except urllib.error.HTTPError as error:
        explicar_error_http(error, clave)
        return 1
    except Exception as error:
        print("No ha funcionado:", type(error).__name__)
        return 1
    print("Resultado:", datos)
    print("Tokens usados:", respuesta.get("usageMetadata", {}).get("totalTokenCount", "?"))
    print("Tus límites: https://aistudio.google.com/rate-limit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
