from cm_publicador.alertas import enviar_alerta


def _cfg(habilitadas=True):
    return {"alertas": {"habilitadas": habilitadas, "webhook_env": "ALERTAS_WEBHOOK_URL"}}


def test_apagada_no_posta():
    def poster(*args, **kwargs):
        raise AssertionError("no debía postear")

    assert enviar_alerta(_cfg(False), "error", "ejemplo", 2, "pieza", "detalle", env={}, poster=poster) is False


def test_posta_json_util_para_slack_o_discord():
    vistos = {}

    def poster(url, json=None, timeout=None):
        vistos["url"] = url
        vistos["json"] = json

        class Respuesta:
            def raise_for_status(self):
                return None

        return Respuesta()

    ok = enviar_alerta(
        _cfg(),
        "error",
        "ejemplo",
        4,
        "Pieza demo",
        "IG: red caida",
        env={"ALERTAS_WEBHOOK_URL": "https://hooks.ejemplo/abc", "TOKEN": "token-demo"},
        poster=poster,
    )
    assert ok
    assert vistos["url"] == "https://hooks.ejemplo/abc"
    assert vistos["json"]["evento"] == "error"
    assert vistos["json"]["text"] == vistos["json"]["content"]
    assert "token-demo" not in str(vistos["json"])


def test_esquema_raro_y_webhook_caido_no_rompen_la_corrida():
    assert (
        enviar_alerta(
            _cfg(),
            "vencido",
            "ejemplo",
            2,
            "pieza",
            "tarde",
            env={"ALERTAS_WEBHOOK_URL": "ftp://ejemplo/no"},
            poster=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no")),
        )
        is False
    )

    def poster(*args, **kwargs):
        raise RuntimeError("caido")

    assert (
        enviar_alerta(
            _cfg(),
            "error",
            "ejemplo",
            2,
            "pieza",
            "x",
            env={"ALERTAS_WEBHOOK_URL": "https://hooks.ejemplo/abc"},
            poster=poster,
        )
        is False
    )
