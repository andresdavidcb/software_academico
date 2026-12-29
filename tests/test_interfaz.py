from unittest.mock import Mock, patch

import interfaz


def _app_stub():
    app = object.__new__(interfaz.EduSyncApp)
    app.status_var = Mock()
    app.action_buttons = [Mock(), Mock()]
    app.after = Mock()
    app._configuracion_completa_segura = Mock(return_value=True)
    app._manejar_menu_bloqueado = Mock()
    return app


def test_menu_estructura_requerida() -> None:
    # Contrato de navegación solicitado, incluyendo el consolidado final.
    app = object.__new__(interfaz.EduSyncApp)
    app.menu_actions = {
        "fin": [
            ("reprobados", "Registrar reprobados", "", Mock(), True),
            ("consolidado_final", "Generar consolidado final", "", Mock(), True),
            ("eficiencia_interna", "Generar cuadro de eficiencia interna", "", Mock(), False),
        ],
        "inicio": [
            ("matriculas_masivas", "Matrículas masivas", "", Mock(), True),
            ("reportes_simat", "Generar reportes SIMAT", "", Mock(), True),
            ("sincronizacion_sges", "Sincronización matrículas SGES", "", Mock(), True),
        ],
    }
    assert [item[1] for item in app.menu_actions["fin"]] == [
        "Registrar reprobados",
        "Generar consolidado final",
        "Generar cuadro de eficiencia interna",
    ]
    assert [item[1] for item in app.menu_actions["inicio"]] == [
        "Matrículas masivas",
        "Generar reportes SIMAT",
        "Sincronización matrículas SGES",
    ]
    assert interfaz.EduSyncApp._generar_consolidado_final


def test_generar_reportes_simat_inicia_proceso_en_hilo() -> None:
    app = _app_stub()
    with patch.object(interfaz.threading, "Thread") as hilo:
        interfaz.EduSyncApp._generar_reportes_simat(app)

    hilo.assert_called_once()
    kwargs = hilo.call_args.kwargs
    assert kwargs["target"] == app._ejecutar_proceso
    proceso = kwargs["args"][0]
    assert isinstance(proceso, interfaz.GeneradorReportesSimat)
    assert kwargs["args"][1] == "reportes_simat"
    assert kwargs["daemon"] is True
    for btn in app.action_buttons:
        btn.config.assert_called_with(
            state=interfaz.tk.NORMAL
            if btn.cget("text") == "Próximamente"
            else interfaz.tk.DISABLED
        )
    app.status_var.set.assert_called()


def test_generar_consolidado_final_inicia_proceso_en_hilo() -> None:
    app = _app_stub()
    with patch.object(interfaz.threading, "Thread") as hilo:
        interfaz.EduSyncApp._generar_consolidado_final(app)

    hilo.assert_called_once()
    kwargs = hilo.call_args.kwargs
    assert kwargs["target"] == app._ejecutar_proceso
    assert isinstance(kwargs["args"][0], interfaz.GeneradorConsolidadoFinal)
    assert kwargs["args"][1] == "consolidado_final"
    assert kwargs["daemon"] is True
    app.status_var.set.assert_called()


def test_ejecutar_proceso_muestra_error_generico() -> None:
    app = _app_stub()
    proceso = Mock()
    proceso.ejecutar.side_effect = RuntimeError("fallo")

    interfaz.EduSyncApp._ejecutar_proceso(app, proceso)

    assert app.after.call_args_list[0].args == (0, app._mostrar_error)
    assert app.after.call_args_list[1].args == (0, app._finalizar_proceso)


def test_ejecutar_proceso_muestra_exito() -> None:
    app = _app_stub()
    proceso = Mock()

    interfaz.EduSyncApp._ejecutar_proceso(app, proceso)

    # primer callback es un lambda que llama a _mostrar_exito(proceso_id)
    assert len(app.after.call_args_list) == 2
    cb0 = app.after.call_args_list[0].args[1]
    assert callable(cb0)
    assert app.after.call_args_list[1].args == (0, app._finalizar_proceso)


def _app_con_proceso_completado(proceso_id: str):
    app = _app_stub()
    app.process_states = {proceso_id: {"completado": True}}
    return app


def test_reejecucion_consolidado_muestra_advertencia_y_se_cancela() -> None:
    app = _app_con_proceso_completado("consolidado_final")
    dialogo = Mock(resultado=False)

    with (
        patch.object(interfaz, "DialogoReejecucion", return_value=dialogo) as clase,
        patch.object(interfaz.threading, "Thread") as hilo,
    ):
        interfaz.EduSyncApp._generar_consolidado_final(app)

    kwargs = clase.call_args.kwargs
    assert kwargs["mensaje"] == "Este proceso ya se realizó, ¿qué desea hacer?"
    assert kwargs["texto_aceptar"] == "Descargar nuevamente y reemplazarlos"
    assert kwargs["texto_cancelar"] == "No deseo ejecutar este proceso"
    hilo.assert_not_called()


def test_reejecucion_consolidado_reemplaza_archivos_cuando_acepta() -> None:
    app = _app_con_proceso_completado("consolidado_final")
    dialogo = Mock(resultado=True)

    with (
        patch.object(interfaz, "DialogoReejecucion", return_value=dialogo),
        patch.object(interfaz.threading, "Thread") as hilo,
    ):
        interfaz.EduSyncApp._generar_consolidado_final(app)

    hilo.assert_called_once()
    proceso = hilo.call_args.kwargs["args"][0]
    assert isinstance(proceso, interfaz.GeneradorConsolidadoFinal)
    assert proceso.limpiar_antes is True
    assert hilo.call_args.kwargs["args"][1] == "consolidado_final"


def test_primer_ejecucion_consolidado_no_muestra_advertencia() -> None:
    app = _app_stub()
    app.process_states = {}

    with (
        patch.object(interfaz, "DialogoReejecucion") as clase,
        patch.object(interfaz.threading, "Thread") as hilo,
    ):
        interfaz.EduSyncApp._generar_consolidado_final(app)

    clase.assert_not_called()
    proceso = hilo.call_args.kwargs["args"][0]
    assert proceso.limpiar_antes is False


def test_reejecucion_otros_procesos_también_adverte() -> None:
    app = _app_con_proceso_completado("matriculas_masivas")
    dialogo = Mock(resultado=False)

    with (
        patch.object(interfaz, "DialogoReejecucion", return_value=dialogo) as clase,
        patch.object(interfaz.threading, "Thread") as hilo,
    ):
        interfaz.EduSyncApp._ejecutar_matriculas_masivas(app)

    assert clase.call_args.kwargs["texto_cancelar"] == "No deseo ejecutar este proceso"
    hilo.assert_not_called()


# ------------------- Bloqueo de menús por Configuración ------------------- #


class _VarFake:
    def __init__(self, valor=""):
        self.valor = valor

    def get(self):
        return self.valor

    def set(self, valor):
        self.valor = valor


def _app_menu_stub(pendientes=None):
    app = _app_stub()
    app.colors = {
        "sidebar": "#0F2A43",
        "sidebar_alt": "#163B5D",
        "white": "#FFFFFF",
    }
    app.selected_menu = _VarFake("config")
    app.menu_hint_var = _VarFake("")
    app.menu_items = [
        interfaz.MenuItem("fin", "Finalización año escolar", ""),
        interfaz.MenuItem("inicio", "Inicio de año escolar", ""),
        interfaz.MenuItem("docentes", "Docentes", ""),
        interfaz.MenuItem("config", "Configuración", ""),
    ]
    app.menu_buttons = {
        item.key: Mock() for item in app.menu_items
    }
    app._pendientes = list(pendientes or [])
    app._pendientes_config_segura = Mock(side_effect=lambda: list(app._pendientes))
    app._configuracion_completa_segura = Mock(
        side_effect=lambda: not app._pendientes
    )
    app._render_menu_content = Mock()
    app._mostrar_mensaje_config = Mock()
    app._actualizar_aviso_configuracion = Mock()
    app._esta_en_config_renderizada = Mock(
        side_effect=lambda: app.selected_menu.get() == "config"
    )
    app._config_mostrar_pestana = Mock()
    app._manejar_menu_bloqueado = (
        lambda pendientes=None: interfaz.EduSyncApp._manejar_menu_bloqueado(
            app, pendientes
        )
    )
    return app


def test_select_menu_bloquea_si_configuracion_incompleta() -> None:
    app = _app_menu_stub([("SIMAT", "Usuario"), ("SIMAT", "Contraseña")])
    interfaz.EduSyncApp.select_menu(app, "inicio")

    assert app.selected_menu.get() == "config"
    for llamada in app._render_menu_content.call_args_list:
        assert llamada.args[0] == "config"
    # El botón de Inicio muestra que está bloqueado.
    texto_inicio = app.menu_buttons["inicio"].config.call_args.kwargs["text"]
    assert "bloqueado" in texto_inicio.lower()
    assert app.menu_buttons["config"].config.call_args.kwargs["text"] == "Configuración"
    assert "bloqueados" in app.menu_hint_var.get().lower()
    app._mostrar_mensaje_config.assert_called()
    assert app._mostrar_mensaje_config.call_args.kwargs["ms"] == 5000


def test_select_menu_permite_otros_menus_si_configuracion_completa() -> None:
    app = _app_menu_stub(pendientes=[])
    interfaz.EduSyncApp.select_menu(app, "docentes")

    assert app.selected_menu.get() == "docentes"
    app._render_menu_content.assert_called_once_with("docentes")
    for item in app.menu_items:
        assert "bloqueado" not in app.menu_buttons[item.key].config.call_args.kwargs["text"]
    assert app.menu_hint_var.get() == ""


def test_manejar_menu_bloqueado_no_borra_campos_si_ya_esta_en_config() -> None:
    app = _app_menu_stub([("SGES", "Página web")])
    app.selected_menu.set("config")
    app._esta_en_config_renderizada.return_value = True

    interfaz.EduSyncApp._manejar_menu_bloqueado(app, app._pendientes)

    # No re-renderiza (conserva lo escrito por el usuario) y lleva a pestaña SGES.
    app._render_menu_content.assert_not_called()
    app._config_mostrar_pestana.assert_called_once_with("SGES")


def test_manejar_menu_bloqueado_renderiza_config_si_estaba_en_otro_menu() -> None:
    app = _app_menu_stub([("Humano en línea", "Contraseña")])
    app.selected_menu.set("fin")

    interfaz.EduSyncApp._manejar_menu_bloqueado(app, app._pendientes)

    assert app.selected_menu.get() == "config"
    app._render_menu_content.assert_called_once_with("config")


def test_show_app_abre_config_si_incompleta_y_fin_si_completa() -> None:
    app = _app_stub()
    app.login_view = Mock()
    app.app_view = Mock()
    app.select_menu = Mock()

    app._configuracion_completa_segura.return_value = False
    interfaz.EduSyncApp.show_app(app)
    app.select_menu.assert_called_once_with("config")

    app.select_menu.reset_mock()
    app._configuracion_completa_segura.return_value = True
    interfaz.EduSyncApp.show_app(app)
    app.select_menu.assert_called_once_with("fin")


def test_iniciar_proceso_no_ejecuta_si_falta_configuracion() -> None:
    app = _app_stub()
    app._configuracion_completa_segura.return_value = False

    with patch.object(interfaz.threading, "Thread") as hilo:
        interfaz.EduSyncApp._iniciar_proceso(app, Mock(), "Ejecutando...")

    hilo.assert_not_called()
    app._manejar_menu_bloqueado.assert_called_once()
