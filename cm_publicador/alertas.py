"""Aviso simple cuando una fila queda en Error o Vencido.

Si ``alertas.habilitadas`` es true y la variable del webhook tiene una URL
http(s), se hace un POST JSON. El cuerpo trae ``text`` y ``content`` para que
lo muestren tanto un incoming webhook de Slack como uno de Discord.
Si el webhook falla, la corrida sigue: la planilla ya quedó escrita.
"""

from __future__ import annotations

import os
from typing import Mapping

import requests


def _url(cfg: dict, env: Mapping[str, str]) -> str:
    alertas = cfg.get("alertas") or {}
    nombre = alertas.get("webhook_env") or "ALERTAS_WEBHOOK_URL"
    return (env.get(nombre) or "").strip()


def enviar_alerta(
    cfg: dict,
    evento: str,
    marca: str,
    nro: int,
    pieza: str,
    detalle: str,
    env: Mapping[str, str] | None = None,
    poster=None,
) -> bool:
    """Devuelve True si el webhook respondió bien. Nunca lanza."""
    env = os.environ if env is None else env
    alertas = cfg.get("alertas") or {}
    if not alertas.get("habilitadas"):
        return False
    url = _url(cfg, env)
    if not url:
        print(f"alerta {evento} (sin webhook): {marca} fila {nro} {pieza}: {detalle}")
        return False
    if not url.startswith(("https://", "http://")):
        print(f"alerta {evento} ignorada: el webhook tiene que ser http(s)")
        return False
    texto = f"cm-publicador: {evento} · {marca} · fila {nro} · {pieza}"
    if detalle:
        texto = f"{texto} · {detalle[:300]}"
    payload = {
        "text": texto,
        "content": texto,
        "evento": evento,
        "marca": marca,
        "fila": nro,
        "pieza": pieza,
        "detalle": (detalle or "")[:500],
    }
    poster = poster or requests.post
    try:
        respuesta = poster(url, json=payload, timeout=15)
        if hasattr(respuesta, "raise_for_status"):
            respuesta.raise_for_status()
        return True
    except Exception as exc:
        print(f"no se pudo enviar la alerta: {type(exc).__name__}")
        return False
