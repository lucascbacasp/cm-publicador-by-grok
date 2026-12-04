"""Selección de filas: aprobación, ventana, vencidos y reintentos."""

from datetime import datetime
from zoneinfo import ZoneInfo

from cm_publicador.modelo import decidir, intentos, lock_vencido, texto_publicando

from ayuda import TZ_NOMBRE, fila, reglas

TZ = ZoneInfo(TZ_NOMBRE)
AHORA = datetime(2026, 12, 2, 12, 35, tzinfo=TZ)


def test_publica_dentro_de_la_ventana_solo_las_redes_sin_id():
    decision = decidir(fila(hora="12:00"), AHORA, reglas())
    assert decision.publicar
    assert decision.redes == {"ig", "fb"}
    assert not decision.vencida


def test_si_instagram_ya_salio_reintenta_solo_facebook():
    decision = decidir(fila(hora="12:00", id_ig="111"), AHORA, reglas())
    assert decision.publicar
    assert decision.redes == {"fb"}


def test_no_publica_sin_la_aprobacion_exacta_del_dueno():
    vacia = decidir(fila(aprobacion_dueno=""), AHORA, reglas())
    assert not vacia.publicar
    assert vacia.motivo == "dueño: sin respuesta"
    parecida = decidir(fila(aprobacion_dueno="Aprobado con cambios"), AHORA, reglas())
    assert not parecida.publicar
    minuscula = decidir(fila(aprobacion_dueno="aprobado"), AHORA, reglas())
    assert not minuscula.publicar
    assert not minuscula.vencida


def test_un_espacio_alrededor_de_aprobado_no_frena():
    decision = decidir(fila(aprobacion_dueno="  Aprobado  "), AHORA, reglas())
    assert decision.publicar


def test_el_valor_aprobado_es_configurable():
    assert decidir(fila(aprobacion_dueno="OK"), AHORA, reglas(valor_aprobado="OK")).publicar
    assert not decidir(fila(aprobacion_dueno="Aprobado"), AHORA, reglas(valor_aprobado="OK")).publicar


def test_borrador_no_sale_aunque_el_dueno_haya_aprobado():
    decision = decidir(fila(estado="Borrador"), AHORA, reglas())
    assert not decision.publicar
    assert "Borrador" in decision.motivo


def test_generado_a_revisar_sale_si_el_dueno_aprobo():
    assert decidir(fila(estado="Generado (a revisar)"), AHORA, reglas()).publicar


def test_sin_drive_no_sale():
    decision = decidir(fila(drive=""), AHORA, reglas())
    assert decision.motivo == "sin pieza en Drive"


def test_fecha_futura_e_ilegible():
    futura = decidir(fila(fecha="03/12", hora="10:00"), AHORA, reglas())
    assert not futura.publicar
    assert futura.motivo == "programado 03/12 10:00"
    assert decidir(fila(fecha="mañana"), AHORA, reglas()).motivo == "fecha u hora ilegible"
    assert decidir(fila(fecha="32/12"), AHORA, reglas()).motivo == "fecha u hora ilegible"


def test_el_borde_de_la_ventana_todavia_publica_y_un_minuto_mas_vencio():
    assert decidir(fila(hora="09:35"), AHORA, reglas()).publicar
    vencida = decidir(fila(hora="09:34"), AHORA, reglas())
    assert not vencida.publicar
    assert vencida.vencida
    assert vencida.motivo == "fuera de ventana"


def test_fuera_de_ventana_sin_haber_intentado_marca_vencida():
    decision = decidir(fila(hora="08:00"), AHORA, reglas())
    assert decision.vencida
    assert not decision.publicar


def test_agotados_los_intentos_queda_en_error_y_no_pasa_a_vencido():
    decision = decidir(
        fila(hora="08:00", log="Error (intento 3) 2026-12-02 08:10: red"),
        AHORA,
        reglas(),
    )
    assert not decision.publicar
    assert not decision.vencida
    assert "reintentos" in decision.motivo


def test_lock_fresco_no_republica_ni_marca_vencido():
    decision = decidir(
        fila(hora="08:00", log="Publicando 2026-12-02 12:20 (intento 1)"),
        AHORA,
        reglas(),
    )
    assert decision.motivo == "otra corrida está publicando"
    assert not decision.vencida


def test_lock_vencido_deja_reintentar():
    decision = decidir(
        fila(hora="12:00", log="Publicando 2026-12-02 11:00 (intento 1)"),
        AHORA,
        reglas(),
    )
    assert decision.publicar


def test_una_lista_vacia_en_la_config_apaga_el_filtro():
    from cm_publicador.modelo import reglas_desde

    cfg = {
        "ventana_horas": 3,
        "max_intentos": 3,
        "estados_publicables": ["Aprobado"],
        "timezone": TZ_NOMBRE,
        "omitir_si_contiene": [],
    }
    assert reglas_desde(cfg).omitir_si_contiene == ()
    assert decidir(fila(redes="IG (colab)"), AHORA, reglas_desde(cfg)).publicar


def test_colab_se_omite_y_se_puede_apagar():
    omitida = decidir(fila(redes="IG (colab)"), AHORA, reglas())
    assert "colab" in omitida.motivo
    assert not omitida.publicar
    assert decidir(fila(redes="IG (colab)"), AHORA, reglas(omitir_si_contiene=())).publicar


def test_sin_ig_ni_fb_no_dice_que_ya_esta_publicado():
    assert decidir(fila(redes="newsletter"), AHORA, reglas()).motivo == "sin red IG o FB"


def test_ya_publicado_no_se_toca():
    decision = decidir(fila(id_ig="1", id_fb="2"), AHORA, reglas())
    assert decision.motivo == "ya publicado"


def test_intentos_y_lock_leen_el_mismo_texto_que_escriben():
    assert intentos("") == 0
    assert intentos("Error (intento 2) 2026-12-02 12:00: red") == 2
    texto = texto_publicando(AHORA, 2)
    assert intentos(texto) == 2
    assert not lock_vencido(texto, AHORA, TZ, 30)
    assert lock_vencido("sin marca de tiempo", AHORA, TZ, 30)


def test_otra_zona_horaria_se_compara_en_absoluto():
    utc = ZoneInfo("UTC")
    pieza = fila(tz=utc, hora="15:00", redes="IG")
    adentro = datetime(2026, 12, 2, 12, 30, tzinfo=TZ)  # 15:30 UTC
    assert decidir(pieza, adentro, reglas()).publicar
    antes = datetime(2026, 12, 2, 10, 0, tzinfo=TZ)  # 13:00 UTC
    assert "programado" in decidir(pieza, antes, reglas()).motivo
