from unittest.mock import Mock, patch

import interfaz


def test_boton_generar_reportes_simat_inicia_el_proceso() -> None:
    interfaz_real = interfaz.InterfazReporte
    with patch.object(interfaz, "InterfazReporte", Mock()):
        app = interfaz_real()
    app.boton_reportar = Mock()
    app.boton_matriculas = Mock()
    app.boton_reportes_simat = Mock()
    app.boton_sincronizar_sges = Mock()

    with patch.object(interfaz.threading, "Thread") as hilo:
        interfaz.InterfazReporte._generar_reportes_simat(app)

    hilo.assert_called_once()
    args = hilo.call_args.kwargs["args"]
    assert isinstance(args[0], interfaz.GeneradorReportesSimat)
    botones = [
        app.boton_reportar,
        app.boton_matriculas,
        app.boton_reportes_simat,
    ]
    for boton in botones:
        boton.config.assert_called_with(state=interfaz.tk.DISABLED)


def test_ejecutar_proceso_muestra_error_generico() -> None:
    app = Mock()
    proceso = Mock()
    proceso.ejecutar.side_effect = RuntimeError("fallo")

    interfaz.InterfazReporte._ejecutar_proceso(app, proceso, "")

    assert app.after.call_args_list[0].args == (0, app._mostrar_error)
    assert app.after.call_args_list[1].args == (0, app._reactivar_botones)


def test_ejecutar_proceso_muestra_exito() -> None:
    app = Mock()
    proceso = Mock()

    interfaz.InterfazReporte._ejecutar_proceso(app, proceso, "")

    assert app.after.call_args_list[0].args == (
        0,
        interfaz.messagebox.showinfo,
        "Proceso finalizado",
        "El procedimiento se realiz? correctamente",
    )
    assert app.after.call_args_list[1].args == (0, app._reactivar_botones)


def test_boton_sincronizar_sges_inicia_el_proceso() -> None:
    interfaz_real = interfaz.InterfazReporte
    with patch.object(interfaz, "InterfazReporte", Mock()):
        app = interfaz_real()
    app.boton_reportar = Mock()
    app.boton_matriculas = Mock()
    app.boton_reportes_simat = Mock()
    app.boton_sincronizar_sges = Mock()

    with patch.object(interfaz.threading, "Thread") as hilo:
        interfaz.InterfazReporte._sincronizar_matriculas_sges(app)

    hilo.assert_called_once()
    args = hilo.call_args.kwargs["args"]
    assert isinstance(args[0], interfaz.SincronizadorMatriculasSGES)
