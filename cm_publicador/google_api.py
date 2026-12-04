"""Sheets y Drive con una cuenta de servicio.

El JSON de la cuenta llega por ``GOOGLE_SERVICE_ACCOUNT_JSON``. La cuenta
necesita permiso de edición en cada planilla y de lectura en las carpetas
de Drive donde está el arte.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import requests


class HojasGoogle:
    SCOPES = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive.readonly",
    ]

    def __init__(self, info_json: str):
        from google.auth.transport.requests import AuthorizedSession
        from google.oauth2 import service_account

        info = json.loads(info_json)
        creds = service_account.Credentials.from_service_account_info(info, scopes=self.SCOPES)
        self.s = AuthorizedSession(creds)

    def leer(self, sheet_id: str, pestana: str) -> list[list[str]]:
        rango = requests.utils.quote(f"'{pestana}'!A1:ZZ2000", safe="")
        respuesta = self.s.get(
            f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{rango}"
        )
        respuesta.raise_for_status()
        return respuesta.json().get("values", [])

    def escribir(self, sheet_id: str, pestana: str, celdas: dict[str, str]) -> None:
        data = [{"range": f"'{pestana}'!{a1}", "values": [[valor]]} for a1, valor in celdas.items()]
        respuesta = self.s.post(
            f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values:batchUpdate",
            json={"valueInputOption": "RAW", "data": data},
        )
        respuesta.raise_for_status()

    def agregar(self, sheet_id: str, pestana: str, filas: list[list]) -> None:
        rango = requests.utils.quote(f"'{pestana}'!A1", safe="")
        respuesta = self.s.post(
            f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{rango}:append",
            params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
            json={"values": filas},
        )
        respuesta.raise_for_status()

    def crear_pestana(self, sheet_id: str, titulo: str) -> None:
        respuesta = self.s.post(
            f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}:batchUpdate",
            json={"requests": [{"addSheet": {"properties": {"title": titulo}}}]},
        )
        if respuesta.status_code >= 400 and "already exists" not in respuesta.text:
            respuesta.raise_for_status()

    def archivos(self, carpeta_id: str) -> list[dict]:
        consulta = f"'{carpeta_id}' in parents and trashed=false"
        respuesta = self.s.get(
            "https://www.googleapis.com/drive/v3/files",
            params={
                "q": consulta,
                "fields": "files(id,name,mimeType,size)",
                "pageSize": 50,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            },
        )
        respuesta.raise_for_status()
        return respuesta.json().get("files", [])

    def bajar(self, file_id: str) -> bytes:
        respuesta = self.s.get(
            f"https://www.googleapis.com/drive/v3/files/{file_id}",
            params={"alt": "media"},
        )
        respuesta.raise_for_status()
        return respuesta.content


class HojasCSV:
    """Lectura offline. Un archivo ``<id de marca>.csv`` por marca. Nunca escribe."""

    def __init__(self, carpeta: str | Path):
        self.carpeta = Path(carpeta)

    def leer(self, marca_id: str, pestana: str) -> list[list[str]]:
        ruta = self.carpeta / f"{marca_id}.csv"
        with ruta.open(encoding="utf-8", newline="") as archivo:
            return list(csv.reader(archivo))

    def escribir(self, *args, **kwargs) -> None:
        raise RuntimeError("el modo CSV es solo lectura y no publica")

    def agregar(self, *args, **kwargs) -> None:
        raise RuntimeError("el modo CSV es solo lectura y no publica")
