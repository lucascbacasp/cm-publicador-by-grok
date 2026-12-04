"""Lectura de filas por encabezado y traducción a celdas A1."""

from __future__ import annotations

import re
from zoneinfo import ZoneInfo

from cm_publicador.config import COLUMNAS_OBLIGATORIAS
from cm_publicador.modelo import Fila

OPCIONALES = ("pilar", "gancho", "sugerencia_grok")
_A1 = re.compile(r"^([A-Z]+)(\d+)$")


def letra(indice: int) -> str:
    """0 → A, 25 → Z, 26 → AA."""
    n = indice + 1
    salida = ""
    while n:
        n, resto = divmod(n - 1, 26)
        salida = chr(65 + resto) + salida
    return salida


def normalizar(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip()).casefold()


def mapear_encabezados(encabezados: list[str], columnas: dict[str, str]) -> dict[str, int]:
    """Clave interna → índice. Los encabezados se comparan sin distinguir mayúsculas."""
    posiciones: dict[str, int] = {}
    for i, encabezado in enumerate(encabezados):
        clave = normalizar(encabezado)
        if clave and clave not in posiciones:
            posiciones[clave] = i
    indice: dict[str, int] = {}
    for clave, nombre in columnas.items():
        ubicacion = posiciones.get(normalizar(nombre))
        if ubicacion is not None:
            indice[clave] = ubicacion
    return indice


def filas_desde_valores(
    valores: list[list[str]],
    marca: str,
    pestana: str,
    anio: int,
    columnas: dict[str, str],
    tz: ZoneInfo,
) -> tuple[list[Fila], dict[str, int]]:
    if not valores:
        return [], {}
    indice = mapear_encabezados(valores[0], columnas)
    faltan = [columnas[clave] for clave in COLUMNAS_OBLIGATORIAS if clave not in indice]
    if faltan:
        raise ValueError(f"en '{pestana}' faltan columnas: {', '.join(faltan)}")
    filas: list[Fila] = []
    for nro, row in enumerate(valores[1:], start=2):
        datos = {clave: (row[i] if i < len(row) else "") for clave, i in indice.items()}
        if str(datos.get("fecha") or "").strip():
            filas.append(Fila(marca, pestana, nro, datos, anio, tz))
    return filas, indice


def celdas_a1(indice: dict[str, int], nro: int, cambios: dict[str, str]) -> dict[str, str]:
    salida = {}
    for clave, valor in cambios.items():
        if clave not in indice:
            continue
        salida[f"{letra(indice[clave])}{nro}"] = valor
    return salida


def partir_a1(a1: str) -> tuple[int, int]:
    hallado = _A1.match(a1)
    if not hallado:
        raise ValueError(f"celda inválida: {a1}")
    letras, nro = hallado.group(1), int(hallado.group(2))
    indice = 0
    for caracter in letras:
        indice = indice * 26 + (ord(caracter) - 64)
    return indice - 1, nro
