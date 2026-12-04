"""Cortes de métricas, cruce con el plan e historias de 24 horas."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from cm_publicador.metricas_run import (
    ENCABEZADO,
    corte_pendiente,
    cruzar_plan,
    fila_como_lista,
    formato_de,
    listar_posteos,
    obtener_insights,
    parse_ts,
    valor_guardados,
    valores_insight,
    ya_hay_resumen,
)
from cm_publicador.metricas_run import correr
from cm_publicador.modelo import reglas_desde

from ayuda import TZ_NOMBRE, Memoria, cfg_base, fila, renglon, tabla_plan

TZ = ZoneInfo(TZ_NOMBRE)


def test_cortes_y_que_un_atraso_no_rellena_los_anteriores():
    assert corte_pendiente(23, set(), False) is None
    assert corte_pendiente(24, set(), False) == "1d"
    assert corte_pendiente(72, {"1d"}, False) == "3d"
    assert corte_pendiente(80, set(), False) == "3d"
    assert corte_pendiente(200, set(), False) == "7d"
    assert corte_pendiente(200, {"1d", "3d", "7d"}, False) is None
    assert corte_pendiente(1, set(), True) == "24h"
    assert corte_pendiente(30, {"24h"}, True) is None


def test_formato_y_cruce_prioriza_el_mismo_formato_e_ignora_colab():
    assert formato_de({"media_product_type": "STORY"}) == "historia"
    assert formato_de({"media_product_type": "REELS"}) == "reel"
    assert formato_de({"media_type": "CAROUSEL_ALBUM"}) == "carrusel"
    assert formato_de({"media_type": "IMAGE"}) == "imagen"
    cuando = datetime(2026, 12, 2, 12, 0, tzinfo=TZ)
    foto = fila(fecha="2/12", formato="Foto", pieza="la foto")
    reel = fila(fecha="02/12", formato="Reel", pieza="el reel")
    colab = fila(fecha="02/12", formato="Reel", redes="IG (colab)", pieza="colab")
    reglas = reglas_desde(cfg_base())
    assert cruzar_plan([colab, foto, reel], cuando, "reel", reglas.omitir_si_contiene).get("pieza") == "el reel"
    assert cruzar_plan([foto], cuando, "imagen", reglas.omitir_si_contiene).get("pieza") == "la foto"


def test_valor_e_insights():
    assert valor_guardados(2, 1, 8) == 0.375
    assert valor_guardados(0, 0, 0) == ""
    assert valores_insight([{"name": "views", "total_value": {"value": 9}}])["views"] == 9
    assert valores_insight([{"name": "views", "values": [{"value": 0}]}])["views"] == 0


def test_lista_posteos_corta_al_pasar_la_fecha_y_suma_historias():
    desde = datetime(2026, 12, 1, tzinfo=TZ)
    bajadas = []

    def pedir(path, token, **params):
        if path.endswith("/stories"):
            return {"data": [{"id": "hist", "timestamp": "2026-12-03T15:00:00+0000", "media_type": "IMAGE"}]}
        return {
            "data": [
                {"id": "nuevo", "timestamp": "2026-12-02T15:00:00+0000", "media_type": "IMAGE"},
                {"id": "viejo", "timestamp": "2026-11-01T15:00:00+0000", "media_type": "IMAGE"},
            ],
            "paging": {"next": "https://graph.facebook.com/siguiente"},
        }

    posteos = listar_posteos("ig", "tok", desde, pedir, lambda url: bajadas.append(url), TZ)
    assert [p["id"] for p in posteos] == ["nuevo", "hist"]
    assert posteos[1]["media_product_type"] == "STORY"
    assert bajadas == []
    assert parse_ts("2026-12-02T15:00:00+0000", TZ).tzinfo is not None


def test_si_el_lote_de_insights_falla_los_pide_de_a_uno():
    def pedir(path, token, **params):
        if "," in (params.get("metric") or ""):
            raise RuntimeError("no va el lote")
        return {"data": [{"name": params["metric"], "values": [{"value": 1}]}]}

    datos = obtener_insights({"id": "1", "media_product_type": "FEED"}, "tok", pedir)
    assert datos["views"] == 1
    assert datos["saved"] == 1


def test_nota_cae_en_pieza_si_la_planilla_no_tiene_esa_columna():
    assert fila_como_lista({"Pieza": "x", "Nota": "resumen largo"}, ["Pieza"]) == ["resumen largo"]


def test_historia_se_registra_una_vez_y_el_resumen_una_vez_por_semana():
    cfg = cfg_base()
    cfg["grok"]["habilitado"] = True
    ahora = datetime(2026, 12, 4, 15, 0, tzinfo=TZ)
    ts = ahora - timedelta(hours=30)
    sello = ts.strftime("%Y-%m-%dT%H:%M:%S%z")
    historia = (ahora - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S%z")
    plan = tabla_plan(
        renglon(**{"Fecha": f"{ts.day}/{ts.month}", "Pieza": "Foto demo", "Gancho": "gancho demo", "Formato": "Foto"})
    )
    memoria = Memoria({("sheet-demo", "Programación"): plan, ("sheet-demo", "Resultados"): []})
    grok = GrokFalso()

    def pedir(path, token, **params):
        if params.get("fields") == "followers_count":
            return {"followers_count": 1000}
        if path.endswith("/stories"):
            return {
                "data": [
                    {"id": "s1", "timestamp": historia, "media_type": "IMAGE", "permalink": "https://instagram.com/stories/s1"}
                ]
            }
        if path.endswith("/insights"):
            nombre = params.get("metric", "")
            if nombre == "views,reach,likes,comments,saved,shares,total_interactions":
                return {
                    "data": [
                        {"name": "views", "values": [{"value": 10}]},
                        {"name": "reach", "values": [{"value": 8}]},
                        {"name": "likes", "values": [{"value": 1}]},
                        {"name": "comments", "values": [{"value": 0}]},
                        {"name": "saved", "values": [{"value": 2}]},
                        {"name": "shares", "values": [{"value": 1}]},
                        {"name": "total_interactions", "values": [{"value": 4}]},
                    ]
                }
            return {
                "data": [
                    {"name": "views", "values": [{"value": 5}]},
                    {"name": "reach", "values": [{"value": 4}]},
                    {"name": "shares", "values": [{"value": 1}]},
                    {"name": "total_interactions", "values": [{"value": 1}]},
                ]
            }
        if path.endswith("/media"):
            return {
                "data": [
                    {
                        "id": "m1",
                        "timestamp": sello,
                        "media_type": "IMAGE",
                        "media_product_type": "FEED",
                        "permalink": "https://instagram.com/p/m1",
                    }
                ]
            }
        raise AssertionError(path)

    assert correr(cfg, ahora, env={}, hojas=memoria, pedir=pedir, grok=grok) == 0
    tabla = memoria.tablas[("sheet-demo", "Resultados")]
    assert tabla[0] == ENCABEZADO
    assert len(tabla) == 4  # encabezado, feed, historia, resumen
    feed = dict(zip(ENCABEZADO, tabla[1]))
    historia_fila = dict(zip(ENCABEZADO, tabla[2]))
    resumen = dict(zip(ENCABEZADO, tabla[3]))
    assert feed["Pieza"] == "Foto demo"
    assert feed["Gancho"] == "gancho demo"
    assert feed["Corte"] == "1d"
    assert feed["Views"] == 10
    assert feed["Valor (guard.+comp.)/alcance"] == 0.375
    assert feed["Origen"] == "API Instagram"
    assert historia_fila["Corte"] == "24h"
    assert historia_fila["Formato"] == "historia"
    assert resumen["Corte"] == "resumen"
    assert resumen["Origen"] == "Grok"
    assert resumen["Nota"] == "La foto tuvo alcance 8."
    assert "no lo estimes" in grok.llamadas[0][0].lower()
    assert "10" in grok.llamadas[0][1]
    assert correr(cfg, ahora, env={}, hojas=memoria, pedir=pedir, grok=grok) == 0
    assert len(memoria.tablas[("sheet-demo", "Resultados")]) == 4
    assert len(grok.llamadas) == 1
    assert ya_hay_resumen(tabla[1:], ENCABEZADO, "ejemplo", ahora)


def test_dry_run_no_escribe_ni_pide_resumen():
    cfg = cfg_base()
    cfg["grok"]["habilitado"] = True
    ahora = datetime(2026, 12, 4, 15, 0, tzinfo=TZ)
    sello = (ahora - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%S%z")
    memoria = Memoria(
        {
            ("sheet-demo", "Programación"): tabla_plan(renglon()),
            ("sheet-demo", "Resultados"): [],
        }
    )

    def pedir(path, token, **params):
        if params.get("fields") == "followers_count":
            return {"followers_count": 1}
        if path.endswith("/stories"):
            return {"data": []}
        if path.endswith("/insights"):
            return {"data": [{"name": "views", "values": [{"value": 1}]}, {"name": "reach", "values": [{"value": 1}]}]}
        return {"data": [{"id": "m1", "timestamp": sello, "media_type": "IMAGE", "media_product_type": "FEED"}]}

    class Grok:
        def completar(self, *args, **kwargs):
            raise AssertionError("dry-run no llama a Grok")

    assert correr(cfg, ahora, dry_run=True, env={}, hojas=memoria, pedir=pedir, grok=Grok()) == 0
    assert memoria.tablas[("sheet-demo", "Resultados")] == []


class GrokFalso:
    def __init__(self):
        self.llamadas = []

    def completar(self, instructions, user, max_output_tokens=700):
        self.llamadas.append((instructions, user, max_output_tokens))
        return "La foto tuvo alcance 8."
