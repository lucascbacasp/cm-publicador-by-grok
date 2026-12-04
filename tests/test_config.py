import json

import pytest

from cm_publicador.config import RAIZ, cargar_config, resolver_marcas


def test_el_ejemplo_carga_y_no_trae_ids_reales():
    cfg = cargar_config(RAIZ / "config.example.json")
    assert cfg["ventana_horas"] == 3
    assert cfg["max_intentos"] == 3
    assert cfg["columnas"]["aprobacion_dueno"] == "Aprobado"
    marcas = resolver_marcas(cfg, env={})
    assert marcas[0]["id"] == "ejemplo"
    assert marcas[0]["page_token"] == ""
    assert marcas[0]["sheet_id"] == ""


def test_interpola_variables_y_no_usa_el_nombre_como_token():
    cfg = {
        "marcas": [
            {
                "id": "ejemplo",
                "sheet_id": "${SHEET}",
                "page_token": "${TOKEN}",
                "env": {"page_id": "PAGINA_QUE_NO_ESTA"},
            }
        ]
    }
    marcas = resolver_marcas(cfg, env={"SHEET": "sheet-1", "TOKEN": "token-1"})
    assert marcas[0]["sheet_id"] == "sheet-1"
    assert marcas[0]["page_token"] == "token-1"
    assert marcas[0]["page_id"] == ""


def test_un_literal_no_se_busca_como_variable():
    cfg = {"marcas": [{"id": "x", "page_token": "EAAEJEMPLO123"}]}
    assert resolver_marcas(cfg, env={})[0]["page_token"] == "EAAEJEMPLO123"


def test_cm_marcas_reemplaza_la_lista_del_archivo():
    cfg = cargar_config(RAIZ / "config.example.json")
    secreto = [
        {
            "id": "una",
            "sheet_id": "s1",
            "page_token": "t1",
            "page_id": "p1",
            "ig_user_id": "i1",
            "timezone": "UTC",
            "pestanas": [{"nombre": "Programación", "anio": 2026}],
        },
        {"id": "dos", "page_token": "t2", "pestanas": [{"nombre": "Programación", "anio": 2026}]},
    ]
    marcas = resolver_marcas(cfg, env={"CM_MARCAS": json.dumps(secreto)})
    assert [m["id"] for m in marcas] == ["una", "dos"]
    assert marcas[0]["timezone"] == "UTC"
    assert marcas[1]["page_token"] == "t2"


def test_cm_marcas_invalido_no_copia_el_secreto_al_error():
    with pytest.raises(SystemExit) as exc:
        resolver_marcas({}, env={"CM_MARCAS": '{"page_token": "TOKENSECRETO"'})
    assert "TOKENSECRETO" not in str(exc.value)


def test_config_rota(tmp_path):
    ruta = tmp_path / "mala.json"
    ruta.write_text("{", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        cargar_config(ruta)
    assert "JSON" in str(exc.value)
