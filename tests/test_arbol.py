"""El árbol que se puede mostrar no tiene datos de los clientes de origen."""

import os
from pathlib import Path

import pytest

from cm_publicador.config import RAIZ


def _terminos() -> list[str]:
    """Nombres, IDs y secrets que nunca tienen que aparecer en el árbol.

    Se pasan por la variable CM_TERMINOS_PROHIBIDOS, separados por coma,
    para que la lista no quede escrita en el repositorio.
    """
    crudo = os.environ.get("CM_TERMINOS_PROHIBIDOS", "")
    return [t.strip() for t in crudo.split(",") if t.strip()]


def test_el_arbol_no_tiene_datos_de_clientes():
    prohibidos = [t.casefold() for t in _terminos()]
    if not prohibidos:
        pytest.skip("definí CM_TERMINOS_PROHIBIDOS para revisar el árbol")
    saltar = {".git", "__pycache__", ".pytest_cache", ".venv", "venv"}
    for path in RAIZ.rglob("*"):
        if not path.is_file() or any(parte in saltar for parte in path.parts):
            continue
        if path.suffix in {".pyc", ".png", ".jpg", ".webp"}:
            continue
        texto = path.read_text(encoding="utf-8", errors="ignore").casefold()
        for termino in prohibidos:
            assert termino not in texto, f"{path.relative_to(RAIZ)} contiene un dato de cliente"


def test_los_workflows_coinciden_con_el_cron_real():
    publicar = Path(RAIZ / ".github/workflows/publicar.yml").read_text(encoding="utf-8")
    metricas = Path(RAIZ / ".github/workflows/metricas.yml").read_text(encoding="utf-8")
    tests = Path(RAIZ / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    assert 'cron: "7,37 * * * *"' in publicar
    assert "*/10" not in publicar
    assert "CM_MARCAS" in publicar
    assert "META_PAGE_TOKEN_" not in publicar
    assert 'cron: "17 2 * * *"' in metricas
    assert "CM_MARCAS" in metricas
    assert "pytest" in tests
