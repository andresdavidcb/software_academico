"""Pruebas de la sesión recordada por 24 horas (sin red, base temporal)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

import modelo_procesos
from modelo_procesos import AccesoDenegadoError, AuthError, ModeloAutenticacion
from simat import auth, sesion_guardada
from vista_login import ControladorLogin

INICIO = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)


@pytest.fixture
def reloj(monkeypatch, tmp_path):
    monkeypatch.setenv("EDUSYNC_MODELO_DIR", str(tmp_path))
    actual = {"hora": INICIO}
    monkeypatch.setattr(sesion_guardada, "_ahora", lambda: actual["hora"])
    return actual


@pytest.fixture
def servidor(monkeypatch):
    respuestas = {
        "password": (200, {"access_token": "t1", "refresh_token": "r1"}),
        "refresh_token": (200, {"access_token": "t2", "refresh_token": "r2"}),
        "mi_contexto": (200, {"username": "ana", "rol": "usuario", "user_state": "active"}),
    }
    monkeypatch.setattr(
        auth, "_http_json", lambda _m, ruta, *_a: respuestas[ruta.replace("=", "/").split("/")[-1]]
    )
    return respuestas


def test_se_recuerda_24_horas_y_no_mas(reloj, servidor) -> None:
    modelo = ModeloAutenticacion()
    assert not modelo.hay_sesion_guardada()
    modelo.autenticar("ana", "secreta")
    reloj["hora"] = INICIO + timedelta(hours=23, minutes=59)
    assert modelo.restaurar().nombre == "ana"
    # Haberla usado no extiende el plazo.
    reloj["hora"] = INICIO + timedelta(hours=24)
    assert not modelo.hay_sesion_guardada()
    assert modelo.restaurar() is None


def test_atrasar_el_reloj_no_alarga_la_sesion(reloj) -> None:
    sesion_guardada.guardar("t", "r")
    reloj["hora"] = INICIO - timedelta(hours=1)
    assert sesion_guardada.obtener() is None


def test_ni_la_contrasena_ni_los_tokens_quedan_legibles(reloj, servidor, tmp_path) -> None:
    servidor["password"] = (200, {"access_token": "TOKEN-X", "refresh_token": "RENOVAR-X"})
    ModeloAutenticacion().autenticar("ana", "CLAVE-X")
    contenido = b"".join(a.read_bytes() for a in tmp_path.iterdir() if a.is_file())
    assert not any(t in contenido for t in (b"TOKEN-X", b"RENOVAR-X", b"CLAVE-X"))
    assert sesion_guardada.obtener() == ("TOKEN-X", "RENOVAR-X")


def test_token_renovado_se_guarda_sin_extender_el_plazo(reloj, servidor, monkeypatch) -> None:
    modelo = ModeloAutenticacion()
    sesion = modelo.autenticar("ana", "x").servidor
    reloj["hora"] = INICIO + timedelta(hours=2)
    sesion._renovar("t1")
    assert sesion_guardada.obtener() == ("t2", "r2")
    reloj["hora"] = INICIO + timedelta(hours=24)
    assert sesion_guardada.obtener() is None


def test_renovar_despues_de_cerrar_no_la_vuelve_a_guardar(reloj, servidor) -> None:
    modelo = ModeloAutenticacion()
    sesion = modelo.autenticar("ana", "x").servidor
    modelo.olvidar()
    sesion._renovar("t1")
    assert sesion_guardada.obtener() is None


def test_cuenta_suspendida_no_entra_y_se_olvida(reloj, servidor) -> None:
    modelo = ModeloAutenticacion()
    modelo.autenticar("ana", "x")
    servidor["mi_contexto"] = (200, {"username": "ana", "user_state": "suspended"})
    with pytest.raises(AccesoDenegadoError):
        modelo.restaurar()
    assert not modelo.hay_sesion_guardada()


def test_sin_conexion_no_entra_pero_se_conserva(reloj, servidor) -> None:
    modelo = ModeloAutenticacion()
    modelo.autenticar("ana", "x")
    servidor["mi_contexto"] = (503, None)
    with pytest.raises(AuthError):
        modelo.restaurar()
    assert modelo.hay_sesion_guardada()


def test_sesion_danada_se_descarta(reloj) -> None:
    sesion_guardada.guardar("t", "r")
    with sesion_guardada.conectar() as conexion:
        conexion.execute("UPDATE sesion_guardada SET datos_protegidos = 'AAAA'")
    assert sesion_guardada.obtener() is None


def test_fallo_al_guardar_no_impide_entrar(reloj, servidor, monkeypatch) -> None:
    monkeypatch.setattr(sesion_guardada, "guardar", Mock(side_effect=OSError("disco")))
    registrar = Mock()
    monkeypatch.setattr(modelo_procesos, "registrar_error", registrar)
    assert ModeloAutenticacion().autenticar("ana", "x").nombre == "ana"
    registrar.assert_called_once()


@pytest.mark.parametrize("fallo", [None, AuthError("Sin conexión")])
def test_restaurar_avisa_siempre_al_terminar(fallo) -> None:
    """Sin ese aviso la ventana quedaría oculta."""
    modelo, vista, entrar, terminar = Mock(), Mock(), Mock(), Mock()
    modelo.restaurar.side_effect = fallo
    ControladorLogin(
        modelo_auth=modelo,
        modelo_procesos=Mock(),
        obtener_vista=lambda: vista,
        establecer_estado=Mock(),
        al_autenticar=entrar,
        programar_ui=lambda cb: cb(),
        fabrica_hilo=lambda target, daemon: Mock(start=target),
    ).restaurar_sesion(terminar)
    terminar.assert_called_once_with()
    if fallo is None:
        entrar.assert_called_once_with(modelo.restaurar.return_value)
    else:
        entrar.assert_not_called()
        vista.establecer_error.assert_called_with("Sin conexión")
