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
    for nombre in ("abrir_evaluacion_docentes", "seleccionar_ultima_evaluacion", "abrir_evidencias"):
        monkeypatch.setattr(ev, nombre, Mock())
    vistos = []

    def registrar(_driver, docente) -> None:
        vistos.append(docente.documento)
        if docente.documento == "222":
            raise ProcesoError("No aparece")

    monkeypatch.setattr(ev, "registrar_error", Mock())
    evaluacion = Mock()
    monkeypatch.setattr(ev, "registrar_evidencias", registrar)
    monkeypatch.setattr(ev, "registrar_evaluacion", evaluacion)
    driver = Mock(current_window_handle="a", window_handles=["a"])
    with pytest.raises(ProcesoError, match=r"1 de 3 docentes:\n\n222 DOS: No aparece"):
        ev.EvaluadorDocente().procesar(driver, DOCENTES)
    assert vistos == ["111", "222", "333"]
    assert ev.abrir_evidencias.call_count == 3  # una sola entrada por docente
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


def test_reposo_exige_dos_lecturas_seguidas(monkeypatch) -> None:
    monkeypatch.setattr(ev.time, "sleep", lambda _s: None)
    driver = Mock()
    driver.execute_script.side_effect = [True, False, True, True]
    ev._esperar_reposo(driver)
    assert driver.execute_script.call_count == 4


def _boton(**atributos):
    return Mock(text="", get_attribute=atributos.get, is_displayed=lambda: True)


def test_boton_buscar_alternativo_nunca_es_otro_envio() -> None:
    por_id, eliminar = _boton(id="ctl12_btnBuscar"), _boton(value="Eliminar")
    buscar, guardar = _boton(value="Buscar"), _boton(value="Guardar")

    def elegir(ids, envios, alternativo):
        driver = Mock(find_elements=lambda *s: ids if s == ev.BOTON_BUSCAR else envios)
        return ev._boton_buscar(driver, alternativo)

    assert elegir([por_id], [eliminar, buscar], False) is por_id
    assert elegir([por_id], [eliminar, buscar], True) is buscar
    assert elegir([], [eliminar, buscar], False) is buscar
    assert elegir([], [eliminar, guardar], True) is None
    assert elegir([], [eliminar], False) is None  # ni siquiera si es el único visible


def test_si_la_busqueda_no_responde_usa_la_alternativa(monkeypatch) -> None:
    intentos = []
    monkeypatch.setattr(ev, "TIMEOUT_RESULTADO", 0)
    monkeypatch.setattr(ev, "_buscar_docente", lambda _d, _doc, alt: intentos.append(alt))
    monkeypatch.setattr(ev, "_boton_evidencia", lambda *_a: Mock() if intentos[-1] else None)
    monkeypatch.setattr(ev, "_actuar_y_esperar", Mock())
    ev.abrir_evidencias(Mock(), DOCENTES[0])
    assert intentos == [False, True]


class _PortalEvidencias:
    """Portal simulado; ``guarda`` indica cuántas evidencias conserva de verdad."""

    def __init__(self, monkeypatch, lista=(), guarda=99, cierra=True) -> None:
        self.lista, self.enviadas, self.abierto = list(lista), [], False
        self.driver = Mock()

        def guardar(_driver, texto, fecha, *, continuar) -> None:
            assert fecha.strftime(ev.FORMATO_FECHA) == "30/11/2026"
            self.enviadas.append((texto, continuar))
            self.abierto = continuar or not cierra
            if len(self.enviadas) <= guarda:
                self.lista.append(texto.upper())

        monkeypatch.setattr(ev, "TIMEOUT_FORMULARIO", 0)
        monkeypatch.setattr(ev, "_guardar_evidencia", guardar)
        monkeypatch.setattr(ev, "_formulario_abierto", lambda _d: self.abierto)
        monkeypatch.setattr(
            ev, "leer_evidencias_registradas", lambda _d: {ev.normalizar(t) for t in self.lista}
        )

    def registrar(self) -> None:
        ev.registrar_evidencias(self.driver, ANA)


ANA = DocenteEvaluado("111", "ANA", ("Plan de área", "Acta", "Fotos"))


def test_solo_la_ultima_deja_de_continuar_insertando(monkeypatch) -> None:
    portal = _PortalEvidencias(monkeypatch)
    portal.registrar()
    assert portal.enviadas == [("Plan de área", True), ("Acta", True), ("Fotos", False)]
    portal.registrar()  # repetir el proceso no duplica
    assert len(portal.enviadas) == 3


def test_la_ultima_pendiente_puede_no_ser_la_ultima_del_excel(monkeypatch) -> None:
    portal = _PortalEvidencias(monkeypatch, ["FOTOS"])
    portal.registrar()
    assert portal.enviadas == [("Plan de área", True), ("Acta", False)]


def test_evidencias_que_no_quedan_guardadas(monkeypatch) -> None:
    with pytest.raises(ev.RegistroNoConfirmado, match="no aparecen"):
        _PortalEvidencias(monkeypatch, guarda=0).registrar()
    with pytest.raises(ev.RegistroNoConfirmado, match="siguió abierto"):
        _PortalEvidencias(monkeypatch, cierra=False).registrar()
    with pytest.raises(ProcesoError, match="1 de 3") as fallo:
        _PortalEvidencias(monkeypatch, guarda=2).registrar()
    assert not isinstance(fallo.value, ev.RegistroNoConfirmado)


def test_registro_sin_confirmar_detiene_a_los_demas_docentes(monkeypatch) -> None:
    monkeypatch.setattr(ev, "registrar_error", Mock())
    procesar = Mock(side_effect=ev.RegistroNoConfirmado("revisa"))
    evaluador = ev.EvaluadorDocente()
    monkeypatch.setattr(evaluador, "_procesar_docente", procesar)
    with pytest.raises(ProcesoError, match="revisa"):
        evaluador.procesar(Mock(), DOCENTES)
    assert procesar.call_count == 1


def test_docente_sin_evidencias_en_el_excel() -> None:
    with pytest.raises(ProcesoError, match="Excel"):
        ev.registrar_evidencias(None, DOCENTES[0])


@pytest.mark.parametrize(
    "visibles,abierto",
    [
        ({ev.CAMPO_EVIDENCIA}, False),  # la lista también tiene un campo Evidencia
        ({ev.CASILLA_CONTINUAR, ev.BOTON_ACEPTAR}, True),
        ({ev.BOTON_ACEPTAR}, False),
    ],
)
def test_reconoce_el_formulario_de_evidencia(visibles, abierto) -> None:
    driver = Mock(find_elements=lambda *s: [_boton()] if s in visibles else [])
    assert ev._formulario_abierto(driver) is abierto


@pytest.mark.parametrize("clics_necesarios,abre", [(1, True), (2, True), (9, False)])
def test_nuevo_se_reintenta_hasta_abrir_el_formulario(monkeypatch, clics_necesarios, abre) -> None:
    clics = []
    monkeypatch.setattr(ev, "TIMEOUT_FORMULARIO", 0)
    monkeypatch.setattr(ev, "_esperar_elemento", Mock())
    monkeypatch.setattr(ev, "_actuar_y_esperar", lambda *_a: clics.append(1))
    monkeypatch.setattr(ev, "_formulario_abierto", lambda _d: len(clics) >= clics_necesarios)
    if abre:
        ev.abrir_nueva_evidencia(Mock())
        assert len(clics) == clics_necesarios
    else:
        with pytest.raises(ProcesoError, match="no abrió el formulario"):
            ev.abrir_nueva_evidencia(Mock())
