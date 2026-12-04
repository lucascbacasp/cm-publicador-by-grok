"""Configuración no secreta y resolución de marcas.

Los tokens, IDs de página y de planilla no van en el repo. Entran por
variables de entorno (valores ``${NOMBRE}`` en config.json) o, en GitHub
Actions, por el secret ``CM_MARCAS``: un JSON con una marca por bloque.
Sumar una marca es editar ese JSON, no el código.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Mapping

RAIZ = Path(__file__).resolve().parent.parent

_ENV = re.compile(r"^\$\{([A-Za-z_][A-Za-z0-9_]*)\}$")

COLUMNAS_OBLIGATORIAS = (
    "fecha",
    "hora",
    "redes",
    "formato",
    "pieza",
    "copy_ig",
    "copy_fb",
    "estado",
    "drive",
    "aprobacion_dueno",
    "id_ig",
    "id_fb",
    "publicado",
    "link",
    "log",
)

CLAVES_CONFIG = (
    "timezone",
    "graph_version",
    "ventana_horas",
    "max_intentos",
    "columnas",
    "estados_publicables",
)


def ruta_config() -> Path:
    explicita = os.environ.get("CM_CONFIG")
    if explicita:
        return Path(explicita)
    propia = RAIZ / "config.json"
    if propia.is_file():
        return propia
    return RAIZ / "config.example.json"


def cargar_config(path: Path | None = None) -> dict:
    path = path or ruta_config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SystemExit(f"No encuentro la config en {path}. Copiá config.example.json a config.json.")
    except json.JSONDecodeError:
        raise SystemExit(f"La config {path} no es JSON válido.")
    if not isinstance(data, dict):
        raise SystemExit("La config tiene que ser un objeto JSON.")
    faltan = [k for k in CLAVES_CONFIG if k not in data]
    if faltan:
        raise SystemExit(f"Config incompleta, falta: {', '.join(faltan)}.")
    cols = data["columnas"]
    if not isinstance(cols, dict):
        raise SystemExit("config.columnas tiene que ser un objeto.")
    ausentes = [k for k in COLUMNAS_OBLIGATORIAS if k not in cols]
    if ausentes:
        raise SystemExit(f"config.columnas no define: {', '.join(ausentes)}.")
    return data


def resolver_marcas(cfg: dict, env: Mapping[str, str] | None = None) -> list[dict]:
    """Devuelve marcas con los secretos ya resueltos.

    Si ``CM_MARCAS`` tiene un JSON, esa lista reemplaza a ``cfg['marcas']``.
    Así el workflow no cambia cuando se suma una marca.
    """
    env = os.environ if env is None else env
    crudo = (env.get("CM_MARCAS") or "").strip()
    if crudo:
        try:
            marcas = json.loads(crudo)
        except json.JSONDecodeError:
            raise SystemExit("CM_MARCAS no es un JSON válido. Revisá el secret sin pegarlo en el log.")
        if isinstance(marcas, dict):
            marcas = [{"id": clave, **valor} for clave, valor in marcas.items()]
    else:
        marcas = cfg.get("marcas") or []
        if isinstance(marcas, dict):
            marcas = [{"id": clave, **valor} for clave, valor in marcas.items()]
    if not isinstance(marcas, list):
        raise SystemExit("Las marcas tienen que ser una lista.")
    return [_normalizar_marca(m, env) for m in marcas]


def _normalizar_marca(marca: dict, env: Mapping[str, str]) -> dict:
    if not isinstance(marca, dict):
        raise SystemExit("Cada marca tiene que ser un objeto.")
    return {
        "id": str(marca.get("id") or "").strip(),
        "nombre": str(marca.get("nombre") or marca.get("id") or "").strip(),
        "sheet_id": _campo(marca, "sheet_id", env),
        "pestanas": list(marca.get("pestanas") or []),
        "pestana_resultados": str(marca.get("pestana_resultados") or "Resultados"),
        "timezone": str(marca.get("timezone") or ""),
        "page_token": _campo(marca, "page_token", env),
        "page_id": _campo(marca, "page_id", env),
        "ig_user_id": _campo(marca, "ig_user_id", env),
    }


def _campo(marca: dict, campo: str, env: Mapping[str, str]) -> str:
    """Un campo secreto es un literal (en CM_MARCAS) o ``${VAR}``.

    El bloque anidado ``env`` guarda nombres de variables, nunca el secreto.
    Si la variable no está, el resultado es vacío: no se usa el nombre como token.
    """
    bruto = marca.get(campo)
    if bruto not in (None, ""):
        return _interpolar(str(bruto), env)
    anidado = (marca.get("env") or {}).get(campo)
    if anidado in (None, ""):
        return ""
    nombre = str(anidado).strip()
    coincidencia = _ENV.match(nombre)
    if coincidencia:
        return env.get(coincidencia.group(1), "")
    return env.get(nombre, "")


def _interpolar(valor: str, env: Mapping[str, str]) -> str:
    valor = valor.strip()
    coincidencia = _ENV.match(valor)
    if coincidencia:
        return env.get(coincidencia.group(1), "")
    return valor
