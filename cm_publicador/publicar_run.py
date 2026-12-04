"""Corrida del publicador.

Solo llama a Meta cuando ``decidir`` dice que la fila está aprobada, en
ventana y todavía le falta una red. Grok, si está prendido, escribe una
sugerencia en filas que el dueño todavía no aprobó y no toca nada más.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from cm_publicador.alertas import enviar_alerta
from cm_publicador.config import resolver_marcas
from cm_publicador.google_api import HojasCSV, HojasGoogle
from cm_publicador.grok_api import (
    INSTRUCCIONES_COPY,
    cliente_grok,
    fila_para_revisar,
    grok_activo,
    pedido_de_copy,
)
from cm_publicador.hojas import celdas_a1, filas_desde_valores
from cm_publicador.hosting import nombre_seguro, segmento, subir_publico
from cm_publicador.meta_api import Meta, publicar_fila
from cm_publicador.modelo import (
    cambios_de_publicacion,
    credenciales_faltantes,
    decidir,
    intentos,
    reglas_desde,
    texto_publicando,
    texto_vencido,
)


def id_carpeta(link: str) -> str:
    hallado = re.search(r"/folders/([\w-]+)", link) or re.search(r"[?&]id=([\w-]+)", link)
    if not hallado:
        raise ValueError("el link de Drive no es de una carpeta")
    return hallado.group(1)


def orden_placa(nombre: str) -> tuple:
    hallado = re.search(r"_P(\d+)\.", nombre) or re.search(r"placa (\d+)", nombre, re.IGNORECASE)
    return (int(hallado.group(1)) if hallado else 999, nombre)


def resolver_media(hojas, fila, cfg: dict, env, poster=None) -> dict:
    carpeta = id_carpeta(fila.get("drive"))
    archivos = hojas.archivos(carpeta)
    imagenes = sorted(
        [f for f in archivos if (f.get("mimeType") or "").startswith("image/")],
        key=lambda f: orden_placa(f.get("name") or ""),
    )
    videos = [f for f in archivos if (f.get("mimeType") or "").startswith("video/")]
    cuando = fila.cuando
    if cuando is None:
        raise ValueError("fecha u hora ilegible")
    fecha = cuando.strftime("%Y-%m-%d")
    prefijo = f"{segmento(fila.marca)}/{fecha}"
    salida = {"imagenes": [], "video": None}
    for archivo in imagenes:
        salida["imagenes"].append(
            _subir(hojas, archivo, prefijo, cfg, env, poster)
        )
    if videos:
        salida["video"] = _subir(hojas, videos[0], prefijo, cfg, env, poster)
    return salida


def _subir(hojas, archivo: dict, prefijo: str, cfg: dict, env, poster) -> str:
    nombre = nombre_seguro(archivo.get("name") or "archivo")
    datos = hojas.bajar(archivo["id"])
    mime = archivo.get("mimeType") or "application/octet-stream"
    return subir_publico(f"{prefijo}/{nombre}", datos, mime, cfg, env=env, poster=poster)


def _tz(marca: dict, reglas) -> ZoneInfo:
    if marca.get("timezone"):
        return ZoneInfo(marca["timezone"])
    return reglas.tz


def _escribir(hojas, sheet_id: str, pestana: str, indice: dict, nro: int, cambios: dict) -> None:
    celdas = celdas_a1(indice, nro, cambios)
    if celdas:
        hojas.escribir(sheet_id, pestana, celdas)


def _alertar(cfg, env, poster, evento: str, marca: str, fila, detalle: str) -> None:
    print(f"  ! {marca} fila {fila.nro} {evento}: {detalle}")
    enviar_alerta(
        cfg,
        evento,
        marca,
        fila.nro,
        fila.get("pieza"),
        detalle,
        env=env,
        poster=poster,
    )


def correr(
    cfg: dict,
    ahora: datetime,
    dry_run: bool = False,
    solo_marca: str | None = None,
    csv_dir: str | None = None,
    revisar: bool = False,
    env=None,
    hojas=None,
    meta_factory=None,
    resolver=None,
    grok=None,
    poster_alerta=None,
) -> int:
    env = os.environ if env is None else env
    reglas = reglas_desde(cfg)
    marcas = resolver_marcas(cfg, env)
    if solo_marca and solo_marca not in {m["id"] for m in marcas}:
        print(f"No existe la marca '{solo_marca}'.")
        return 1
    if revisar:
        return _revisar(cfg, reglas, marcas, ahora, dry_run, solo_marca, env, hojas, grok)
    if csv_dir:
        hojas = HojasCSV(csv_dir)
        dry_run = True
    elif hojas is None:
        if not env.get("GOOGLE_SERVICE_ACCOUNT_JSON"):
            print(
                "Sin credenciales de Google. Para probar sin ellas: "
                'python publicar.py --csv ejemplos --dry-run --ahora "2026-12-02 12:35"'
            )
            return 0 if dry_run else 1
        hojas = HojasGoogle(env["GOOGLE_SERVICE_ACCOUNT_JSON"])

    cliente = None
    opciones = cfg.get("grok") or {}
    if not dry_run and grok_activo(cfg, env) and opciones.get("revisar_copys", True):
        cliente = grok if grok is not None else cliente_grok(cfg, env)

    errores = 0
    for marca in marcas:
        if solo_marca and marca["id"] != solo_marca:
            continue
        if not marca["id"]:
            print("Hay una marca sin id: se omite.")
            errores += 1
            continue
        if not marca["pestanas"]:
            print(f"{marca['id']}: sin pestañas, se omite.")
            errores += 1
            continue
        try:
            errores += _marca(
                cfg,
                reglas,
                marca,
                ahora,
                dry_run,
                bool(csv_dir),
                env,
                hojas,
                meta_factory,
                resolver,
                cliente,
                poster_alerta,
            )
        except Exception as exc:
            errores += 1
            print(f"{marca['id']}: {exc}")
    return 1 if errores else 0


def _revisar(cfg, reglas, marcas, ahora, dry_run, solo_marca, env, hojas, grok) -> int:
    if not grok_activo(cfg, env):
        print("Revisión con Grok apagada: activá el flag y definí XAI_API_KEY.")
        return 1
    cliente = grok if grok is not None else cliente_grok(cfg, env)
    if cliente is None:
        return 1
    if hojas is None:
        if not env.get("GOOGLE_SERVICE_ACCOUNT_JSON"):
            print("Sin credenciales de Google no se pueden leer ni escribir sugerencias.")
            return 1
        hojas = HojasGoogle(env["GOOGLE_SERVICE_ACCOUNT_JSON"])
    fallas = 0
    for marca in marcas:
        if solo_marca and marca["id"] != solo_marca:
            continue
        for pestana in marca["pestanas"]:
            fallas += _revisar_pestana(
                cfg, reglas, marca, pestana, ahora, dry_run, env, hojas, cliente
            )
    return 1 if fallas else 0


def _revisar_pestana(cfg, reglas, marca, pestana, ahora, dry_run, env, hojas, cliente) -> int:
    tz = _tz(marca, reglas)
    anio = int(pestana.get("anio") or ahora.year)
    valores = hojas.leer(marca["sheet_id"], pestana["nombre"])
    filas, indice = filas_desde_valores(
        valores, marca["id"], pestana["nombre"], anio, cfg["columnas"], tz
    )
    if "sugerencia_grok" not in indice:
        print(f"{marca['id']} / {pestana['nombre']}: sin columna de sugerencia, no se revisan copys.")
        return 0
    fallas = 0
    for fila in filas:
        if not fila_para_revisar(fila, reglas, True):
            continue
        try:
            texto = cliente.completar(INSTRUCCIONES_COPY, pedido_de_copy(fila))
        except Exception as exc:
            fallas += 1
            print(f"  grok no pudo revisar la fila {fila.nro}: {exc}")
            continue
        print(f"  grok {marca['id']} fila {fila.nro}: sugerencia lista ({len(texto)} caracteres)")
        if dry_run:
            print(texto)
            continue
        _escribir(
            hojas,
            marca["sheet_id"],
            pestana["nombre"],
            indice,
            fila.nro,
            {"sugerencia_grok": texto},
        )
    return fallas


def _marca(
    cfg, reglas, marca, ahora, dry_run, csv, env, hojas, meta_factory, resolver, cliente, poster
) -> int:
    errores = 0
    pestanas = marca["pestanas"][:1] if csv else marca["pestanas"]
    if not csv and not marca["sheet_id"]:
        print(f"{marca['id']}: sin sheet_id, se omite.")
        return 1
    for pestana in pestanas:
        tz = _tz(marca, reglas)
        anio = int(pestana.get("anio") or ahora.year)
        clave = marca["id"] if csv else marca["sheet_id"]
        try:
            valores = hojas.leer(clave, pestana["nombre"])
            filas, indice = filas_desde_valores(
                valores, marca["id"], pestana["nombre"], anio, cfg["columnas"], tz
            )
        except ValueError as exc:
            print(f"{marca['id']} / {pestana['nombre']}: {exc}")
            errores += 1
            continue
        if cliente is not None and "sugerencia_grok" in indice:
            _sugerir(marca, pestana, filas, indice, reglas, hojas, cliente, dry_run)
        for fila in filas:
            errores += _fila(
                cfg,
                reglas,
                marca,
                pestana,
                fila,
                indice,
                ahora,
                dry_run,
                env,
                hojas,
                meta_factory,
                resolver,
                poster,
            )
    return errores


def _sugerir(marca, pestana, filas, indice, reglas, hojas, cliente, dry_run) -> None:
    for fila in filas:
        if not fila_para_revisar(fila, reglas, True):
            continue
        try:
            texto = cliente.completar(INSTRUCCIONES_COPY, pedido_de_copy(fila))
        except Exception as exc:
            print(f"  grok no pudo revisar la fila {fila.nro}: {exc}")
            continue
        print(f"  grok {marca['id']} fila {fila.nro}: sugerencia lista ({len(texto)} caracteres)")
        if dry_run:
            continue
        _escribir(
            hojas, marca["sheet_id"], pestana["nombre"], indice, fila.nro, {"sugerencia_grok": texto}
        )
        fila.valores["sugerencia_grok"] = texto


def _fila(
    cfg, reglas, marca, pestana, fila, indice, ahora, dry_run, env, hojas, meta_factory, resolver, poster
) -> int:
    decision = decidir(fila, ahora, reglas)
    etiqueta = f"{marca['id']} {fila.get('fecha')} {fila.get('hora')} {fila.get('pieza')[:40]}"
    if decision.vencida and not dry_run and "vencido" not in fila.get("log").lower():
        texto = texto_vencido(ahora, reglas.ventana_horas)
        _escribir(hojas, marca["sheet_id"], pestana["nombre"], indice, fila.nro, {"log": texto})
        _alertar(cfg, env, poster, "vencido", marca["id"], fila, texto)
    if not decision.publicar:
        if dry_run:
            print(f"  · {etiqueta}: {decision.motivo}")
        return 0
    print(f"→ {etiqueta}: publicar en {', '.join(sorted(decision.redes))} ({fila.tipo})")
    if dry_run:
        return 0
    falta = credenciales_faltantes(marca, decision.redes)
    if falta:
        detalle = f"configuración: {falta}"
        _escribir(
            hojas,
            marca["sheet_id"],
            pestana["nombre"],
            indice,
            fila.nro,
            {"log": f"Error de configuración {ahora:%Y-%m-%d %H:%M}: {falta}"},
        )
        _alertar(cfg, env, poster, "error", marca["id"], fila, detalle)
        return 1
    intento = intentos(fila.get("log")) + 1
    _escribir(
        hojas,
        marca["sheet_id"],
        pestana["nombre"],
        indice,
        fila.nro,
        {"log": texto_publicando(ahora, intento)},
    )
    fabrica = meta_factory or _meta_por_defecto
    resolver_media_fn = resolver or resolver_media
    try:
        meta = fabrica(marca, cfg)
        media = resolver_media_fn(hojas, fila, cfg, env)
        resultado = publicar_fila(meta, fila, media, decision.redes)
    except Exception as exc:
        resultado = {red: exc for red in decision.redes}
    cambios, fallas = cambios_de_publicacion(fila, resultado, ahora, intento)
    _escribir(hojas, marca["sheet_id"], pestana["nombre"], indice, fila.nro, cambios)
    if fallas:
        _alertar(cfg, env, poster, "error", marca["id"], fila, " | ".join(fallas))
        print("   " + " | ".join(fallas))
        return 1
    print("   OK")
    return 0


def _meta_por_defecto(marca: dict, cfg: dict) -> Meta:
    return Meta(
        marca["page_token"],
        marca["page_id"],
        marca["ig_user_id"],
        cfg["graph_version"],
    )


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from cm_publicador.config import cargar_config

    parser = argparse.ArgumentParser(description="Publica en Instagram y Facebook lo que el dueño aprobó.")
    parser.add_argument("--dry-run", action="store_true", help="muestra qué haría, sin escribir ni publicar")
    parser.add_argument("--ahora", help="AAAA-MM-DD HH:MM, solo con --dry-run, --csv o --revisar")
    parser.add_argument("--marca", help="id de una sola marca")
    parser.add_argument("--csv", help="carpeta con <id>.csv por marca; nunca publica")
    parser.add_argument(
        "--revisar",
        action="store_true",
        help="pide a Grok una sugerencia de copy para filas aún no aprobadas; no publica",
    )
    args = parser.parse_args(argv)
    if args.ahora and not (args.dry_run or args.csv or args.revisar):
        print("--ahora solo se usa con --dry-run, --csv o --revisar", file=sys.stderr)
        return 2
    cfg = cargar_config()
    reglas = reglas_desde(cfg)
    if args.ahora:
        ahora = datetime.strptime(args.ahora, "%Y-%m-%d %H:%M").replace(tzinfo=reglas.tz)
    else:
        ahora = datetime.now(reglas.tz)
    return correr(
        cfg,
        ahora,
        dry_run=args.dry_run,
        solo_marca=args.marca,
        csv_dir=args.csv,
        revisar=args.revisar,
    )
