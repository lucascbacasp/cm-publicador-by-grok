import pytest
import requests

from cm_publicador.meta_api import Meta, MetaError, pedir_graph


def test_el_error_no_repite_el_token(monkeypatch):
    token = "TOKEN-DE-PRUEBA"

    def fake_post(url, data=None, timeout=None, headers=None):
        class Respuesta:
            status_code = 400
            text = f"falló {token}"

            def json(self):
                return {"error": {"message": f"falló {token}"}}

        return Respuesta()

    monkeypatch.setattr("cm_publicador.meta_api.requests.post", fake_post)
    meta = Meta(token, "page", "ig", "v26.0")
    with pytest.raises(MetaError) as exc:
        meta.ig_imagen("https://cdn.ejemplo/a.jpg", "hola")
    assert token not in str(exc.value)


def test_un_corte_de_red_no_incluye_el_token(monkeypatch):
    def fake_get(*args, **kwargs):
        raise requests.ConnectionError("access_token=TOKEN-DE-PRUEBA")

    monkeypatch.setattr("cm_publicador.meta_api.requests.get", fake_get)
    with pytest.raises(RuntimeError) as exc:
        pedir_graph("https://graph.facebook.com/v26.0", "me/media", "TOKEN-DE-PRUEBA")
    assert "TOKEN-DE-PRUEBA" not in str(exc.value)
    assert "ConnectionError" in str(exc.value)


def test_ig_imagen_arma_el_post_cuando_el_contenedor_termina(monkeypatch):
    posts = []

    def fake_post(url, data=None, timeout=None, headers=None):
        posts.append((url, dict(data)))

        class Respuesta:
            status_code = 200
            text = ""

            def json(self):
                if url.endswith("/media_publish"):
                    return {"id": "mid"}
                return {"id": "cid"}

        return Respuesta()

    def fake_get(url, params=None, timeout=None):
        class Respuesta:
            status_code = 200
            text = ""

            def json(self):
                campos = (params or {}).get("fields", "")
                if "status_code" in campos:
                    return {"status_code": "FINISHED"}
                return {"permalink": "https://instagram.com/p/demo"}

        return Respuesta()

    monkeypatch.setattr("cm_publicador.meta_api.requests.post", fake_post)
    monkeypatch.setattr("cm_publicador.meta_api.requests.get", fake_get)
    meta = Meta("TOKEN-DE-PRUEBA", "PAGE", "IGUSER", "v26.0", espera=0, max_espera=5)
    media_id, link = meta.ig_imagen("https://cdn.ejemplo/a.jpg", "hola")
    assert (media_id, link) == ("mid", "https://instagram.com/p/demo")
    assert posts[0][0] == "https://graph.facebook.com/v26.0/IGUSER/media"
    assert posts[0][1]["caption"] == "hola"
    assert posts[0][1]["image_url"] == "https://cdn.ejemplo/a.jpg"


def test_carrusel_corto_no_llama_a_la_red():
    meta = Meta("t", "p", "ig", "v26.0")
    with pytest.raises(MetaError, match="2 a 10"):
        meta.ig_carrusel(["https://cdn.ejemplo/a.jpg"], "hola")


def test_contenedor_en_error_no_espera(monkeypatch):
    meta = Meta("t", "p", "ig", "v26.0", espera=0, max_espera=0)
    monkeypatch.setattr(meta, "_get", lambda *a, **k: {"status_code": "ERROR"})
    with pytest.raises(MetaError, match="ERROR"):
        meta._esperar_contenedor("c1")
