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
            ("Registrar reprobados", "", Mock(), True),
            ("Generar consolidado final", "", Mock(), True),
            ("Generar cuadro de eficiencia interna", "", Mock(), False),
        ],
        "inicio": [
            ("Matrículas masivas", "", Mock(), True),
            ("Generar reportes SIMAT", "", Mock(), True),
            ("Sincronización matrículas SGES", "", Mock(), True),
        ],
    }
    assert [item[0] for item in app.menu_actions["fin"]] == [
        "Registrar reprobados",
        "Generar consolidado final",
        "Generar cuadro de eficiencia interna",
    ]
    assert [item[0] for item in app.menu_actions["inicio"]] == [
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

    assert app.after.call_args_list[0].args == (0, app._mostrar_exito)
    assert app.after.call_args_list[1].args == (0, app._finalizar_proceso)
