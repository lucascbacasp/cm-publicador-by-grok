"""Reglas puras: qué fila se publica, en qué redes, y qué se escribe después."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Reglas:
    ventana_horas: float
    max_intentos: int
    estados_publicables: tuple[str, ...]
    valor_aprobado: str
    lock_minutos: int
    omitir_si_contiene: tuple[str, ...]
    tz: ZoneInfo


@dataclass
class Fila:
    marca: str
    pestana: str
    nro: int
    valores: dict
    anio: int
    tz: ZoneInfo

    def get(self, clave: str) -> str:
        return (self.valores.get(clave) or "").strip()

    @property
    def cuando(self) -> datetime | None:
        fecha = re.match(r"(\d{1,2})/(\d{1,2})", self.get("fecha"))
        hora = re.match(r"(\d{1,2}):(\d{2})", self.get("hora"))
        if not fecha or not hora:
            return None
        try:
            return datetime(
                self.anio,
                int(fecha.group(2)),
                int(fecha.group(1)),
                int(hora.group(1)),
                int(hora.group(2)),
                tzinfo=self.tz,
            )
        except ValueError:
            return None

    @property
    def redes(self) -> set[str]:
        texto = self.get("redes").upper()
        encontradas = set()
        if "IG" in texto:
            encontradas.add("ig")
        if "FB" in texto:
            encontradas.add("fb")
        return encontradas

    def token_omitido(self, tokens: tuple[str, ...]) -> str | None:
        texto = self.get("redes").casefold()
        for token in tokens:
            if token and token.casefold() in texto:
                return token
        return None

    @property
    def tipo(self) -> str:
        """carrusel | imagen | reel | historia."""
        formato = self.get("formato").lower()
        redes = self.get("redes").lower()
        if "historia" in redes or formato.startswith("historia"):
            return "historia"
        if formato.startswith("reel"):
            return "reel"
        if formato.startswith("carrusel"):
            return "carrusel"
        return "imagen"


@dataclass
class Decision:
    publicar: bool
    redes: set[str] = field(default_factory=set)
    motivo: str = ""
    vencida: bool = False


def _omitir(cfg: dict) -> tuple[str, ...]:
    # Una lista vacía apaga el filtro. Si la clave no está, el default es "colab".
    if "omitir_si_contiene" not in cfg or cfg["omitir_si_contiene"] is None:
        return ("colab",)
    return tuple(cfg["omitir_si_contiene"])


def reglas_desde(cfg: dict) -> Reglas:
    return Reglas(
        ventana_horas=float(cfg["ventana_horas"]),
        max_intentos=int(cfg["max_intentos"]),
        estados_publicables=tuple(cfg["estados_publicables"]),
        valor_aprobado=str(cfg.get("valor_aprobado") or "Aprobado"),
        lock_minutos=int(cfg.get("lock_minutos", 30)),
        omitir_si_contiene=_omitir(cfg),
        tz=ZoneInfo(cfg["timezone"]),
    )


def decidir(fila: Fila, ahora: datetime, reglas: Reglas) -> Decision:
    """¿Se publica esta fila ahora, y en qué redes?

    El orden importa: una fila sin aprobación no se marca vencida, aunque
    haya pasado la hora. Vencido significa que debía salir y no salió.
    """
    token = fila.token_omitido(reglas.omitir_si_contiene)
    if token:
        return Decision(False, motivo=f"omitida: la celda Redes contiene '{token}'")
    if fila.get("aprobacion_dueno") != reglas.valor_aprobado:
        detalle = fila.get("aprobacion_dueno") or "sin respuesta"
        return Decision(False, motivo=f"dueño: {detalle}")
    if fila.get("estado") not in reglas.estados_publicables:
        return Decision(False, motivo=f"estado interno: {fila.get('estado') or 'vacío'}")
    if not fila.get("drive"):
        return Decision(False, motivo="sin pieza en Drive")
    cuando = fila.cuando
    if cuando is None:
        return Decision(False, motivo="fecha u hora ilegible")
    if ahora < cuando:
        return Decision(False, motivo=f"programado {cuando:%d/%m %H:%M}")
    if not fila.redes:
        return Decision(False, motivo="sin red IG o FB")
    faltan = {red for red in fila.redes if not fila.get(f"id_{red}")}
    if not faltan:
        return Decision(False, motivo="ya publicado")
    hechos = intentos(fila.get("log"))
    if hechos >= reglas.max_intentos:
        return Decision(False, motivo=f"sin más reintentos ({hechos})")
    if fila.get("log").startswith("Publicando") and not lock_vencido(
        fila.get("log"), ahora, fila.tz, reglas.lock_minutos
    ):
        return Decision(False, motivo="otra corrida está publicando")
    if ahora > cuando + timedelta(hours=reglas.ventana_horas):
        return Decision(False, motivo="fuera de ventana", vencida=True)
    return Decision(True, redes=faltan)


def intentos(log: str) -> int:
    hallado = re.search(r"intento (\d+)", log or "")
    return int(hallado.group(1)) if hallado else 0


def lock_vencido(log: str, ahora: datetime, tz: ZoneInfo, minutos: int) -> bool:
    hallado = re.search(r"Publicando (\d{4}-\d{2}-\d{2} \d{2}:\d{2})", log or "")
    if not hallado:
        return True
    momento = datetime.strptime(hallado.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    return ahora - momento > timedelta(minutes=minutos)


def texto_publicando(ahora: datetime, intento: int) -> str:
    return f"Publicando {ahora:%Y-%m-%d %H:%M} (intento {intento})"


def texto_vencido(ahora: datetime, horas: float) -> str:
    return (
        f"Vencido {ahora:%Y-%m-%d %H:%M}: no salió dentro de la ventana "
        f"de {horas:g} h. Revisar a mano."
    )


def cambios_de_publicacion(
    fila: Fila, resultado: dict, ahora: datetime, intento: int
) -> tuple[dict[str, str], list[str]]:
    """Traduce el resultado por red a celdas lógicas y a la lista de fallas.

    Una red que falla no borra el ID de la que salió bien. El contador de
    intentos es de la fila: a la siguiente corrida solo se reintenta la red
    que sigue sin ID, hasta ``max_intentos``.
    """
    if not resultado:
        return {}, ["sin resultado"]
    cambios: dict[str, str] = {}
    fallas: list[str] = []
    links = [fila.get("link")] if fila.get("link") else []
    for red, valor in resultado.items():
        if isinstance(valor, Exception):
            fallas.append(f"{red.upper()}: {valor}")
        else:
            cambios[f"id_{red}"] = str(valor[0])
            if valor[1]:
                links.append(valor[1])
    if any(not isinstance(valor, Exception) for valor in resultado.values()):
        cambios["publicado"] = ahora.strftime("%Y-%m-%d %H:%M")
        cambios["link"] = " · ".join(links)
    if fallas:
        cambios["log"] = (
            f"Error (intento {intento}) {ahora:%Y-%m-%d %H:%M}: " + " | ".join(fallas)
        )
    else:
        cambios["log"] = f"OK {ahora:%Y-%m-%d %H:%M}"
        cambios["estado"] = "Publicado"
    return cambios, fallas


def credenciales_faltantes(marca: dict, redes: set[str]) -> str | None:
    if not marca.get("page_token"):
        return "falta page_token"
    if "fb" in redes and not marca.get("page_id"):
        return "falta page_id"
    if "ig" in redes and not marca.get("ig_user_id"):
        return "falta ig_user_id"
    return None
