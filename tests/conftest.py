import pytest


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    """Ningún test pega a Meta, Google, Supabase ni xAI salvo que lo reemplace."""
    import requests

    def boom(*args, **kwargs):
        raise AssertionError("un test intentó usar la red")

    monkeypatch.setattr(requests, "post", boom)
    monkeypatch.setattr(requests, "get", boom)
