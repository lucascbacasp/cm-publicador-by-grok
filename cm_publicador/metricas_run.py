"""Métricas de Instagram a la pestaña Resultados.

Una vez por día lee los posteos de cada cuenta (también los que se subieron
a mano), pide las métricas a Meta y escribe tres cortes: 1 día, 3 días y
7 días. Si el job se atrasó, guarda el corte más reciente que corresponda,
no los que se salteó. Las historias duran 24 horas: se registran en la
primera corrida que las ve.

Con Grok prendido, una vez por semana y por marca agrega una fila de resumen.
Esa fila no aprueba ni publica nada.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from cm_publicador.config import resolver_marcas
from cm_publicador.google_api import HojasGoogle
from cm_publicador.grok_api import INSTRUCCIONES_RESUMEN, cliente_grok, grok_activo
from cm_publicador.hojas import filas_desde_valores, normalizar
from cm_publicador.meta_api import pedir_graph
from cm_publicador.modelo import reglas_desde

PESTANA_DEFAULT = "Resultados"
ENCABEZADO = [
    "Registrado",
    "Marca",
    "Fecha post",
    "Hora post",
    "Formato",
    "Pilar",
    "Pieza",
    "Gancho",
    "Corte",
    "Edad (h)",
    "Views",
    "Alcance",
    "Likes",
    "Comentarios",
    "Guardados",
    "Compartidos",
    "Interacciones",
    "Seg. vistos promedio (reels)",
    "Seguidores",
    "Valor (guard.+comp.)/alcance",
    "Media ID",
    "Link",
    "Origen",
    "Nota",
]
CORTES = (("1d", 24), ("3d", 72), ("7d", 168))
METRICAS = {
    "FEED": ["views", "reach", "likes", "comments", "saved", "shares", "total_interactions"],
    "REELS": [
        "views",
        "reach",
        "likes",
        "comments",
        "saved",
        "shares",
        "total_interactions",
        "ig_reels_avg_watch_time",
    ],
    "STORY": ["views", "reach", "shares", "total_interactions"],
}


def parse_ts(ts: str, tz) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z").astimezone(tz)


def dia_mes(texto: str) -> tuple[int, int] | None:
    hallado = re.match(r"\s*(\d{1,2})/(\d{1,2})", texto or "")
    if not hallado:
        return None
    return int(hallado.group(1)), int(hallado.group(2))


def formato_de(media: dict) -> str:
    tipo = media.get("media_product_type")
    if tipo == "STORY":
        return "historia"
    if tipo == "REELS":
        return "reel"
    return "carrusel" if media.get("media_type") == "CAROUSEL_ALBUM" else "imagen"


def corte_pendiente(edad_h: float, ya: set[str], es_historia: bool) -> str | None:
    if es_historia:
        return None if "24h" in ya else "24h"
    pendientes = [corte for corte, horas in CORTES if edad_h >= horas and corte not in ya]
    return pendientes[-1] if pendientes else None


def cruzar_plan(filas, cuando: datetime, formato: str, omitir: tuple[str, ...]):
    """Fila del plan de ese día local, priorizando la del mismo formato."""
    clave = (cuando.day, cuando.month)
    candidatas = []
    for fila in filas:
        if fila.token_omitido(omitir):
            continue
        if dia_mes(fila.get("fecha")) == clave:
            candidatas.append(fila)
    for fila in candidatas:
        if fila.tipo == formato:
            return fila
    return candidatas[0] if candidatas else None


def valores_insight(data: list[dict]) -> dict:
    salida = {}
    for item in data:
        valor = (item.get("values") or [{}])[0].get("value", (item.get("total_value") or {}).get("value"))
        salida[item["name"]] = valor
    return salida


def valor_guardados(guardados, compartidos, alcance):
    if not alcance:
        return ""
    return round(((guardados or 0) + (compartidos or 0)) / alcance, 4)


def listar_posteos(ig_user: str, token: str, desde: datetime, pedir, bajar_url, tz) -> list[dict]:
    campos = "id,caption,media_type,media_product_type,timestamp,permalink"
    salida: list[dict] = []
    pagina = pedir(f"{ig_user}/media", token, fields=campos, limit=50)
    while True:
        datos = pagina.get("data") or []
        for media in datos:
            if parse_ts(media["timestamp"], tz) >= desde:
                salida.append(media)
        url = (pagina.get("paging") or {}).get("next")
        if not url or (datos and parse_ts(datos[-1]["timestamp"], tz) < desde):
            break
        pagina = bajar_url(url)
    try:
        historias = pedir(f"{ig_user}/stories", token, fields=campos).get("data") or []
    except RuntimeError:
        historias = []
    for media in historias:
        media["media_product_type"] = "STORY"
        salida.append(media)
    return salida


def obtener_insights(media: dict, token: str, pedir) -> dict:
    tipo = media.get("media_product_type") or "FEED"
    if tipo not in METRICAS:
        tipo = "FEED"
    pedidas = METRICAS[tipo]
    try:
        data = pedir(f"{media['id']}/insights", token, metric=",".join(pedidas))["data"]
    except RuntimeError:
        data = []
        for metrica in pedidas:
            try:
                data += pedir(f"{media['id']}/insights", token, metric=metrica)["data"]
            except RuntimeError:
                pass
    return valores_insight(data)


def armar_registro(ahora, marca, ts, fmt, fila_plan, corte, edad, insights, seguidores, media) -> dict:
    alcance = insights.get("reach") or 0
    watch = insights.get("ig_reels_avg_watch_time")
    return {
        "Registrado": ahora.strftime("%Y-%m-%d %H:%M"),
        "Marca": marca,
        "Fecha post": ts.strftime("%d/%m"),
        "Hora post": ts.strftime("%H:%M"),
        "Formato": fmt,
        "Pilar": fila_plan.get("pilar") if fila_plan else "",
        "Pieza": fila_plan.get("pieza") if fila_plan else "(fuera del plan)",
        "Gancho": fila_plan.get("gancho") if fila_plan else "",
        "Corte": corte,
        "Edad (h)": int(round(edad)),
        "Views": insights.get("views", ""),
        "Alcance": insights.get("reach", ""),
        "Likes": insights.get("likes", ""),
        "Comentarios": insights.get("comments", ""),
        "Guardados": insights.get("saved", ""),
        "Compartidos": insights.get("shares", ""),
        "Interacciones": insights.get("total_interactions", ""),
        "Seg. vistos promedio (reels)": round(watch / 1000, 1) if isinstance(watch, (int, float)) else "",
        "Seguidores": seguidores,
        "Valor (guard.+comp.)/alcance": valor_guardados(
            insights.get("saved"), insights.get("shares"), alcance
        ),
        "Media ID": media["id"],
        "Link": media.get("permalink", ""),
        "Origen": "API Instagram",
        "Nota": "",
    }


def fila_como_lista(datos: dict, encabezado: list[str]) -> list:
    posiciones = {normalizar(nombre): i for i, nombre in enumerate(encabezado)}
    fila = [""] * len(encabezado)
    for clave, valor in datos.items():
        indice = posiciones.get(normalizar(clave))
        if indice is not None:
            fila[indice] = valor
    if normalizar("Nota") not in posiciones and datos.get("Nota"):
        indice = posiciones.get(normalizar("Pieza"))
        if indice is not None:
            fila[indice] = datos["Nota"]
    return fila


def ya_hay_resumen(filas: list[list], encabezado: list[str], marca: str, ahora: datetime) -> bool:
    posiciones = {normalizar(nombre): i for i, nombre in enumerate(encabezado)}
    i_marca = posiciones.get(normalizar("Marca"))
    i_corte = posiciones.get(normalizar("Corte"))
    i_reg = posiciones.get(normalizar("Registrado"))
    if None in (i_marca, i_corte, i_reg):
        return False
    semana = ahora.isocalendar()[:2]
    for row in filas:
        if len(row) <= max(i_marca, i_corte, i_reg):
            continue
        if row[i_marca] != marca or row[i_corte] != "resumen":
            continue
        try:
            registrado = datetime.strptime(row[i_reg], "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        if registrado.isocalendar()[:2] == semana:
            return True
    return False


def texto_de_metricas(filas: list[list], encabezado: list[str], marca: str, ahora: datetime) -> str:
    posiciones = {normalizar(nombre): i for i, nombre in enumerate(encabezado)}
    # Registrado se guarda como hora local, sin zona. Se compara así.
    limite = (ahora - timedelta(days=7)).replace(tzinfo=None)
    lineas = []
    for row in filas:
        if len(row) <= max(posiciones.values(), default=-1):
            continue
        if row[posiciones[normalizar("Marca")]] != marca:
            continue
        if row[posiciones[normalizar("Corte")]] == "resumen":
            continue
        try:
            registrado = datetime.strptime(row[posiciones[normalizar("Registrado")]], "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        if registrado < limite:
            continue
        partes = []
        for nombre in (
            "Fecha post",
            "Formato",
            "Pieza",
            "Corte",
            "Views",
            "Alcance",
            "Likes",
            "Guardados",
            "Compartidos",
            "Valor (guard.+comp.)/alcance",
        ):
            indice = posiciones[normalizar(nombre)]
            partes.append(f"{nombre}={row[indice]}")
        lineas.append(" | ".join(partes))
    return "\n".join(lineas[:40])


def correr(
    cfg: dict,
    ahora: datetime,
    dry_run: bool = False,
    solo_marca: str | None = None,
    env=None,
    hojas=None,
    pedir=None,
    bajar_url=None,
    grok=None,
) -> int:
    env = os.environ if env is None else env
    reglas = reglas_desde(cfg)
    marcas = resolver_marcas(cfg, env)
    if hojas is None:
        if not env.get("GOOGLE_SERVICE_ACCOUNT_JSON"):
            print("Sin GOOGLE_SERVICE_ACCOUNT_JSON: no se registran métricas.")
            return 0
        hojas = HojasGoogle(env["GOOGLE_SERVICE_ACCOUNT_JSON"])
    graph = f"https://graph.facebook.com/{cfg['graph_version']}"
    if pedir is None:
        def pedir(path, token, **params):
            return pedir_graph(graph, path, token, **params)

        def bajar_url(url):
            try:
                respuesta = requests.get(url, timeout=60)
            except requests.RequestException as exc:
                raise RuntimeError(f"paginación: error de red ({type(exc).__name__})") from None
            try:
                return respuesta.json()
            except ValueError:
                return {}

    elif bajar_url is None:
        def bajar_url(url):
            return {}

    opciones = cfg.get("grok") or {}
    cliente = grok if grok_activo(cfg, env) else None
    if (
        cliente is None
        and not dry_run
        and grok_activo(cfg, env)
        and opciones.get("resumen_metricas", True)
    ):
        cliente = cliente_grok(cfg, env)

    errores = 0
    for marca in marcas:
        if solo_marca and marca["id"] != solo_marca:
            continue
        try:
            errores += _marca(
                cfg, reglas, marca, ahora, dry_run, env, hojas, pedir, bajar_url, cliente
            )
        except Exception as exc:
            errores += 1
            print(f"{marca['id']}: {exc}")
    return 1 if errores else 0


def _marca(cfg, reglas, marca, ahora, dry_run, env, hojas, pedir, bajar_url, cliente) -> int:
    if not marca.get("page_token") or not marca.get("ig_user_id"):
        print(f"{marca['id']}: sin token o ig_user_id, se omite.")
        return 0
    if not marca.get("sheet_id"):
        print(f"{marca['id']}: sin sheet_id, se omite.")
        return 0
    tz = ZoneInfo(marca["timezone"]) if marca.get("timezone") else reglas.tz
    pestana = marca.get("pestana_resultados") or PESTANA_DEFAULT
    existentes, encabezado, sin_encabezado = _leer_resultados(hojas, marca["sheet_id"], pestana, dry_run)
    posiciones = {normalizar(nombre): i for i, nombre in enumerate(encabezado)}
    requeridas = ("Media ID", "Corte", "Marca", "Registrado")
    if any(normalizar(nombre) not in posiciones for nombre in requeridas):
        encabezado = list(ENCABEZADO)
        sin_encabezado = True
        posiciones = {normalizar(nombre): i for i, nombre in enumerate(encabezado)}
    filas_viejas = [] if sin_encabezado else existentes[1:]
    ya: dict[str, set[str]] = {}
    i_id = posiciones[normalizar("Media ID")]
    i_corte = posiciones[normalizar("Corte")]
    for row in filas_viejas:
        if len(row) > i_id and row[i_id]:
            corte = row[i_corte] if len(row) > i_corte else ""
            ya.setdefault(row[i_id], set()).add(corte)

    plan = []
    for pestana_plan in marca["pestanas"]:
        valores = hojas.leer(marca["sheet_id"], pestana_plan["nombre"])
        filas, _ = filas_desde_valores(
            valores,
            marca["id"],
            pestana_plan["nombre"],
            int(pestana_plan.get("anio") or ahora.year),
            cfg["columnas"],
            tz,
        )
        plan.extend(filas)

    seguidores = pedir(marca["ig_user_id"], marca["page_token"], fields="followers_count").get(
        "followers_count", ""
    )
    desde = ahora - timedelta(days=10)
    posteos = listar_posteos(
        marca["ig_user_id"], marca["page_token"], desde, pedir, bajar_url, tz
    )
    nuevas = []
    errores = 0
    for media in posteos:
        ts = parse_ts(media["timestamp"], tz)
        edad = (ahora - ts).total_seconds() / 3600
        fmt = formato_de(media)
        corte = corte_pendiente(edad, ya.get(media["id"], set()), fmt == "historia")
        if not corte:
            continue
        try:
            insights = obtener_insights(media, marca["page_token"], pedir)
        except Exception as exc:
            errores += 1
            print(f"  {marca['id']} {media['id']}: {exc}")
            continue
        fila_plan = cruzar_plan(plan, ts, fmt, reglas.omitir_si_contiene)
        registro = armar_registro(
            ahora, marca["id"], ts, fmt, fila_plan, corte, edad, insights, seguidores, media
        )
        nuevas.append(fila_como_lista(registro, encabezado))
        print(
            f"   {registro['Fecha post']} {fmt} {corte} views {registro['Views']} "
            f"alcance {registro['Alcance']} valor {registro['Valor (guard.+comp.)/alcance']}"
        )
    print(f"{marca['id']}: {len(nuevas)} filas nuevas")

    resumen = None
    opciones = cfg.get("grok") or {}
    if (
        cliente is not None
        and not dry_run
        and grok_activo(cfg, env)
        and opciones.get("resumen_metricas", True)
        and not ya_hay_resumen(filas_viejas, encabezado, marca["id"], ahora)
    ):
        resumen = _resumen(cliente, filas_viejas + nuevas, encabezado, marca["id"], ahora)

    if not dry_run and (nuevas or resumen):
        bloque = []
        if sin_encabezado:
            bloque.append(encabezado)
        bloque.extend(nuevas)
        if resumen:
            bloque.append(resumen)
        hojas.agregar(marca["sheet_id"], pestana, bloque)
    return errores


def _resumen(cliente, filas, encabezado, marca, ahora):
    try:
        texto_datos = texto_de_metricas(filas, encabezado, marca, ahora)
    except Exception as exc:
        print(f"{marca}: no pude armar el resumen: {exc}")
        return None
    if not texto_datos.strip():
        print(f"{marca}: sin métricas de la última semana, no hay resumen.")
        return None
    try:
        texto = cliente.completar(INSTRUCCIONES_RESUMEN, texto_datos, max_output_tokens=900)
    except Exception as exc:
        print(f"{marca}: Grok no pudo resumir las métricas: {exc}")
        return None
    print(f"{marca}: resumen semanal listo ({len(texto)} caracteres)")
    return fila_como_lista(
        {
            "Registrado": ahora.strftime("%Y-%m-%d %H:%M"),
            "Marca": marca,
            "Pieza": "Resumen semanal",
            "Corte": "resumen",
            "Origen": "Grok",
            "Nota": texto,
        },
        encabezado,
    )


def _leer_resultados(hojas, sheet_id: str, pestana: str, dry_run: bool):
    try:
        existentes = hojas.leer(sheet_id, pestana)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status not in (400, 404):
            raise
        existentes = []
        if not dry_run and hasattr(hojas, "crear_pestana"):
            hojas.crear_pestana(sheet_id, pestana)
    if existentes and any(normalizar(celda) == normalizar("Media ID") for celda in existentes[0]):
        return existentes, existentes[0], False
    return existentes, list(ENCABEZADO), True


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from cm_publicador.config import cargar_config

    parser = argparse.ArgumentParser(description="Baja métricas de Instagram a la planilla.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--marca", help="id de una sola marca")
    parser.add_argument("--ahora", help="AAAA-MM-DD HH:MM, solo con --dry-run")
    args = parser.parse_args(argv)
    if args.ahora and not args.dry_run:
        print("--ahora solo se usa con --dry-run", file=sys.stderr)
        return 2
    cfg = cargar_config()
    reglas = reglas_desde(cfg)
    if args.ahora:
        ahora = datetime.strptime(args.ahora, "%Y-%m-%d %H:%M").replace(tzinfo=reglas.tz)
    else:
        ahora = datetime.now(reglas.tz)
    return correr(cfg, ahora, dry_run=args.dry_run, solo_marca=args.marca)
