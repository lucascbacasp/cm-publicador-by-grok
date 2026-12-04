import pytest

from cm_publicador.hosting import nombre_seguro, subir_publico
from cm_publicador.publicar_run import id_carpeta, orden_placa, resolver_media

from ayuda import fila


def test_url_publica_y_claves():
    def poster(url, data=None, headers=None, timeout=None):
        poster.vistos.append((url, headers))

        class Respuesta:
            def raise_for_status(self):
                return None

        return Respuesta()

    poster.vistos = []
    env = {"SUPABASE_URL": "https://demo.supabase.co/", "SUPABASE_SERVICE_KEY": "sb_ejemplo"}
    url = subir_publico(
        "ejemplo/2026-12-02/a.jpg", b"x", "image/jpeg", {"bucket": "cm-media"}, env=env, poster=poster
    )
    assert url == "https://demo.supabase.co/storage/v1/object/public/cm-media/ejemplo/2026-12-02/a.jpg"
    assert "Authorization" not in poster.vistos[0][1]
    assert poster.vistos[0][1]["apikey"] == "sb_ejemplo"

    env["SUPABASE_SERVICE_KEY"] = "clave-legacy"
    subir_publico("a.jpg", b"x", "image/jpeg", {"bucket": "cm-media"}, env=env, poster=poster)
    assert poster.vistos[1][1]["Authorization"] == "Bearer clave-legacy"


def test_nombre_seguro_no_sale_de_la_carpeta():
    assert nombre_seguro("../../secreto.jpg") == "secreto.jpg"
    assert nombre_seguro("placa 1.jpg") == "placa_1.jpg"
    assert orden_placa("b_P2.jpg") < orden_placa("z_P10.jpg")
    assert orden_placa("b_P2.jpg") > orden_placa("a_P1.jpg")


def test_id_de_carpeta():
    assert id_carpeta("https://drive.google.com/drive/folders/carpetaDemo") == "carpetaDemo"
    assert id_carpeta("https://drive.google.com/open?id=abc_123") == "abc_123"
    with pytest.raises(ValueError):
        id_carpeta("https://ejemplo.test/no")


def test_sube_las_placas_en_orden_y_con_nombre_seguro():
    class Drive:
        def archivos(self, carpeta):
            assert carpeta == "carpetaDemo"
            return [
                {"id": "2", "name": "../x_P2.jpg", "mimeType": "image/jpeg"},
                {"id": "1", "name": "x_P1.jpg", "mimeType": "image/jpeg"},
                {"id": "3", "name": "video.mp4", "mimeType": "video/mp4"},
            ]

        def bajar(self, file_id):
            return file_id.encode()

    rutas = []

    def poster(url, data=None, headers=None, timeout=None):
        rutas.append(url.split("/cm-media/")[1])

        class Respuesta:
            def raise_for_status(self):
                return None

        return Respuesta()

    media = resolver_media(
        Drive(),
        fila(),
        {"bucket": "cm-media"},
        {"SUPABASE_URL": "https://demo.supabase.co", "SUPABASE_SERVICE_KEY": "sb_ejemplo"},
        poster=poster,
    )
    assert rutas == ["ejemplo/2026-12-02/x_P1.jpg", "ejemplo/2026-12-02/x_P2.jpg", "ejemplo/2026-12-02/video.mp4"]
    assert media["imagenes"][0].endswith("x_P1.jpg")
    assert media["video"].endswith("video.mp4")
