"""Una red que falla no frena a la otra, y hay como máximo 3 intentos."""

from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from cm_publicador.meta_api import MetaError, publicar_fila
from cm_publicador.publicar_run import correr

from ayuda import TZ_NOMBRE, Memoria, cfg_base, fila, media_fija, renglon, tabla_plan, valor_en

TZ = ZoneInfo(TZ_NOMBRE)
AHORA = datetime(2026, 12, 2, 12, 35, tzinfo=TZ)


class MetaQueFallaUnaRed:
    def __init__(self):
        self.llamadas = []

    def ig_imagen(self, url, caption):
        self.llamadas.append(("ig", caption))
        raise requests.ConnectionError("caida")

    def fb_imagen(self, url, mensaje):
        self.llamadas.append(("fb", mensaje))
        return ("fb-ok", "https://facebook.com/ok")


def test_publicar_fila_sigue_con_la_otra_red():
    meta = MetaQueFallaUnaRed()
    pieza = fila()
    resultado = publicar_fila(
        meta, pieza, {"imagenes": ["https://cdn.ejemplo/a.jpg"], "video": None}, {"ig", "fb"}
    )
    assert meta.llamadas == [("fb", "hola fb"), ("ig", "hola ig")]
    assert resultado["fb"][0] == "fb-ok"
    assert isinstance(resultado["ig"], requests.ConnectionError)


def test_historia_de_facebook_sin_imagen_no_usa_el_video():
    class Meta:
        def fb_historia(self, url):
            raise AssertionError("no debía llamarse")

        def ig_historia(self, url_imagen=None, url_video=None):
            return ("ig-h", "")

    pieza = fila(formato="Historia", redes="IG+FB")
    resultado = publicar_fila(Meta(), pieza, {"imagenes": [], "video": "https://cdn.ejemplo/a.mp4"}, {"ig", "fb"})
    assert resultado["ig"][0] == "ig-h"
    assert isinstance(resultado["fb"], MetaError)


def test_reintenta_solo_la_red_fallida_hasta_tres_veces():
    estado = {"ig": 0, "llamadas": []}

    class Meta:
        def ig_imagen(self, url, caption):
            estado["llamadas"].append(("ig", caption))
            nro = estado["ig"]
            estado["ig"] += 1
            if nro < 2:
                raise requests.ConnectionError("caida")
            return ("ig-ok", "https://instagram.com/p/ok")

        def fb_imagen(self, url, mensaje):
            estado["llamadas"].append(("fb", mensaje))
            return ("fb-ok", "https://facebook.com/ok")

    cfg = cfg_base()
    memoria = Memoria({("sheet-demo", "Programación"): tabla_plan(renglon(**{"Sugerencia Grok": "NO ENVIAR ESTE TEXTO"}))})

    def fabrica(marca, config):
        return Meta()

    codigos = [
        correr(cfg, AHORA, env={}, hojas=memoria, meta_factory=fabrica, resolver=media_fija)
        for _ in range(4)
    ]
    assert codigos == [1, 1, 0, 0]
    llamadas_ig = [c for red, c in estado["llamadas"] if red == "ig"]
    llamadas_fb = [c for red, c in estado["llamadas"] if red == "fb"]
    assert llamadas_fb == ["hola fb"]
    assert llamadas_ig == ["hola ig", "hola ig", "hola ig"]
    assert all("NO ENVIAR" not in c for _, c in estado["llamadas"])
    tabla = memoria.tablas[("sheet-demo", "Programación")]
    assert valor_en(tabla, 2, "ID Facebook") == "fb-ok"
    assert valor_en(tabla, 2, "ID Instagram") == "ig-ok"
    assert valor_en(tabla, 2, "Estado") == "Publicado"
    assert valor_en(tabla, 2, "Log").startswith("OK ")
