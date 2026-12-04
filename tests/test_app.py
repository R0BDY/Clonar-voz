# -*- coding: utf-8 -*-
"""Pruebas básicas que no necesitan llama.cpp ni el modelo."""
from __future__ import annotations

import io
import json
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as servidor  # noqa: E402


@pytest.fixture()
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(servidor, "ARCHIVO_CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(servidor, "DIR_VOCES", tmp_path / "voces")
    (tmp_path / "voces").mkdir()
    return TestClient(servidor.app, base_url="http://127.0.0.1:8080")


def wav_silencio(segundos: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * segundos))
    return buf.getvalue()


# ---------- Troceado ----------
def test_trocear_texto_corto():
    assert servidor.trocear_texto("Hola mundo.", 280) == ["Hola mundo."]


def test_trocear_texto_respeta_maximo():
    texto = "Esta es una frase. " * 50
    bloques = servidor.trocear_texto(texto, 100)
    assert len(bloques) > 1
    assert all(len(b) <= 100 for b in bloques)
    assert " ".join(bloques).replace("  ", " ") == texto.strip()


# ---------- Host / Origin ----------
def test_host_local_permitido(cliente):
    assert cliente.get("/api/config").status_code == 200


def test_host_externo_rechazado(cliente):
    r = cliente.get("/api/config", headers={"host": "atacante.example:8080"})
    assert r.status_code == 403


def test_origen_externo_rechazado(cliente):
    r = cliente.post("/api/config", json={"temp": 0.7},
                     headers={"origin": "https://atacante.example"})
    assert r.status_code == 403


def test_origen_local_permitido(cliente):
    r = cliente.post("/api/config", json={"temp": 0.7},
                     headers={"origin": "http://localhost:8080"})
    assert r.status_code == 200


# ---------- Config ----------
def test_config_no_acepta_rutas_de_ejecutables(cliente):
    r = cliente.post("/api/config", json={"binario": "C:/Windows/System32/calc.exe",
                                          "modelo": "/otro.gguf", "temp": 0.6})
    assert r.status_code == 200
    guardada = json.loads(servidor.ARCHIVO_CONFIG.read_text("utf-8"))
    assert guardada["binario"] == ""
    assert guardada["modelo"] == ""
    assert guardada["temp"] == 0.6


# ---------- Consentimiento ----------
def test_voz_sin_consentimiento_rechazada(cliente):
    r = cliente.post("/api/voces", data={"nombre": "Prueba"},
                     files={"audio": ("ref.wav", wav_silencio(), "audio/wav")})
    assert r.status_code == 400
    assert not any(servidor.DIR_VOCES.iterdir())


def test_voz_con_consentimiento_guardada(cliente, monkeypatch):
    monkeypatch.setattr(servidor, "hay_ffmpeg", lambda: False)
    r = cliente.post("/api/voces", data={"nombre": "Prueba", "consentimiento": "true"},
                     files={"audio": ("ref.wav", wav_silencio(), "audio/wav")})
    assert r.status_code == 200, r.text
    voz = r.json()
    assert voz["consentimiento_confirmado"] is True
    assert voz["duracion"] == pytest.approx(1.0, abs=0.01)
