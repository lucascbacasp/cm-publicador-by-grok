"""La corrida publica solo lo aprobado, avisa vencidos y no manda el copy de Grok."""

from datetime import datetime
from zoneinfo import ZoneInfo

from cm_publicador.publicar_run import correr, main

from ayuda import (
    ENCABEZADO_PLAN,
    TZ_NOMBRE,
    Memoria,
    MetaOk,
    cfg_base,
    media_fija,
    renglon,
    tabla_plan,
    valor_en,
)

TZ = ZoneInfo(TZ_NOMBRE)
AHORA = datetime(2026, 12, 2, 12, 35, tzinfo=TZ)


def _hojas(filas, encabezado=None):
    encabezado = encabezado or ENCABEZADO_PLAN
    return Memoria({("sheet-demo", "Programación"): tabla_plan(*filas, encabezado=encabezado)})


def test_nunca_publica_sin_aprobacion_aunque_todo_lo_demas_este_listo():
    filas = [
        renglon(**{"Aprobado": "", "Copy IG": "no aprobado", "Pieza": "Sin dueno"}),
        renglon(**{"Aprobado": "aprobado", "Copy IG": "minuscula", "Pieza": "Minuscula"}),
        renglon(**{"Estado": "Borrador", "Copy IG": "borrador", "Pieza": "Borrador"}),
        renglon(**{"Copy IG": "si aprobado", "Pieza": "Lista"}),
    ]
    llamadas = []
    memoria = _hojas(filas)
    codigo = correr(
        cfg_base(),
        AHORA,
        env={},
        hojas=memoria,
        meta_factory=lambda marca, cfg: MetaOk(llamadas),
        resolver=media_fija,
    )
    assert codigo == 0
    assert ("ig", "si aprobado") in llamadas
    assert ("fb", "hola fb") in llamadas
    assert len(llamadas) == 2
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 5, "ID Instagram") == "ig-ok"
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "ID Instagram") == ""
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 3, "ID Instagram") == ""


def test_dry_run_no_escribe_ni_llama_a_meta():
    memoria = _hojas([renglon()])

    def fabrica(marca, cfg):
        raise AssertionError("dry-run no arma el cliente de Meta")

    codigo = correr(
        cfg_base(),
        AHORA,
        dry_run=True,
        env={},
        hojas=memoria,
        meta_factory=fabrica,
        resolver=media_fija,
    )
    assert codigo == 0
    assert memoria.escrituras == []


def test_vencido_avisa_una_sola_vez():
    cfg = cfg_base()
    cfg["alertas"]["habilitadas"] = True
    memoria = _hojas([renglon(**{"Hora": "08:00", "Pieza": "Tarde"})])
    enviados = []

    def poster(url, json=None, timeout=None):
        enviados.append((url, json))

        class Respuesta:
            def raise_for_status(self):
                return None

        return Respuesta()

    env = {"ALERTAS_WEBHOOK_URL": "https://hooks.ejemplo/alerta"}
    correr(cfg, AHORA, env=env, hojas=memoria, meta_factory=lambda *a: MetaOk(), poster_alerta=poster)
    correr(cfg, AHORA, env=env, hojas=memoria, meta_factory=lambda *a: MetaOk(), poster_alerta=poster)
    assert len(enviados) == 1
    assert enviados[0][0] == "https://hooks.ejemplo/alerta"
    assert enviados[0][1]["evento"] == "vencido"
    assert "token-demo" not in str(enviados[0][1])
    assert "vencido" in valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Log").lower()


def test_un_error_de_red_avisa_y_no_marca_publicado():
    cfg = cfg_base()
    cfg["alertas"]["habilitadas"] = True
    memoria = _hojas([renglon()])
    enviados = []

    class Meta:
        def ig_imagen(self, url, caption):
            raise RuntimeError("red caida")

        def fb_imagen(self, url, mensaje):
            raise RuntimeError("red caida")

    def poster(url, json=None, timeout=None):
        enviados.append(json)

        class Respuesta:
            def raise_for_status(self):
                return None

        return Respuesta()

    codigo = correr(
        cfg,
        AHORA,
        env={"ALERTAS_WEBHOOK_URL": "https://hooks.ejemplo/alerta"},
        hojas=memoria,
        meta_factory=lambda *a: Meta(),
        resolver=media_fija,
        poster_alerta=poster,
    )
    assert codigo == 1
    assert enviados[0]["evento"] == "error"
    log = valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Log")
    assert "intento 1" in log
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Estado") == "Aprobado"


def test_faltan_credenciales_no_quema_el_intento_ni_llama_a_meta():
    cfg = cfg_base()
    cfg["marcas"][0]["page_token"] = ""
    memoria = _hojas([renglon()])

    def fabrica(marca, config):
        raise AssertionError("sin token no se llama a Meta")

    assert correr(cfg, AHORA, env={}, hojas=memoria, meta_factory=fabrica, resolver=media_fija) == 1
    log = valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Log")
    assert "configuración" in log
    assert "intento" not in log


def test_dos_marcas_salen_sin_tocar_codigo():
    cfg = cfg_base()
    cfg["marcas"].append(
        {
            "id": "otra",
            "nombre": "Otra marca",
            "sheet_id": "sheet-otra",
            "pestanas": [{"nombre": "Programación", "anio": 2026}],
            "page_token": "token-otra",
            "page_id": "page-otra",
            "ig_user_id": "ig-otra",
        }
    )
    tablas = {
        ("sheet-demo", "Programación"): tabla_plan(renglon(**{"Pieza": "Primera"})),
        ("sheet-otra", "Programación"): tabla_plan(renglon(**{"Pieza": "Segunda", "Redes": "IG"})),
    }
    vistas = []
    correr(
        cfg,
        AHORA,
        env={},
        hojas=Memoria(tablas),
        meta_factory=lambda marca, config: vistas.append(marca["id"]) or MetaOk(),
        resolver=media_fija,
    )
    assert vistas == ["ejemplo", "otra"]


def test_el_orden_de_las_columnas_no_cambia_el_copy_que_se_publica():
    invertido = list(reversed(ENCABEZADO_PLAN))
    memoria = _hojas([renglon(invertido, **{"Copy IG": "texto real"})], invertido)
    llamadas = []
    correr(
        cfg_base(),
        AHORA,
        env={},
        hojas=memoria,
        meta_factory=lambda *a: MetaOk(llamadas),
        resolver=media_fija,
    )
    assert ("ig", "texto real") in llamadas
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "ID Instagram", invertido) == "ig-ok"


def test_grok_sugiere_lo_no_aprobado_y_no_toca_la_publicacion():
    cfg = cfg_base()
    cfg["grok"]["habilitado"] = True
    filas = [
        renglon(**{"Aprobado": "", "Copy IG": "texto borrador", "Pieza": "Borrador", "Estado": "Borrador"}),
        renglon(**{"Copy IG": "texto aprobado", "Pieza": "Lista"}),
    ]
    memoria = _hojas(filas)
    llamadas_meta = []
    grok_users = []

    class GrokFalso:
        def completar(self, instructions, user, max_output_tokens=700):
            grok_users.append(user)
            return "Observación: más corto."

    correr(
        cfg,
        AHORA,
        env={},
        hojas=memoria,
        meta_factory=lambda *a: MetaOk(llamadas_meta),
        resolver=media_fija,
        grok=GrokFalso(),
    )
    assert grok_users and "texto borrador" in grok_users[0]
    assert all("texto aprobado" not in texto for texto in grok_users)
    assert ("ig", "texto aprobado") in llamadas_meta
    tabla = memoria.tablas[("sheet-demo", "Programación")]
    assert valor_en(tabla, 2, "Sugerencia Grok") == "Observación: más corto."
    assert valor_en(tabla, 2, "Aprobado") == ""
    assert valor_en(tabla, 2, "Estado") == "Borrador"
    assert valor_en(tabla, 2, "ID Instagram") == ""
    assert valor_en(tabla, 3, "Estado") == "Publicado"


def test_revisar_no_publica():
    cfg = cfg_base()
    cfg["grok"]["habilitado"] = True
    memoria = _hojas([renglon(**{"Aprobado": "", "Estado": "Borrador", "Copy IG": "hola"})])

    class GrokFalso:
        def completar(self, instructions, user, max_output_tokens=700):
            return "sugerencia"

    def fabrica(marca, config):
        raise AssertionError("revisar no publica")

    assert correr(cfg, AHORA, revisar=True, env={}, hojas=memoria, meta_factory=fabrica, grok=GrokFalso()) == 0
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Sugerencia Grok") == "sugerencia"
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Aprobado") == ""
    assert valor_en(memoria.tablas[("sheet-demo", "Programación")], 2, "Estado") == "Borrador"


def test_con_el_flag_apagado_grok_no_se_llama():
    memoria = _hojas([renglon(**{"Aprobado": "", "Estado": "Borrador"})])

    class GrokFalso:
        def completar(self, *args, **kwargs):
            raise AssertionError("el flag está apagado")

    correr(cfg_base(), AHORA, env={}, hojas=memoria, grok=GrokFalso(), resolver=media_fija, meta_factory=lambda *a: MetaOk())


def test_csv_de_ejemplo_decide_sin_red(capsys):
    from cm_publicador.config import RAIZ

    codigo = main(
        ["--csv", str(RAIZ / "ejemplos"), "--ahora", "2026-12-02 12:35", "--marca", "ejemplo"]
    )
    assert codigo == 0
    salida = capsys.readouterr().out
    assert "publicar en fb, ig (imagen)" in salida
    assert "dueño: sin respuesta" in salida
    assert "fuera de ventana" in salida
    assert "programado 03/12 10:00" in salida
    assert "contiene 'colab'" in salida
    assert "publicar en fb (imagen)" in salida
    assert "estado interno: Borrador" in salida
    assert "publicar en fb, ig (historia)" in salida


def test_ahora_sin_dry_run_no_corre():
    assert main(["--ahora", "2026-12-02 12:35"]) == 2
