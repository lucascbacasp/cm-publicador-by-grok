from cm_publicador.hojas import celdas_a1, filas_desde_valores, letra, mapear_encabezados
from cm_publicador.modelo import cambios_de_publicacion

from ayuda import ENCABEZADO_PLAN, TZ_NOMBRE, fila, renglon
from zoneinfo import ZoneInfo


def test_lee_por_encabezado_aunque_cambie_el_orden():
    invertido = list(reversed(ENCABEZADO_PLAN))
    valores = [invertido, renglon(invertido, **{"Copy IG": "texto real", "Aprobado": "Aprobado"})]
    filas, indice = filas_desde_valores(
        valores, "ejemplo", "Programación", 2026, _columnas(), ZoneInfo(TZ_NOMBRE)
    )
    assert filas[0].get("copy_ig") == "texto real"
    assert filas[0].get("aprobacion_dueno") == "Aprobado"
    assert indice["copy_ig"] == invertido.index("Copy IG")


def test_encabezado_con_espacios_y_mayusculas():
    encabezado = [" fecha ", "HORA", "Redes", "Formato", "Pieza", "Copy IG", "Copy FB", "Estado",
                  "Drive", "aprobado", "ID Instagram", "ID Facebook", "Publicado", "Link", "Log"]
    indice = mapear_encabezados(encabezado, _columnas())
    assert indice["fecha"] == 0
    assert indice["aprobacion_dueno"] == encabezado.index("aprobado")
    assert "sugerencia_grok" not in indice


def test_falta_una_columna_obligatoria():
    encabezado = [nombre for nombre in ENCABEZADO_PLAN if nombre != "Drive"]
    try:
        filas_desde_valores([encabezado], "ejemplo", "Programación", 2026, _columnas(), ZoneInfo(TZ_NOMBRE))
    except ValueError as exc:
        assert "Drive" in str(exc)
    else:
        raise AssertionError("tenía que fallar")


def test_fila_sin_fecha_no_entra():
    valores = [ENCABEZADO_PLAN, renglon(**{"Fecha": "  "}), renglon()]
    filas, _ = filas_desde_valores(
        valores, "ejemplo", "Programación", 2026, _columnas(), ZoneInfo(TZ_NOMBRE)
    )
    assert len(filas) == 1


def test_letra_y_celda():
    assert letra(0) == "A"
    assert letra(25) == "Z"
    assert letra(26) == "AA"
    indice = {"log": 3, "id_ig": 26}
    assert celdas_a1(indice, 2, {"log": "OK", "id_ig": "1", "pilar": "no está"}) == {"D2": "OK", "AA2": "1"}


def test_un_fallo_de_red_no_borra_el_id_de_la_otra():
    pieza = fila(link="https://instagram.com/p/viejo")
    cambios, fallas = cambios_de_publicacion(
        pieza,
        {"ig": ("ig-1", "https://instagram.com/p/nuevo"), "fb": RuntimeError("red caída")},
        TZ_AHORA(),
        1,
    )
    assert cambios["id_ig"] == "ig-1"
    assert "id_fb" not in cambios
    assert "Publicado" not in cambios.values()
    assert "estado" not in cambios
    assert "Error (intento 1)" in cambios["log"]
    assert "viejo" in cambios["link"] and "nuevo" in cambios["link"]
    assert len(fallas) == 1


def test_si_salen_las_dos_marca_publicado():
    cambios, fallas = cambios_de_publicacion(
        fila(),
        {"ig": ("ig-1", "https://instagram.com/p/1"), "fb": ("fb-1", "https://facebook.com/1")},
        TZ_AHORA(),
        1,
    )
    assert fallas == []
    assert cambios["estado"] == "Publicado"
    assert cambios["log"].startswith("OK ")


def test_sin_resultado_no_se_marca_publicado():
    cambios, fallas = cambios_de_publicacion(fila(), {}, TZ_AHORA(), 1)
    assert cambios == {}
    assert fallas == ["sin resultado"]


def _columnas():
    from cm_publicador.config import RAIZ, cargar_config

    return cargar_config(RAIZ / "config.example.json")["columnas"]


def TZ_AHORA():
    from datetime import datetime

    return datetime(2026, 12, 2, 12, 35, tzinfo=ZoneInfo(TZ_NOMBRE))
