from unittest.mock import Mock, patch

import interfaz


def test_boton_generar_reportes_simat_inicia_el_proceso() -> None:
    interfaz_real = interfaz.InterfazReporte
    with patch.object(interfaz, "InterfazReporte", Mock()):
        app = interfaz_real()
    app.boton_reportar = Mock()
    app.boton_matriculas = Mock()
    app.boton_reportes_simat = Mock()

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
