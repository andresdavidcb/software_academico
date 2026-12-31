"""Pruebas del acceso a Humano en línea (sin red ni navegador)."""

from __future__ import annotations

from unittest.mock import Mock

import pytest

import evaluacion_docente as ev
from simat import configuracion
from simat.configuracion import CredencialesPortal
from simat.proceso import ProcesoError
from simat.sesion import Credenciales


@pytest.fixture
def guardadas(monkeypatch):
    datos = CredencialesPortal("HUMANO", "", " 123 ", "clave")
    monkeypatch.setattr(ev, "cargar_env", lambda: None)
    monkeypatch.setattr(configuracion, "obtener_credenciales_portal", lambda _p: datos)
    monkeypatch.delenv("HUMANO_EN_LINEA_URL", raising=False)
    return datos


def test_credenciales_de_configuracion(guardadas, monkeypatch) -> None:
    assert ev.obtener_credenciales_humano() == Credenciales(ev.URL_HUMANO, "123", "clave")
    monkeypatch.setenv("HUMANO_EN_LINEA_URL", "https://otra.test")
    assert ev.obtener_credenciales_humano().url == "https://otra.test"


def test_sin_credenciales_no_abre_el_navegador(guardadas, monkeypatch) -> None:
    guardadas.contrasena = ""
    abrir = Mock()
    monkeypatch.setattr(ev, "abrir_navegador", abrir)
    with pytest.raises(ProcesoError, match="Configuración"):
        ev.EvaluadorDocente().ejecutar()
    abrir.assert_not_called()


@pytest.mark.parametrize("falla", [False, True])
def test_muestra_el_portal_y_siempre_cierra_el_navegador(monkeypatch, falla) -> None:
    driver, dormir = Mock(), Mock()
    monkeypatch.setattr(ev, "abrir_navegador", lambda: driver)
    monkeypatch.setattr(ev.time, "sleep", dormir)
    monkeypatch.setattr(
        ev, "iniciar_sesion_humano", Mock(side_effect=RuntimeError("x") if falla else None)
    )
    evaluador = ev.EvaluadorDocente(Credenciales("u", "a", "b"))
    if falla:
        with pytest.raises(RuntimeError):
            evaluador.ejecutar()
        dormir.assert_not_called()
    else:
        evaluador.ejecutar()
        dormir.assert_called_once_with(10)
    driver.quit.assert_called_once_with()


class _Portal:
    """Portal simulado: cada vuelta de espera consume un estado de la lista."""

    def __init__(self, monkeypatch, estados) -> None:
        self.estados, self.reloj, self.avisos = list(estados), 0.0, []
        monkeypatch.setattr(ev, "_captcha_visible", lambda _d: self.estado == "captcha")
        monkeypatch.setattr(
            ev, "_mensaje_rechazo", lambda *_a: "Clave errada" if self.estado == "rechazo" else ""
        )
        monkeypatch.setattr(ev.time, "monotonic", lambda: self.reloj)
        monkeypatch.setattr(ev.time, "sleep", self._pasar)

    @property
    def estado(self) -> str:
        return self.estados[0]

    def _pasar(self, _segundos) -> None:
        self.reloj += 20
        if len(self.estados) > 1:
            self.estados.pop(0)

    def esperar(self) -> None:
        ev._esperar_paso(self, "campo", lambda _d: self.estado == "listo", self.avisos.append)


def test_espera_a_que_la_persona_resuelva_el_captcha(monkeypatch) -> None:
    # 200 s de captcha: supera el plazo normal de 30 s, pero no el de verificación.
    portal = _Portal(monkeypatch, ["captcha"] * 10 + ["cargando", "listo"])
    portal.esperar()
    assert portal.avisos == [True, False]


def test_captcha_sin_resolver_termina_con_aviso(monkeypatch) -> None:
    portal = _Portal(monkeypatch, ["captcha"])
    with pytest.raises(ProcesoError, match="verificación"):
        portal.esperar()
    assert portal.reloj >= ev.TIMEOUT_VERIFICACION


def test_rechazo_y_falta_de_respuesta(monkeypatch) -> None:
    with pytest.raises(ProcesoError, match="Clave errada"):
        _Portal(monkeypatch, ["cargando", "rechazo"]).esperar()
    with pytest.raises(ProcesoError, match="no respondió"):
        _Portal(monkeypatch, ["cargando"]).esperar()


@pytest.mark.parametrize("a_la_vista,insignia,esperado", [(True, [], True), (True, [1], False), (False, [], False)])
def test_la_insignia_de_recaptcha_no_es_un_captcha(a_la_vista, insignia, esperado) -> None:
    marco = Mock()
    marco.is_displayed.return_value = a_la_vista
    marco.find_elements.return_value = insignia
    assert ev._captcha_visible(Mock(find_elements=lambda *_a: [marco])) is esperado
