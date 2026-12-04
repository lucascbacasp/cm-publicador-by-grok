"""Armado de filas y una planilla en memoria para los tests."""

from __future__ import annotations

from copy import deepcopy

from cm_publicador.config import RAIZ, cargar_config
from cm_publicador.hojas import partir_a1
from cm_publicador.modelo import Fila, Reglas

TZ_NOMBRE = "America/Argentina/Buenos_Aires"

ENCABEZADO_PLAN = [
    "Fecha",
    "Hora",
    "Redes",
    "Formato",
    "Pilar",
    "Pieza",
    "Gancho",
    "Copy IG",
    "Copy FB",
    "Estado",
    "Drive",
    "Aprobado",
    "ID Instagram",
    "ID Facebook",
    "Publicado",
    "Link",
    "Log",
    "Sugerencia Grok",
]

DRIVE = "https://drive.google.com/drive/folders/carpetaDemo"


def reglas(**cambios) -> Reglas:
    from zoneinfo import ZoneInfo

    datos = dict(
        ventana_horas=3,
        max_intentos=3,
        estados_publicables=("Generado (a revisar)", "Aprobado"),
        valor_aprobado="Aprobado",
        lock_minutos=30,
        omitir_si_contiene=("colab",),
        tz=ZoneInfo(TZ_NOMBRE),
    )
    datos.update(cambios)
    return Reglas(**datos)


def fila(**cambios) -> Fila:
    from zoneinfo import ZoneInfo

    meta = {
        "marca": cambios.pop("marca", "ejemplo"),
        "nro": cambios.pop("nro", 2),
        "anio": cambios.pop("anio", 2026),
        "tz": cambios.pop("tz", ZoneInfo(TZ_NOMBRE)),
    }
    valores = {
        "fecha": "02/12",
        "hora": "12:00",
        "redes": "IG+FB",
        "formato": "Foto",
        "pieza": "Pieza demo",
        "copy_ig": "hola ig",
        "copy_fb": "hola fb",
        "estado": "Aprobado",
        "drive": DRIVE,
        "aprobacion_dueno": "Aprobado",
        "id_ig": "",
        "id_fb": "",
        "publicado": "",
        "link": "",
        "log": "",
        "pilar": "Producto",
        "gancho": "gancho",
        "sugerencia_grok": "",
    }
    valores.update(cambios)
    return Fila(meta["marca"], "Programación", meta["nro"], valores, meta["anio"], meta["tz"])


def cfg_base() -> dict:
    cfg = deepcopy(cargar_config(RAIZ / "config.example.json"))
    cfg["marcas"] = [
        {
            "id": "ejemplo",
            "nombre": "Marca de ejemplo",
            "sheet_id": "sheet-demo",
            "pestanas": [{"nombre": "Programación", "anio": 2026}],
            "pestana_resultados": "Resultados",
            "page_token": "token-demo",
            "page_id": "page-demo",
            "ig_user_id": "ig-demo",
        }
    ]
    cfg["alertas"]["habilitadas"] = False
    cfg["grok"]["habilitado"] = False
    return cfg


def renglon(encabezado=None, **kwargs) -> list[str]:
    encabezado = encabezado or ENCABEZADO_PLAN
    base = {nombre: "" for nombre in ENCABEZADO_PLAN}
    base.update(
        {
            "Fecha": "02/12",
            "Hora": "12:00",
            "Redes": "IG+FB",
            "Formato": "Foto",
            "Pilar": "Producto",
            "Pieza": "Pieza demo",
            "Gancho": "gancho",
            "Copy IG": "hola ig",
            "Copy FB": "hola fb",
            "Estado": "Aprobado",
            "Drive": DRIVE,
            "Aprobado": "Aprobado",
        }
    )
    base.update(kwargs)
    return [base.get(nombre, "") for nombre in encabezado]


def tabla_plan(*filas, encabezado=None) -> list[list[str]]:
    encabezado = encabezado or ENCABEZADO_PLAN
    return [list(encabezado), *filas]


def valor_en(tabla, nro: int, nombre: str, encabezado=None) -> str:
    encabezado = encabezado or ENCABEZADO_PLAN
    return tabla[nro - 1][encabezado.index(nombre)]


class Memoria:
    def __init__(self, tablas: dict | None = None):
        self.tablas = tablas or {}
        self.escrituras: list[tuple] = []

    def leer(self, sheet_id: str, pestana: str) -> list[list[str]]:
        tabla = self.tablas.setdefault((sheet_id, pestana), [])
        return [list(fila) for fila in tabla]

    def escribir(self, sheet_id: str, pestana: str, celdas: dict[str, str]) -> None:
        tabla = self.tablas.setdefault((sheet_id, pestana), [])
        for a1, valor in celdas.items():
            col, nro = partir_a1(a1)
            while len(tabla) < nro:
                tabla.append([])
            fila = list(tabla[nro - 1])
            while len(fila) <= col:
                fila.append("")
            fila[col] = valor
            tabla[nro - 1] = fila
        self.escrituras.append((sheet_id, pestana, dict(celdas)))

    def agregar(self, sheet_id: str, pestana: str, filas: list[list]) -> None:
        self.tablas.setdefault((sheet_id, pestana), []).extend(filas)

    def crear_pestana(self, sheet_id: str, titulo: str) -> None:
        self.tablas.setdefault((sheet_id, titulo), [])

    def archivos(self, carpeta_id: str) -> list[dict]:
        return []

    def bajar(self, file_id: str) -> bytes:
        return b""


class MetaOk:
    def __init__(self, llamadas=None):
        self.llamadas = llamadas if llamadas is not None else []

    def ig_imagen(self, url, caption):
        self.llamadas.append(("ig", caption))
        return ("ig-ok", "https://instagram.com/p/ok")

    def fb_imagen(self, url, mensaje):
        self.llamadas.append(("fb", mensaje))
        return ("fb-ok", "https://facebook.com/ok")

    def ig_historia(self, url_imagen=None, url_video=None):
        self.llamadas.append(("ig-historia", url_imagen))
        return ("ig-h", "")

    def fb_historia(self, url_imagen):
        self.llamadas.append(("fb-historia", url_imagen))
        return ("fb-h", "")

    def ig_carrusel(self, urls, caption):
        self.llamadas.append(("ig-carrusel", caption))
        return ("ig-c", "https://instagram.com/p/c")

    def fb_carrusel(self, urls, mensaje):
        self.llamadas.append(("fb-carrusel", mensaje))
        return ("fb-c", "https://facebook.com/c")

    def ig_reel(self, url, caption):
        self.llamadas.append(("ig-reel", caption))
        return ("ig-r", "https://instagram.com/reel/r")

    def fb_reel(self, url, mensaje):
        self.llamadas.append(("fb-reel", mensaje))
        return ("fb-r", "https://facebook.com/reel/r")


def media_fija(hojas, fila, cfg, env):
    return {"imagenes": ["https://cdn.ejemplo/a.jpg"], "video": "https://cdn.ejemplo/a.mp4"}
