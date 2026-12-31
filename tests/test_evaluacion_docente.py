"""Pruebas del acceso a Humano en línea (sin red ni navegador)."""

from __future__ import annotations

from unittest.mock import Mock

import pytest

import evaluacion_docente as ev
from simat import configuracion
from simat.configuracion import CredencialesPortal
from simat.evaluaciones import DocenteEvaluado
from simat.proceso import ProcesoError
from simat.sesion import Credenciales

DOCENTES = [DocenteEvaluado(d, n) for d, n in (("111", "UNO"), ("222", "DOS"), ("333", "TRES"))]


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
def test_procesa_los_docentes_y_siempre_cierra_el_navegador(monkeypatch, falla) -> None:
    driver = Mock()
    monkeypatch.setattr(ev, "abrir_navegador", lambda: driver)
    procesar = Mock()
    monkeypatch.setattr(ev, "leer_docentes", lambda: DOCENTES)
    monkeypatch.setattr(ev.EvaluadorDocente, "procesar", procesar)
    monkeypatch.setattr(
        ev, "iniciar_sesion_humano", Mock(side_effect=RuntimeError("x") if falla else None)
    )
    evaluador = ev.EvaluadorDocente(Credenciales("u", "a", "b"))
    if falla:
        with pytest.raises(RuntimeError):
            evaluador.ejecutar()
        procesar.assert_not_called()
    else:
        evaluador.ejecutar()
        procesar.assert_called_once_with(driver, DOCENTES)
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


@pytest.mark.parametrize("desplegado,clics", [(False, ["menu", "enlace"]), (True, ["enlace"])])
def test_menu_se_despliega_solo_si_esta_cerrado(monkeypatch, desplegado, clics) -> None:
    hechos = []
    monkeypatch.setattr(
        ev, "_esperar_opcion", lambda _d, s, _n: "menu" if s == ev.MENU_EVALUACION else "enlace"
    )
    monkeypatch.setattr(ev, "hacer_clic", lambda _d, e: hechos.append(e))
    monkeypatch.setattr(ev, "esperar_carga_completa", lambda _d: None)
    driver = Mock(window_handles=["a"])
    driver.find_elements.return_value = [Mock(is_displayed=lambda: desplegado)]
    ev.abrir_evaluacion_docentes(driver)
    assert hechos == clics


def test_opcion_ausente_se_explica(monkeypatch) -> None:
    monkeypatch.setattr(ev, "TIMEOUT", 0)
    monkeypatch.setattr(
        ev.EC, "element_to_be_clickable", lambda _s: lambda _d: False
    )
    with pytest.raises(ProcesoError, match="Evaluación de desempeño"):
        ev.abrir_evaluacion_docentes(Mock())


@pytest.mark.parametrize(
    "opciones,esperado",
    [
        ([("", "Seleccione"), ("1", "Evaluación 2025"), ("2", "Evaluación 2026")], 2),
        ([("2", "Evaluación 2026"), ("1", "Evaluación 2025"), ("", "Seleccione")], 0),
        ([("1", "2024-2025"), ("2", "2025-2026")], 1),
        ([("7", "Primera"), ("8", "Segunda")], 1),
        ([("1", "Código 1202699"), ("2", "Año 2025")], 1),
        ([("", "Seleccione")], None),
        ([], None),
    ],
)
def test_elige_el_ultimo_anio(opciones, esperado) -> None:
    assert ev._indice_ultimo_anio(opciones) == esperado


def test_un_docente_con_fallo_no_detiene_a_los_demas(monkeypatch) -> None:
    for nombre in ("abrir_evaluacion_docentes", "seleccionar_ultima_evaluacion"):
        monkeypatch.setattr(ev, nombre, Mock())
    vistos = []

    def registrar(_driver, docente) -> None:
        vistos.append(docente.documento)
        if docente.documento == "222":
            raise ProcesoError("No aparece")

    evaluacion = Mock()
    monkeypatch.setattr(ev, "registrar_evidencias", registrar)
    monkeypatch.setattr(ev, "registrar_evaluacion", evaluacion)
    driver = Mock(current_window_handle="a", window_handles=["a"])
    with pytest.raises(ProcesoError, match=r"1 de 3 docentes:\n\n222 DOS: No aparece"):
        ev.EvaluadorDocente().procesar(driver, DOCENTES)
    assert vistos == ["111", "222", "333"]
    assert [c.args[1].documento for c in evaluacion.call_args_list] == ["111", "333"]


@pytest.mark.parametrize(
    "fila,coincide",
    [("111 ANA", True), ("CC 1.111 ANA", False), ("1111 ANA", False), ("00111 ANA", True)],
)
def test_solo_abre_la_fila_del_documento_exacto(fila, coincide) -> None:
    boton = Mock()
    boton.find_element.return_value.get_attribute.return_value = fila
    driver = Mock(find_elements=lambda *_a: [boton])
    assert (ev._boton_evidencia(driver, "111") is boton) is coincide


@pytest.mark.parametrize(
    "atributos,espera",
    [
        ({"onchange": "setTimeout('__doPostBack()', 0)"}, True),
        ({"onclick": "WebForm_DoPostBackWithOptions()"}, True),
        ({"href": "javascript:__doPostBack('x','')"}, True),
        ({"type": "submit"}, True),
        ({"type": "button", "onclick": "abrir()"}, False),
    ],
)
def test_espera_la_recarga_segun_el_elemento(monkeypatch, atributos, espera) -> None:
    cargada = Mock()
    monkeypatch.setattr(ev, "esperar_carga_completa", cargada)
    driver = Mock(window_handles=["a"])
    ev._actuar_y_esperar(driver, Mock(get_attribute=atributos.get), Mock())
    assert cargada.called is espera
