import pytest

from cm_publicador.grok_api import Grok, cliente_grok, extraer_texto, fila_para_revisar, grok_activo

from ayuda import fila, reglas


def test_extrae_el_texto_y_se_salta_el_razonamiento():
    data = {
        "output": [
            {"type": "reasoning", "content": [{"type": "text", "text": "pensando"}]},
            {"type": "message", "content": [{"type": "output_text", "text": "listo"}]},
        ]
    }
    assert extraer_texto(data) == "listo"
    assert extraer_texto({"output_text": " directo "}) == "directo"
    with pytest.raises(RuntimeError):
        extraer_texto({"output": []})


def test_el_pedido_no_guarda_el_copy_y_usa_el_modelo():
    vistos = {}

    def poster(url, headers=None, json=None, timeout=None):
        vistos["url"] = url
        vistos["headers"] = headers
        vistos["json"] = json

        class Respuesta:
            status_code = 200

            def raise_for_status(self):
                return None

            def json(self):
                return {"output_text": "ok"}

        return Respuesta()

    cliente = Grok("test-key", "grok-4.7", "https://api.x.ai/v1/", poster=poster)
    assert cliente.completar("sos editor", "copy") == "ok"
    assert vistos["url"] == "https://api.x.ai/v1/responses"
    assert vistos["headers"]["Authorization"] == "Bearer test-key"
    assert vistos["json"]["store"] is False
    assert vistos["json"]["model"] == "grok-4.7"
    assert vistos["json"]["input"][0]["content"] == "sos editor"
    assert vistos["json"]["input"][1]["content"] == "copy"


def test_sin_flag_o_sin_clave_no_hay_cliente(capsys):
    cfg = {"grok": {"habilitado": False, "modelo": "grok-4.7"}}
    assert grok_activo(cfg, {}) is False
    assert cliente_grok(cfg, {"XAI_API_KEY": "x"}) is None
    assert grok_activo(cfg, {"GROK_HABILITADO": "si"}) is True
    assert grok_activo({"grok": {"habilitado": True}}, {"GROK_HABILITADO": "no"}) is False
    assert cliente_grok({"grok": {"habilitado": True}}, {}) is None
    assert "XAI_API_KEY" in capsys.readouterr().out


def test_no_revisa_una_fila_ya_aprobada():
    assert not fila_para_revisar(fila(), reglas(), True)
    assert fila_para_revisar(fila(aprobacion_dueno="", estado="Borrador"), reglas(), True)
    assert not fila_para_revisar(fila(aprobacion_dueno="", copy_ig="", copy_fb=""), reglas(), True)
    assert not fila_para_revisar(fila(aprobacion_dueno=""), reglas(), False)
