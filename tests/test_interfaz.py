from unittest.mock import Mock, patch

import interfaz


def _app_stub():
    app = object.__new__(interfaz.EduSyncApp)
    app.status_var = Mock()
    app.action_buttons = [Mock(), Mock()]
    app.after = Mock()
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
