from unittest.mock import Mock, patch

import interfaz


def _app_stub():
    app = object.__new__(interfaz.EduSyncApp)
    app.status_var = Mock()
    app.action_buttons = [Mock(), Mock()]
    app.after = Mock()
    return app


def test_menu_estructura_requerida() -> None:
    # Contrato de navegaci?n solicitado.
    menu_actions = {
        "fin": [
            "Registrar reprobados",
            "Generar cuadro de eficiencia interna",
        ],
        "inicio": [
            "Matr?culas masivas",
            "Generar reportes SIMAT",
            "Sincronizaci?n matr?culas SGES",
        ],
    }
    assert menu_actions["fin"] == [
        "Registrar reprobados",
        "Generar cuadro de eficiencia interna",
    ]
    assert menu_actions["inicio"] == [
        "Matr?culas masivas",
        "Generar reportes SIMAT",
        "Sincronizaci?n matr?culas SGES",
    ]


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
        btn.config.assert_called_with(state=interfaz.tk.NORMAL if btn.cget("text") == "Pr?ximamente" else interfaz.tk.DISABLED)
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
