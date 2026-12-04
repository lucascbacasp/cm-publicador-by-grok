"""Revisión de copys y resumen de métricas con la API de xAI.

Está apagado salvo que ``grok.habilitado`` sea true y exista ``XAI_API_KEY``.
No aprueba filas ni llama a Meta. ``store`` va en false para no dejar el copy
guardado del lado de xAI.
"""

from __future__ import annotations

import os
from typing import Mapping

import requests

INSTRUCCIONES_COPY = (
    "Sos un editor de copys para redes de una marca. Revisá el texto y respondé "
    "en español, breve, con tres partes: 1) Observación (una o dos frases). "
    "2) Copy sugerido. 3) Hashtags, solo si aportan; si no, escribí "
    "'sin hashtags nuevos'. No inventes precios, descuentos, datos ni promesas "
    "que no estén en el copy original. No apruebes ni rechaces la publicación: "
    "eso lo decide una persona."
)

INSTRUCCIONES_RESUMEN = (
    "Sos un analista de contenidos. Te paso filas de métricas de Instagram ya "
    "calculadas. Escribí un resumen en español de hasta 8 líneas: qué funcionó, "
    "qué conviene repetir y qué mirar. Usá solo cifras que aparecen en los datos. "
    "Si falta un dato, no lo estimes. No recomiendes publicar nada."
)


class Grok:
    def __init__(self, api_key: str, modelo: str, api_base: str, poster=None):
        self.api_key = api_key
        self.modelo = modelo
        self.api_base = api_base.rstrip("/")
        self.poster = poster or requests.post

    def completar(self, instructions: str, user: str, max_output_tokens: int = 700) -> str:
        respuesta = self.poster(
            f"{self.api_base}/responses",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.modelo,
                "store": False,
                "max_output_tokens": max_output_tokens,
                "input": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": user},
                ],
            },
            timeout=120,
        )
        if hasattr(respuesta, "status_code") and respuesta.status_code >= 400:
            raise RuntimeError(f"Grok respondió {respuesta.status_code}")
        if hasattr(respuesta, "raise_for_status"):
            respuesta.raise_for_status()
        return extraer_texto(respuesta.json())


def extraer_texto(data: dict) -> str:
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"].strip()
    partes: list[str] = []
    for item in data.get("output") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "message":
            contenido = item.get("content")
            if isinstance(contenido, str) and contenido.strip():
                partes.append(contenido.strip())
            elif isinstance(contenido, list):
                for bloque in contenido:
                    if isinstance(bloque, dict) and bloque.get("type") in ("output_text", "text"):
                        if bloque.get("text"):
                            partes.append(bloque["text"])
        elif item.get("type") == "output_text" and item.get("text"):
            partes.append(item["text"])
    texto = "\n".join(parte.strip() for parte in partes if parte and parte.strip()).strip()
    if not texto:
        raise RuntimeError("Grok no devolvió texto")
    return texto


def grok_activo(cfg: dict, env: Mapping[str, str] | None = None) -> bool:
    """El flag es grok.habilitado, salvo que GROK_HABILITADO lo pise."""
    env = os.environ if env is None else env
    flag = (env.get("GROK_HABILITADO") or "").strip().lower()
    if flag in {"1", "si", "sí", "true", "yes"}:
        return True
    if flag in {"0", "no", "false"}:
        return False
    return bool((cfg.get("grok") or {}).get("habilitado"))


def cliente_grok(cfg: dict, env: Mapping[str, str] | None = None) -> Grok | None:
    env = os.environ if env is None else env
    opciones = cfg.get("grok") or {}
    if not grok_activo(cfg, env):
        return None
    clave = (env.get("XAI_API_KEY") or "").strip()
    if not clave:
        print("Grok está habilitado pero falta XAI_API_KEY: se omite.")
        return None
    return Grok(
        clave,
        opciones.get("modelo") or "grok-4.7",
        opciones.get("api_base") or "https://api.x.ai/v1",
    )


def fila_para_revisar(fila, reglas, hay_columna: bool) -> bool:
    """Solo filas que todavía no aprobó el dueño y no tienen sugerencia."""
    if not hay_columna:
        return False
    if fila.get("sugerencia_grok"):
        return False
    if not (fila.get("copy_ig") or fila.get("copy_fb")):
        return False
    if fila.get("aprobacion_dueno") == reglas.valor_aprobado:
        return False
    if fila.get("estado") == "Publicado":
        return False
    return True


def pedido_de_copy(fila) -> str:
    return (
        f"Marca: {fila.marca}\n"
        f"Formato: {fila.get('formato') or fila.tipo}\n"
        f"Redes: {fila.get('redes')}\n"
        f"Pieza: {fila.get('pieza')}\n"
        f"Copy Instagram:\n{fila.get('copy_ig')}\n\n"
        f"Copy Facebook:\n{fila.get('copy_fb')}\n"
    )


def revisar_copy(grok: Grok, fila) -> str:
    return grok.completar(INSTRUCCIONES_COPY, pedido_de_copy(fila))
