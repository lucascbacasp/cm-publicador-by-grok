"""Cliente de la Graph API para publicar en Instagram y Facebook.

Los mensajes de error no incluyen el token de página.
"""

from __future__ import annotations

import json
import time

import requests


class MetaError(Exception):
    pass


def pedir_graph(graph: str, path: str, token: str, **params) -> dict:
    params["access_token"] = token
    try:
        respuesta = requests.get(f"{graph}/{path}", params=params, timeout=60)
    except requests.RequestException as exc:
        raise RuntimeError(f"{path}: error de red ({type(exc).__name__})") from None
    return _json_o_error(path, respuesta, token)


def _json_o_error(path: str, respuesta, token: str) -> dict:
    try:
        cuerpo = respuesta.json()
    except ValueError:
        cuerpo = {}
    if respuesta.status_code >= 400 or (isinstance(cuerpo, dict) and "error" in cuerpo):
        mensaje = ""
        if isinstance(cuerpo, dict):
            mensaje = (cuerpo.get("error") or {}).get("message") or ""
        if not mensaje:
            mensaje = respuesta.text or ""
        mensaje = mensaje.replace(token, "***")[:200]
        raise RuntimeError(f"{path}: {mensaje}")
    return cuerpo


class Meta:
    def __init__(
        self,
        token: str,
        page_id: str,
        ig_user_id: str,
        graph_version: str,
        espera: int = 10,
        max_espera: int = 600,
    ):
        self.token = token
        self.page_id = page_id
        self.ig = ig_user_id
        self.graph = f"https://graph.facebook.com/{graph_version}"
        self.version = graph_version
        self.espera = espera
        self.max_espera = max_espera

    def _limpio(self, texto: str) -> str:
        return (texto or "").replace(self.token, "***")[:300]

    def _post(self, path: str, **data):
        data["access_token"] = self.token
        try:
            respuesta = requests.post(f"{self.graph}/{path}", data=data, timeout=120)
        except requests.RequestException as exc:
            raise MetaError(f"{path}: error de red ({type(exc).__name__})") from None
        return self._leer(path, respuesta)

    def _get(self, path: str, **params):
        params["access_token"] = self.token
        try:
            respuesta = requests.get(f"{self.graph}/{path}", params=params, timeout=60)
        except requests.RequestException as exc:
            raise MetaError(f"{path}: error de red ({type(exc).__name__})") from None
        return self._leer(path, respuesta)

    def _leer(self, path: str, respuesta):
        try:
            cuerpo = respuesta.json()
        except ValueError:
            cuerpo = {}
        if respuesta.status_code >= 400 or (isinstance(cuerpo, dict) and "error" in cuerpo):
            mensaje = ""
            if isinstance(cuerpo, dict):
                mensaje = (cuerpo.get("error") or {}).get("message") or ""
            if not mensaje:
                mensaje = respuesta.text or ""
            raise MetaError(f"{path}: {self._limpio(mensaje)}")
        return cuerpo

    def _esperar_contenedor(self, cid: str) -> None:
        transcurrido = 0
        while True:
            estado = self._get(cid, fields="status_code").get("status_code")
            if estado == "FINISHED":
                return
            if estado in ("ERROR", "EXPIRED"):
                raise MetaError(f"contenedor {cid}: {estado}")
            if transcurrido >= self.max_espera:
                raise MetaError(f"contenedor {cid}: sigue en {estado} después de {transcurrido}s")
            time.sleep(self.espera)
            transcurrido += self.espera

    def _publicar_ig(self, cid: str) -> tuple[str, str]:
        self._esperar_contenedor(cid)
        media_id = self._post(f"{self.ig}/media_publish", creation_id=cid)["id"]
        link = self._get(media_id, fields="permalink").get("permalink", "")
        return media_id, link

    def ig_imagen(self, url: str, caption: str) -> tuple[str, str]:
        cid = self._post(f"{self.ig}/media", image_url=url, caption=caption)["id"]
        return self._publicar_ig(cid)

    def ig_carrusel(self, urls: list[str], caption: str) -> tuple[str, str]:
        if not 2 <= len(urls) <= 10:
            raise MetaError(f"un carrusel lleva de 2 a 10 placas (hay {len(urls)})")
        hijos = [
            self._post(f"{self.ig}/media", image_url=url, is_carousel_item="true")["id"] for url in urls
        ]
        for hijo in hijos:
            self._esperar_contenedor(hijo)
        cid = self._post(
            f"{self.ig}/media",
            media_type="CAROUSEL",
            children=",".join(hijos),
            caption=caption,
        )["id"]
        return self._publicar_ig(cid)

    def ig_reel(self, url: str, caption: str) -> tuple[str, str]:
        cid = self._post(
            f"{self.ig}/media",
            media_type="REELS",
            video_url=url,
            caption=caption,
            share_to_feed="true",
        )["id"]
        return self._publicar_ig(cid)

    def ig_historia(self, url_imagen: str | None = None, url_video: str | None = None) -> tuple[str, str]:
        datos = {"video_url": url_video} if url_video else {"image_url": url_imagen}
        cid = self._post(f"{self.ig}/media", media_type="STORIES", **datos)["id"]
        media_id, _ = self._publicar_ig(cid)
        return media_id, ""

    def fb_imagen(self, url: str, mensaje: str) -> tuple[str, str]:
        cuerpo = self._post(f"{self.page_id}/photos", url=url, caption=mensaje)
        post_id = cuerpo.get("post_id") or cuerpo["id"]
        return post_id, f"https://www.facebook.com/{post_id}"

    def fb_carrusel(self, urls: list[str], mensaje: str) -> tuple[str, str]:
        fotos = [self._post(f"{self.page_id}/photos", url=url, published="false")["id"] for url in urls]
        data = {"message": mensaje}
        for i, foto in enumerate(fotos):
            data[f"attached_media[{i}]"] = json.dumps({"media_fbid": foto})
        post_id = self._post(f"{self.page_id}/feed", **data)["id"]
        return post_id, f"https://www.facebook.com/{post_id}"

    def fb_reel(self, url: str, mensaje: str) -> tuple[str, str]:
        video_id = self._post(f"{self.page_id}/video_reels", upload_phase="start")["video_id"]
        try:
            respuesta = requests.post(
                f"https://rupload.facebook.com/video-upload/{self.version}/{video_id}",
                headers={"Authorization": f"OAuth {self.token}", "file_url": url},
                timeout=300,
            )
        except requests.RequestException as exc:
            raise MetaError(f"subida del reel a Facebook: error de red ({type(exc).__name__})") from None
        if respuesta.status_code >= 400:
            raise MetaError(f"subida del reel a Facebook: {self._limpio(respuesta.text)}")
        self._post(
            f"{self.page_id}/video_reels",
            upload_phase="finish",
            video_id=video_id,
            video_state="PUBLISHED",
            description=mensaje,
        )
        return video_id, f"https://www.facebook.com/reel/{video_id}"

    def fb_historia(self, url_imagen: str) -> tuple[str, str]:
        foto = self._post(f"{self.page_id}/photos", url=url_imagen, published="false")["id"]
        cuerpo = self._post(f"{self.page_id}/photo_stories", photo_id=foto)
        return cuerpo.get("post_id", foto), ""


def publicar_fila(meta: Meta, fila, media: dict, redes: set[str]) -> dict:
    """Publica en las redes pedidas.

    Devuelve ``{'ig': (id, link) | Exception, 'fb': ...}``. Una red que falla
    no frena a la otra: la corrida siguiente reintenta solo la que quedó sin ID.
    """
    resultado = {}
    tipo = fila.tipo
    imagenes = media["imagenes"]
    video = media["video"]
    for red in sorted(redes):
        try:
            resultado[red] = _publicar_una(meta, fila, red, tipo, imagenes, video)
        except Exception as exc:
            resultado[red] = exc
    return resultado


def _publicar_una(meta, fila, red: str, tipo: str, imagenes: list[str], video: str | None):
    if tipo == "reel":
        if not video:
            raise MetaError("la carpeta no tiene video")
        if red == "ig":
            return meta.ig_reel(video, fila.get("copy_ig"))
        return meta.fb_reel(video, fila.get("copy_fb"))
    if tipo == "historia":
        if red == "ig":
            if not imagenes and not video:
                raise MetaError("la carpeta no tiene imagen ni video")
            return meta.ig_historia(imagenes[0] if imagenes else None, video)
        if not imagenes:
            raise MetaError("la historia de Facebook necesita una imagen")
        return meta.fb_historia(imagenes[0])
    if tipo == "carrusel":
        if red == "ig":
            return meta.ig_carrusel(imagenes, fila.get("copy_ig"))
        return meta.fb_carrusel(imagenes, fila.get("copy_fb"))
    if not imagenes:
        raise MetaError("la carpeta no tiene imagen")
    if red == "ig":
        return meta.ig_imagen(imagenes[0], fila.get("copy_ig"))
    return meta.fb_imagen(imagenes[0], fila.get("copy_fb"))
