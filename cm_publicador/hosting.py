"""Sube el arte de Drive a un bucket público.

La API de Meta descarga el archivo desde una URL pública. Un link de Drive
no le sirve. El hosting que trae el script es Supabase Storage.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Mapping

import requests

_SEGURO = re.compile(r"[^A-Za-z0-9._-]+")


def nombre_seguro(nombre: str) -> str:
    base = Path(nombre or "").name
    limpio = _SEGURO.sub("_", base).strip("._") or "archivo"
    return limpio[:120]


def segmento(valor: str) -> str:
    limpio = _SEGURO.sub("_", valor or "").strip("._") or "marca"
    return limpio[:60]


def subir_publico(
    ruta: str,
    datos: bytes,
    mime: str,
    cfg: dict,
    env: Mapping[str, str] | None = None,
    poster=None,
) -> str:
    env = os.environ if env is None else env
    base = env["SUPABASE_URL"].rstrip("/")
    clave = env["SUPABASE_SERVICE_KEY"]
    bucket = cfg["bucket"]
    headers = {"apikey": clave, "Content-Type": mime, "x-upsert": "true"}
    if not clave.startswith("sb_"):
        headers["Authorization"] = f"Bearer {clave}"
    poster = poster or requests.post
    respuesta = poster(
        f"{base}/storage/v1/object/{bucket}/{ruta}",
        data=datos,
        headers=headers,
        timeout=120,
    )
    respuesta.raise_for_status()
    return f"{base}/storage/v1/object/public/{bucket}/{ruta}"
