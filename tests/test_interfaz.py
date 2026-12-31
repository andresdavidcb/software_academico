"""Pruebas unitarias de la arquitectura MVC de la interfaz de EduSync.

Verifica la separación en módulos, los textos centralizados, los controladores de
cada menú, las reglas de bloqueo del menú principal, los modelos y los hilos.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock, patch

import pytest

import interfaz
import menu_configuracion
import modelo_procesos
from componentes import Dialogos, DialogoReejecucion
from menu_base import CallbacksProceso, MenuItem
from menu_configuracion import (
    ConfiguracionControlador,
    DatosConfiguracion,
    ModeloConfiguracion,
    ResultadoFirma,
)
from menu_docentes import DocentesControlador, DocentesModelo
from menu_finalizacion import FinalizacionControlador, FinalizacionModelo
from menu_inicio import InicioControlador, InicioModelo
from menu_principal import MenuPrincipalControlador, MenuPrincipalVista
from modelo_procesos import (
    AuthError,
    CuentaInhabilitadaError,
    ModeloAutenticacion,
    ModeloProcesos,
    UsuarioSesion,
)
from simat.proceso import ProcesoError
from textos import (
    TextosConfiguracion,
    TextosDocentes,
    TextosFinalizacion,
    TextosInicio,
    TextosLogin,
    TextosMenuPrincipal,
    TextosProcesos,
)
from vista_login import ControladorLogin, VistaLogin


class _VarFake:
    def __init__(self, valor=""):
        self.valor = valor

    def get(self):
        return self.valor

    def set(self, valor):
        self.valor = valor


class _HiloFake:
    """Simula threading.Thread guardando el target para ejecutarlo bajo demanda."""

    instancias: list["_HiloFake"] = []

    def __init__(self, target, args=(), daemon=None, **kwargs):
        self.target = target
        self.args = args
        self.daemon = daemon
        self.kwargs = kwargs
        self.iniciado = False
        _HiloFake.instancias.append(self)

    def start(self):
        self.iniciado = True


class _ModeloConfigFake:
    def __init__(self, pendientes=None):
        self.pendientes = list(pendientes or [])

    def pendientes_seguros(self):
        return list(self.pendientes)

    def esta_completa_seguro(self):
        return not self.pendientes


class _SesionFake:
    """Sesión del servidor con una cuenta vigente, salvo que se indique lo contrario."""

    def __init__(self, **cambios):
        self.contexto = {"username": "andre", "user_state": "active", **cambios}

    def llamar(self, funcion, cuerpo=None):
        assert funcion == "mi_contexto"
        return 200, self.contexto


def _callbacks_mock() -> CallbacksProceso:
    return CallbacksProceso(
        programar_ui=lambda cb: cb(),
        obtener_usuario=lambda: "andre",
        establecer_estado=Mock(),
        refrescar_actual=Mock(),
        al_menu_bloqueado=Mock(),
        set_acciones_estado=Mock(),
        al_acceso_denegado=Mock(),
    )


def _fabrica_modelos_procesos() -> ModeloProcesos:
    _HiloFake.instancias.clear()
    modelo = ModeloProcesos(fabrica_hilo=_HiloFake)
    modelo.sesion = _SesionFake()
    return modelo


# ----------------------- Estructura MVC y textos ----------------------- #


def test_interfaz_es_compositor_segmentado() -> None:
    lineas = Path(interfaz.__file__).read_text(encoding="utf-8").splitlines()
    # interfaz.py dejó de tener ~1750 líneas; ahora solo compone los módulos.
    assert len(lineas) < 450

    assert issubclass(interfaz.EduSyncApp, interfaz.tk.Tk)
    assert issubclass(interfaz.InterfazReporte, interfaz.EduSyncApp)
    assert interfaz.MenuItem is MenuItem
    assert interfaz.DialogoReejecucion is DialogoReejecucion

    raiz = Path(interfaz.__file__).parent
    for modulo in (
        "menu_principal.py",
        "menu_finalizacion.py",
        "menu_inicio.py",
        "menu_docentes.py",
        "menu_configuracion.py",
        "vista_login.py",
        "textos.py",
        "modelo_procesos.py",
        "componentes.py",
    ):
        assert (raiz / modulo).is_file(), f"Falta el archivo segmentado {modulo}"


def test_textos_de_interfaz_estan_centralizados() -> None:
    src = Path(interfaz.__file__).read_text(encoding="utf-8")
    # Textos visibles concretos ya no están escritos a mano dentro de interfaz.py.
    for texto in (
        "Registrar reprobados",
        "Matrículas masivas",
        "Obtener docentes SGES",
        "Datos institucionales",
        "El procedimiento se realizó correctamente",
        "Ops, algo salió mal",
    ):
        assert texto not in src
        assert texto in Path("textos.py").read_text(encoding="utf-8")


def test_cada_menu_tiene_su_propia_vista_modelo_y_controlador() -> None:
    import menu_docentes
    import menu_finalizacion
    import menu_inicio

    assert menu_finalizacion.FinalizacionVista is not menu_inicio.InicioVista
    assert issubclass(menu_finalizacion.FinalizacionControlador, object)
    assert issubclass(menu_inicio.InicioControlador, object)
    assert hasattr(menu_docentes, "DocentesVista")
    assert hasattr(menu_configuracion, "ConfiguracionVista")


def test_pestanas_config_coinciden_con_constantes_de_pendientes() -> None:
    from simat import configuracion as cfg

    assert TextosConfiguracion.TAB_INSTITUCION == cfg.PESTA_DATOS_INST
    assert TextosConfiguracion.TAB_SIMAT == cfg.PESTA_SIMAT
    assert TextosConfiguracion.TAB_SGES == cfg.PESTA_SGES
    assert TextosConfiguracion.TAB_HUMANO == cfg.PESTA_HUMANO


def test_menu_estructura_requerida() -> None:
    modelos_proc = _fabrica_modelos_procesos()
    callbacks = _callbacks_mock()
    cfg = _ModeloConfigFake([])
    dialogos = Mock()

    fin = FinalizacionControlador(
        modelo=FinalizacionModelo(),
        colores={},
        modelo_config=cfg,
        modelo_procesos=modelos_proc,
        dialogos=dialogos,
        callbacks=callbacks,
    )
    inicio = InicioControlador(
        modelo=InicioModelo(),
        colores={},
        modelo_config=cfg,
        modelo_procesos=modelos_proc,
        dialogos=dialogos,
        callbacks=callbacks,
    )

    assert [a.titulo for a in fin.acciones] == [
        "Generar consolidado final",
        "Registrar reprobados",
        "Generar cuadro de eficiencia interna",
        "Evaluación docente",
    ]
    assert [a.habilitado for a in fin.acciones] == [True, True, False, True]
    assert [a.titulo for a in inicio.acciones] == [
        "Generar reporte de matrículas SIMAT",
        "Matrículas masivas",
        "Sincronización matrículas SGES",
    ]
    assert all(a.habilitado for a in inicio.acciones)
    # Tuplas de compatibilidad (id, título, desc, cmd, habilitado)
    assert fin.acciones[0].como_tupla()[0] == "consolidado_final"


def test_menu_principal_sigue_el_orden_de_trabajo() -> None:
    menu = MenuPrincipalControlador(
        colores={},
        modelo_config=_ModeloConfigFake([]),
        selected_menu=Mock(),
        establecer_estado=Mock(),
    )
    assert [(m.key, m.label) for m in menu.items] == [
        ("config", "Configuración"),
        ("docentes", "Nómina docentes"),
        ("fin", "Fin año escolar"),
        ("inicio", "Inicio año escolar"),
        # Menú propio de superadmin.
        ("perfil", "Perfil de usuario"),
        ("usuarios", "Usuarios"),
    ]


# ----------------------- Hilos, éxito, error y reejecución ----------------------- #


def test_generar_reportes_simat_inicia_proceso_en_hilo_y_finaliza_bien() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    callbacks = _callbacks_mock()
    dialogos = Mock()
    ctrl = InicioControlador(
        modelo=InicioModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=callbacks,
    )
    proceso_fake = Mock()
    with patch.object(modelo_proc, "marcar_completado") as marcar, patch.object(
        ctrl.modelo, "crear_generador_reportes", return_value=proceso_fake
    ):
        ctrl.generar_reportes_simat()

        assert len(_HiloFake.instancias) == 1
        hilo = _HiloFake.instancias[0]
        assert hilo.iniciado is True and hilo.daemon is True
        # Simula la ejecución del hilo de trabajo:
        hilo.target()

    proceso_fake.ejecutar.assert_called_once_with(esperar_enter=False)
    marcar.assert_called_once_with("andre", "reportes_simat")
    callbacks.refrescar_actual.assert_called_once()
    callbacks.set_acciones_estado.assert_any_call(False)
    callbacks.set_acciones_estado.assert_any_call(True)
    callbacks.establecer_estado.assert_any_call(TextosInicio.STATUS_REPORTES)
    callbacks.establecer_estado.assert_any_call(TextosProcesos.EXITO_STATUS)
    dialogos.info.assert_called_once_with(
        "Proceso finalizado", "El procedimiento se realizó correctamente"
    )


def test_proceso_con_error_muestra_mensaje_generico() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    callbacks = _callbacks_mock()
    dialogos = Mock()
    ctrl = FinalizacionControlador(
        modelo=FinalizacionModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=callbacks,
    )
    proceso_fake = Mock()
    proceso_fake.ejecutar.side_effect = RuntimeError("caída SIMAT")
    with patch.object(ctrl.modelo, "crear_reprobador", return_value=proceso_fake), patch.object(
        modelo_procesos, "registrar_error"
    ) as log_err:
        ctrl.modelo.crear_reprobador()
        ctrl.iniciar_proceso(proceso_fake, "Ejecutando...", proceso_id="reprobados")
        _HiloFake.instancias[0].target()

    assert log_err.called
    dialogos.error.assert_called_once_with(
        "Error", "Ops, algo salió mal, intento de nuevo más tarde!"
    )
    callbacks.establecer_estado.assert_any_call("Ocurrió un error durante la ejecución.")
    callbacks.set_acciones_estado.assert_called_with(True)
    dialogos.info.assert_not_called()


def test_reejecucion_consolidado_cancelada_no_inicia_hilo() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    modelo_proc.estados["consolidado_final"] = {"completado": True}
    dialogos = Mock()
    dialogos.confirmar_reejecucion.return_value = False
    ctrl = FinalizacionControlador(
        modelo=FinalizacionModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=_callbacks_mock(),
    )
    with patch.object(ctrl.modelo, "crear_consolidado") as crear:
        ctrl.generar_consolidado_final()
    crear.assert_not_called()

    kwargs = dialogos.confirmar_reejecucion.call_args.kwargs
    assert kwargs["mensaje"] == "Este proceso ya se realizó, ¿qué desea hacer?"
    assert kwargs["texto_aceptar"] == "Descargar nuevamente y reemplazarlos"
    assert kwargs["texto_cancelar"] == "No deseo ejecutar este proceso"


@pytest.mark.parametrize("previo,esperado_limpieza", [(False, False), (True, True)])
def test_consolidado_limpia_solo_si_ya_se_realizo(previo, esperado_limpieza) -> None:
    modelo_proc = _fabrica_modelos_procesos()
    if previo:
        modelo_proc.estados["consolidado_final"] = {"completado": True}
    dialogos = Mock()
    dialogos.confirmar_reejecucion.return_value = True
    ctrl = FinalizacionControlador(
        modelo=FinalizacionModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=_callbacks_mock(),
    )
    proceso_fake = Mock()
    with patch.object(
        ctrl.modelo, "crear_consolidado", return_value=proceso_fake
    ) as crear:
        ctrl.generar_consolidado_final()

    crear.assert_called_once_with(limpiar_antes=esperado_limpieza)
    if previo:
        dialogos.confirmar_reejecucion.assert_called_once()
    else:
        dialogos.confirmar_reejecucion.assert_not_called()


def test_confirmar_reprobados_respeta_respuesta_del_usuario() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    dialogos = Mock()
    dialogos.confirmar_si_no.return_value = False
    ctrl = FinalizacionControlador(
        modelo=FinalizacionModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=_callbacks_mock(),
    )
    proceso_fake = Mock()
    with patch.object(ctrl.modelo, "crear_reprobador", return_value=proceso_fake) as crear:
        ctrl.confirmar_reprobados()
        crear.assert_not_called()
        assert not _HiloFake.instancias

        dialogos.confirmar_si_no.return_value = True
        ctrl.confirmar_reprobados()
        assert len(_HiloFake.instancias) == 1
    titulo, mensaje = dialogos.confirmar_si_no.call_args.args
    assert titulo == "Confirmar acción"
    assert mensaje == TextosFinalizacion.MENSAJE_CONFIRMACION


def test_matriculas_masivas_reejecucion_advierte() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    modelo_proc.estados["matriculas_masivas"] = {"completado": True}
    dialogos = Mock()
    dialogos.confirmar_reejecucion.return_value = False
    ctrl = InicioControlador(
        modelo=InicioModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=_callbacks_mock(),
    )
    ctrl.ejecutar_matriculas_masivas()
    assert dialogos.confirmar_reejecucion.call_args.kwargs["texto_cancelar"] == (
        "No deseo ejecutar este proceso"
    )
    assert not _HiloFake.instancias


def test_docentes_sges_usa_proceso_id_correcto() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    callbacks = _callbacks_mock()
    ctrl = DocentesControlador(
        modelo=DocentesModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=Mock(),
        callbacks=callbacks,
    )
    proceso_fake = Mock()
    with patch.object(
        ctrl.modelo, "crear_cargador", return_value=proceso_fake
    ) as crear, patch.object(modelo_proc, "marcar_completado") as marcar:
        ctrl.obtener_docentes_sges()
        crear.assert_called_once()
        _HiloFake.instancias[0].target()
    marcar.assert_called_once_with("andre", "docentes_sges")
    proceso_fake.ejecutar.assert_called_once_with(esperar_enter=False)


def test_evaluacion_docente_se_ejecuta_sin_marcarse_como_realizada() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    ctrl = FinalizacionControlador(
        modelo=FinalizacionModelo(), colores={}, modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc, dialogos=Mock(), callbacks=_callbacks_mock(),
    )
    proceso = Mock()
    with patch.object(
        ctrl.modelo, "crear_evaluador", return_value=proceso
    ) as crear, patch.object(modelo_proc, "marcar_completado") as marcar:
        ctrl.evaluar_docentes()
        avisar = crear.call_args.kwargs["al_verificar"]
        avisar(True)
        ctrl.callbacks.establecer_estado.assert_called_with(TextosFinalizacion.STATUS_VERIFICACION)
        avisar(False)
        ctrl.callbacks.establecer_estado.assert_called_with(TextosFinalizacion.STATUS_VERIFICADO)
        _HiloFake.instancias[0].target()
    proceso.ejecutar.assert_called_once_with(esperar_enter=False)
    marcar.assert_not_called()

    # Un rechazo del portal se explica con su motivo, no con el mensaje general.
    proceso.ejecutar.side_effect = ProcesoError("Contraseña incorrecta")
    with patch.object(modelo_procesos, "registrar_error"):
        _HiloFake.instancias[0].target()
    ctrl.dialogos.error.assert_called_once_with("Error", "Contraseña incorrecta")


def test_iniciar_proceso_no_ejecuta_si_falta_configuracion() -> None:
    modelo_proc = _fabrica_modelos_procesos()
    callbacks = _callbacks_mock()
    ctrl = InicioControlador(
        modelo=InicioModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([("SIMAT", "Usuario")]),
        modelo_procesos=modelo_proc,
        dialogos=Mock(),
        callbacks=callbacks,
    )
    ctrl.iniciar_proceso(Mock(), "Ejecutando...", proceso_id="reportes_simat")
    assert not _HiloFake.instancias
    callbacks.al_menu_bloqueado.assert_called_once()


@pytest.mark.parametrize(
    "respuesta,cierra_sesion",
    [("suspendida", True), ("sin_red", False), ("sin_sesion", True)],
)
def test_proceso_no_se_ejecuta_si_la_cuenta_no_esta_vigente(respuesta, cierra_sesion) -> None:
    modelo_proc = _fabrica_modelos_procesos()
    if respuesta == "suspendida":
        modelo_proc.sesion = _SesionFake(user_state="suspended")
    elif respuesta == "sin_red":
        modelo_proc.sesion = Mock()
        modelo_proc.sesion.llamar.side_effect = AuthError("sin conexión")
    else:
        modelo_proc.sesion = None
    callbacks, dialogos, proceso = _callbacks_mock(), Mock(), Mock()
    ctrl = InicioControlador(
        modelo=InicioModelo(),
        colores={},
        modelo_config=_ModeloConfigFake([]),
        modelo_procesos=modelo_proc,
        dialogos=dialogos,
        callbacks=callbacks,
    )
    ctrl.iniciar_proceso(proceso, "Ejecutando...", proceso_id="reportes_simat")
    _HiloFake.instancias[0].target()

    proceso.ejecutar.assert_not_called()
    dialogos.info.assert_not_called()
    callbacks.set_acciones_estado.assert_called_with(True)
    assert callbacks.al_acceso_denegado.called is cierra_sesion
    assert dialogos.error.called is not cierra_sesion


# ----------------------- Bloqueo del Menú Principal ----------------------- #


def _armar_menu_principal(pendientes=None):
    modelo_cfg = _ModeloConfigFake(pendientes)
    mc = MenuPrincipalControlador(
        colores=dict(interfaz.COLORES),
        modelo_config=modelo_cfg,
        selected_menu=_VarFake("config"),
        establecer_estado=Mock(),
    )
    vista = Mock()
    vista.actions_frame = Mock()
    mc.set_vista(vista)

    cfg_ctrl = ConfiguracionControlador(
        modelo=modelo_cfg,
        colores=dict(interfaz.COLORES),
        dialogos=Mock(),
        on_estado_cambiado=Mock(),
        establecer_estado=mc._establecer_estado,
        programar_ui=lambda cb: cb(),
    )
    cfg_vista = Mock()
    cfg_vista.esta_viva.return_value = True
    cfg_ctrl.vista = cfg_vista
    cfg_ctrl.renderizar = Mock()

    otros = {}
    for key in ("fin", "inicio", "docentes"):
        ctrl = Mock()
        ctrl.key = key
        ctrl.header = (key, f"sub {key}", f"tit {key}", f"desc {key}")
        ctrl.renderizar = Mock()
        mc.registrar(ctrl)
        otros[key] = ctrl

    mc.registrar(cfg_ctrl)
    return mc, modelo_cfg, vista, cfg_ctrl, cfg_vista, otros


def test_select_menu_bloquea_si_configuracion_incompleta() -> None:
    mc, _, _, cfg_ctrl, cfg_vista, otros = _armar_menu_principal(
        [("SIMAT", "Usuario"), ("SIMAT", "Contraseña")]
    )
    # El usuario pulsa "Inicio" estando fuera de Configuración (aunque select_menu
    # ya redirige directamente, lo verificamos desde otra sección y con botón).
    mc.selected_menu.set("fin")
    mc.select_menu("inicio")

    assert mc.selected_menu.get() == "config"
    assert not otros["inicio"].renderizar.called
    cfg_ctrl.renderizar.assert_called_once_with(mc.vista.actions_frame)

    # Pintado del lateral real refleja "(bloqueado)" en los botones bloqueados.
    vista_real = object.__new__(MenuPrincipalVista)
    vista_real.colores = dict(interfaz.COLORES)
    vista_real.menu_buttons = {k: Mock() for k in ("fin", "inicio", "docentes", "config")}
    etiquetas = {m.key: m.label for m in mc.items}
    vista_real.pintar_lateral(etiquetas, mc.selected_menu.get(), False)

    assert "bloqueado" in vista_real.menu_buttons["inicio"].config.call_args.kwargs["text"].lower()
    assert vista_real.menu_buttons["config"].config.call_args.kwargs["text"] == "Configuración"

    cfg_vista.mostrar_pestana.assert_called_with("SIMAT")
    cfg_vista.mostrar_mensaje.assert_called()
    assert cfg_vista.mostrar_mensaje.call_args.args[0] == TextosMenuPrincipal.AVISO_BLOQUEADO
    assert cfg_vista.mostrar_mensaje.call_args.kwargs["ms"] == 5000


def test_select_menu_permite_otros_menus_si_configuracion_completa() -> None:
    mc, _, vista, _, _, otros = _armar_menu_principal(pendientes=[])
    mc.select_menu("docentes")

    assert mc.selected_menu.get() == "docentes"
    otros["docentes"].renderizar.assert_called_once_with(vista.actions_frame)
    assert mc.vista.pintar_lateral.call_args.args[2] is True


def test_manejar_menu_bloqueado_no_borra_campos_si_ya_esta_en_config() -> None:
    mc, _, _, cfg_ctrl, cfg_vista, _ = _armar_menu_principal([("SGES", "Página web")])
    mc.selected_menu.set("config")

    mc.manejar_menu_bloqueado()

    cfg_ctrl.renderizar.assert_not_called()
    cfg_vista.mostrar_pestana.assert_called_once_with("SGES")


def test_manejar_menu_bloqueado_renderiza_config_si_estaba_en_otro_menu() -> None:
    mc, _, _, cfg_ctrl, _, _ = _armar_menu_principal([("Humano en línea", "Contraseña")])
    mc.selected_menu.set("fin")

    mc.manejar_menu_bloqueado()

    assert mc.selected_menu.get() == "config"
    cfg_ctrl.renderizar.assert_called_once()


def test_refresco_interno_no_abre_menu_bloqueado() -> None:
    mc, _, _, cfg_ctrl, _, otros = _armar_menu_principal([("SIMAT", "Contraseña")])
    mc.selected_menu.set("fin")

    mc.renderizar_contenido("fin")

    assert mc.selected_menu.get() == "config"
    assert not otros["fin"].renderizar.called
    cfg_ctrl.renderizar.assert_called_once()


def test_show_app_abre_config_si_incompleta_y_fin_si_completa() -> None:
    app = object.__new__(interfaz.EduSyncApp)
    app.login_view = Mock()
    app.vista_carga = Mock()
    app.app_view = Mock()
    app.select_menu = Mock()
    app._configuracion_completa_segura = Mock(return_value=False)
    app.menu_controlador = Mock(keys_visibles=TextosMenuPrincipal.KEYS_USUARIO)

    app.show_app()
    app.select_menu.assert_called_once_with("config")

    app.select_menu.reset_mock()
    app._configuracion_completa_segura.return_value = True
    app.show_app()
    app.select_menu.assert_called_once_with("fin")

    # Superadmin no depende de la configuración de la institución.
    app.select_menu.reset_mock()
    app.menu_controlador.keys_visibles = TextosMenuPrincipal.KEYS_SUPERADMIN
    app.show_app()
    app.select_menu.assert_called_once_with("usuarios")


@pytest.mark.parametrize(
    "texto,en_ejecucion", [(TextosProcesos.PROXIMAMENTE, False), (TextosProcesos.EJECUTAR, True)]
)
def test_proximamente_no_impide_cerrar_sesion(texto, en_ejecucion) -> None:
    app = object.__new__(interfaz.EduSyncApp)
    app.controlador_config = Mock(procesando_firma=False)
    boton = Mock()
    boton.cget.side_effect = {"state": "disabled", "text": texto}.get
    app.action_buttons = [boton]
    assert app._acciones_en_ejecucion() is en_ejecucion


# ----------------------- Configuración MVC ----------------------- #


def _controlador_config(pendientes=None):
    modelo = Mock(spec=ModeloConfiguracion)
    modelo.pendientes_seguros.return_value = list(pendientes or [])
    modelo.pendientes_formulario.return_value = []
    modelo.guardar.return_value = "C:/modelo/firma_digital.png"
    on_estado = Mock()
    estado = Mock()
    dialogos = Mock()
    ctrl = ConfiguracionControlador(
        modelo=modelo,
        colores=dict(interfaz.COLORES),
        dialogos=dialogos,
        on_estado_cambiado=on_estado,
        establecer_estado=estado,
        programar_ui=lambda cb: cb(),
    )
    vista = Mock()
    vista.esta_viva.return_value = True
    vista.leer_datos.return_value = DatosConfiguracion(nombre_institucion="IE Prueba")
    vista.pestana_activa.return_value = TextosConfiguracion.TAB_INSTITUCION
    ctrl.vista = vista
    return ctrl, modelo, vista, on_estado, estado, dialogos


def test_config_guardar_una_pestana_continua_con_la_siguiente() -> None:
    pend = [("SGES", "Página web"), ("SGES", "Usuario")]
    ctrl, modelo, vista, on_estado, estado, dialogos = _controlador_config(pend)

    ctrl.guardar()

    modelo.guardar.assert_called_once_with(vista.leer_datos.return_value)
    on_estado.assert_called_once_with(False, pend)
    # Guardar por pestañas es el recorrido normal: sin ventanas de advertencia.
    dialogos.advertencia.assert_not_called()
    dialogos.info.assert_not_called()
    assert "SGES" in vista.mostrar_mensaje.call_args.args[0]
    vista.mostrar_pestana.assert_called_once_with("SGES")
    assert vista.mostrar_mensaje.call_args.kwargs["ms"] == 5000
    estado.assert_called_once_with(TextosConfiguracion.PARCIAL_STATUS)


def test_config_guardar_completo_habilita_menus() -> None:
    ctrl, _, vista, on_estado, estado, dialogos = _controlador_config(pendientes=[])

    ctrl.guardar()

    on_estado.assert_called_once_with(True, [])
    dialogos.info.assert_called_once()
    dialogos.advertencia.assert_not_called()
    vista.mostrar_pestana.assert_not_called()
    estado.assert_called_once_with(TextosConfiguracion.COMPLETA_STATUS)
    assert vista.mostrar_mensaje.call_args.kwargs["ms"] == 5000


def test_config_guardar_error_muestra_mensaje_y_registra() -> None:
    ctrl, modelo, _, on_estado, _, dialogos = _controlador_config([])
    modelo.guardar.side_effect = RuntimeError("fallo sqlite")

    with patch.object(menu_configuracion, "registrar_error") as reg:
        ctrl.guardar()

    reg.assert_called_once()
    on_estado.assert_not_called()
    dialogos.error.assert_called_once_with(
        TextosConfiguracion.GUARDAR_ERROR_TITULO, TextosConfiguracion.GUARDAR_ERROR
    )
    dialogos.info.assert_not_called()
    dialogos.advertencia.assert_not_called()


def test_config_seleccionar_firma_procesa_y_actualiza_vista() -> None:
    ctrl, modelo, vista, _, _, dialogos = _controlador_config([])
    dialogos.elegir_imagen.return_value = "D:/firmas/firma.jpg"

    ctrl.seleccionar_firma()

    # Mientras el hilo trabaja: barra visible y ningún resultado todavía.
    modelo.procesar_firma_async.assert_called_once()
    assert modelo.procesar_firma_async.call_args.args == ("D:/firmas/firma.jpg",)
    vista.iniciar_progreso_firma.assert_called_once()
    vista.terminar_progreso_firma.assert_not_called()
    vista.establecer_ruta_firma.assert_not_called()
    assert ctrl.procesando_firma

    # Un segundo clic no lanza otro procesamiento.
    ctrl.seleccionar_firma()
    modelo.procesar_firma_async.assert_called_once()

    modelo.procesar_firma_async.call_args.kwargs["al_terminar"](
        ResultadoFirma(
            ruta="D:/modelo/.tmp/firma_digital_seleccionada.png",
            accion="fondo_removido",
        )
    )

    assert not ctrl.procesando_firma
    vista.terminar_progreso_firma.assert_called_once()
    vista.establecer_ruta_firma.assert_called_once_with(
        "D:/modelo/.tmp/firma_digital_seleccionada.png",
        ruta_var_original="D:/firmas/firma.jpg",
    )
    assert vista.mostrar_mensaje.call_args.args[1] == "success"


def test_config_seleccionar_firma_cancelado_no_hace_nada() -> None:
    ctrl, modelo, vista, _, _, dialogos = _controlador_config([])
    dialogos.elegir_imagen.return_value = ""

    ctrl.seleccionar_firma()

    modelo.procesar_firma_async.assert_not_called()
    vista.iniciar_progreso_firma.assert_not_called()
    vista.establecer_ruta_firma.assert_not_called()


def test_config_seleccionar_firma_error_conserva_original() -> None:
    ctrl, modelo, vista, _, _, dialogos = _controlador_config([])
    dialogos.elegir_imagen.return_value = "D:/firmas/firma.jpg"
    modelo.procesar_firma_async.side_effect = lambda ruta, **kw: kw["al_terminar"](
        ResultadoFirma(ruta=ruta, accion="original", error="sin onnx")
    )

    ctrl.seleccionar_firma()

    assert not ctrl.procesando_firma
    vista.terminar_progreso_firma.assert_called_once()
    vista.establecer_ruta_firma.assert_called_once()
    assert "sin onnx" in vista.mostrar_mensaje.call_args.args[0]
    assert vista.mostrar_mensaje.call_args.args[1] == "danger"


def test_modelo_procesa_firma_en_hilo_y_reporta_progreso(tmp_path: Path) -> None:
    from PIL import Image, ImageDraw

    imagen = Image.new("RGB", (300, 160), "white")
    ImageDraw.Draw(imagen).line([(60, 90), (120, 50), (180, 110), (240, 60)], (20, 30, 120), 5)
    origen = tmp_path / "firma.png"
    imagen.save(origen)
    _HiloFake.instancias.clear()
    modelo = ModeloConfiguracion(fabrica_hilo=_HiloFake)
    avances: list[tuple[float, float]] = []
    resultados: list[ResultadoFirma] = []

    with patch.object(menu_configuracion, "ruta_carpeta_modelo", return_value=tmp_path), patch(
        "simat.imagenes.quitar_fondo_con_ia", side_effect=lambda img: img.copy()
    ):
        modelo.procesar_firma_async(
            str(origen),
            programar_ui=lambda cb: cb(),
            al_avanzar=lambda desde, hasta: avances.append((desde, hasta)),
            al_terminar=resultados.append,
        )
        hilo = _HiloFake.instancias[-1]
        assert hilo.iniciado and hilo.daemon and not resultados
        hilo.target()

    # La firma queda en modelo/ sin esperar a Guardar.
    assert resultados[0].error is None
    assert Path(resultados[0].ruta) == tmp_path / "firma_digital.png"
    assert (tmp_path / "firma_digital.png").is_file()
    assert not any((tmp_path / ".tmp").iterdir())
    # Los tramos son continuos: cada fase empieza donde terminó la anterior.
    assert avances[0][0] == 0 and avances[-1][1] < 100 and len(avances) == 5
    assert all(a[1] == b[0] for a, b in zip(avances, avances[1:]))


def test_fallo_al_procesar_conserva_la_firma_anterior(tmp_path: Path) -> None:
    (tmp_path / "firma_digital.png").write_bytes(b"anterior")
    danada = tmp_path / "danada.jpg"
    danada.write_bytes(b"no es una imagen")
    with patch.object(menu_configuracion, "ruta_carpeta_modelo", return_value=tmp_path):
        resultado = ModeloConfiguracion().procesar_firma_seleccionada(str(danada))
    assert resultado.error and resultado.ruta == str(danada)
    assert (tmp_path / "firma_digital.png").read_bytes() == b"anterior"


def test_firma_procesada_se_recupera_si_se_cerro_sin_guardar(tmp_path: Path) -> None:
    with patch.object(menu_configuracion, "ruta_carpeta_modelo", return_value=tmp_path), patch.object(
        menu_configuracion, "obtener_configuracion", return_value=None
    ), patch.object(menu_configuracion, "obtener_credenciales_portal", return_value=None):
        assert ModeloConfiguracion().cargar().firma_digital == ""
        (tmp_path / "firma_digital.png").write_bytes(b"png")
        assert ModeloConfiguracion().cargar().firma_digital == str(tmp_path / "firma_digital.png")


@pytest.mark.parametrize(
    "pendientes,bloqueadas",
    [
        ([("Datos institucionales", "Firma digital"), ("SIMAT", "Usuario")],
         {"SIMAT", "SGES", "Humano en línea"}),
        ([("SIMAT", "Usuario"), ("SGES", "Usuario")], set()),
        ([], set()),
    ],
)
def test_pestanas_bloqueadas_hasta_guardar_institucion(pendientes, bloqueadas) -> None:
    ctrl, _, vista, _, _, _ = _controlador_config(pendientes)
    with patch.object(menu_configuracion, "ConfiguracionVista", return_value=vista):
        ctrl.renderizar(Mock())
    vista.bloquear_pestanas.assert_called_once_with(bloqueadas)


@pytest.mark.parametrize(
    "guardado_pendiente,vacios,activa,habilitado",
    [
        # Primera vez: solo importa la pestaña abierta.
        (["Datos institucionales", "SIMAT"], ["Datos institucionales", "SIMAT"],
         "Datos institucionales", False),
        (["Datos institucionales", "SIMAT"], ["SIMAT"], "Datos institucionales", True),
        (["SIMAT", "SGES"], ["SIMAT", "SGES"], "SIMAT", False),
        (["SIMAT", "SGES"], ["SGES"], "SIMAT", True),
        # Vaciar un dato ya guardado impide guardar desde cualquier pestaña.
        ([], ["SIMAT"], "SGES", False),
        ([], [], "SGES", True),
    ],
)
def test_guardar_se_activa_solo_sin_campos_vacios(
    guardado_pendiente, vacios, activa, habilitado
) -> None:
    ctrl, modelo, vista, _, _, _ = _controlador_config([(s, "x") for s in guardado_pendiente])
    modelo.pendientes_formulario.return_value = [(s, "x") for s in vacios]
    vista.pestana_activa.return_value = activa
    ctrl._aplicar_bloqueos(modelo.pendientes_seguros())
    vista.habilitar_guardar.assert_called_once_with(habilitado)


def test_pendientes_formulario_ignora_espacios_y_exige_firma_en_disco(tmp_path: Path) -> None:
    firma = tmp_path / "firma.png"
    datos = DatosConfiguracion("IE", "1", "   ", str(firma), "u", "p", "url", "u", "p", "u", "p")
    faltan = ModeloConfiguracion.pendientes_formulario
    with patch.object(menu_configuracion, "ruta_carpeta_modelo", return_value=tmp_path):
        assert [c for _, c in faltan(datos)] == ["Nombre del rector", "Firma digital"]
        firma.write_bytes(b"png")
        datos.nombre_rector = "Rector"
        assert faltan(datos) == []


def test_no_se_cambia_de_menu_mientras_se_procesa_la_firma() -> None:
    mc, _, _, cfg_ctrl, _, otros = _armar_menu_principal(pendientes=[])
    cfg_ctrl.procesando_firma = True

    mc.select_menu("docentes")
    mc.select_menu("config")

    otros["docentes"].renderizar.assert_not_called()
    cfg_ctrl.renderizar.assert_not_called()


def test_aviso_inicial_es_breve_y_solo_si_faltan_datos() -> None:
    for pendientes, esperado in (([("SGES", "Usuario")], 1), ([], 0)):
        ctrl, _, vista, _, _, _ = _controlador_config(pendientes)
        with patch.object(menu_configuracion, "ConfiguracionVista", return_value=vista):
            ctrl.renderizar(Mock())
        assert vista.mostrar_mensaje.call_count == esperado
    assert TextosMenuPrincipal.AVISO_BLOQUEADO == (
        "Diligencia todos los datos para avanzar en los demás procesos"
    )


def test_modelo_configuracion_pendientes_seguros_captura_fallos() -> None:
    m = ModeloConfiguracion()
    with patch.object(menu_configuracion, "obtener_pendientes_configuracion", side_effect=OSError("db")):
        assert m.pendientes_seguros() == [TextosMenuPrincipal.PENDIENTE_LECTURA_FALLIDA]
        assert not m.esta_completa_seguro()


def test_modelo_configuracion_guardar_persiste_todo(tmp_path: Path) -> None:
    m = ModeloConfiguracion()
    firma_origen = tmp_path / "sello.png"
    firma_origen.write_bytes(b"png")
    datos = DatosConfiguracion(
        nombre_institucion="IE",
        documento_identificacion="123",
        nombre_rector="Rector",
        firma_digital=str(firma_origen),
        simat_usuario="u_simat",
        simat_contrasena="p_simat",
        sges_url="https://sges.example",
        sges_usuario="u_sges",
        sges_contrasena="p_sges",
        humano_usuario="cc",
        humano_contrasena="p_humano",
    )
    with patch.object(menu_configuracion, "ruta_carpeta_modelo", return_value=tmp_path), patch(
        "simat.imagenes.convertir_imagen_a_png"
    ) as convertir, patch.object(menu_configuracion, "guardar_configuracion") as g_cfg, patch.object(
        menu_configuracion, "guardar_credenciales_portal"
    ) as g_cred:
        destino = tmp_path / "firma_digital.png"
        convertir.side_effect = lambda origen, dst, **kw: destino
        ruta = m.guardar(datos)

    convertir.assert_called_once()
    assert convertir.call_args.kwargs == {"quitar_fondo": False, "recortar": True}
    assert ruta == str(tmp_path / "firma_digital.png")
    assert g_cfg.call_args.kwargs["firma_digital"] == ruta
    portales = [llamada.args[0] for llamada in g_cred.call_args_list]
    assert portales == ["SGES", "SIMAT", "HUMANO"]


# ----------------------- Login y ModeloAutenticacion ----------------------- #


def test_modelo_autenticacion_exige_estado_activo() -> None:
    m = ModeloAutenticacion()
    with patch.object(
        modelo_procesos,
        "autenticar_usuario",
        return_value=Mock(username="ana", estado="active", rol="rector"),
    ):
        sesion = m.autenticar(" ana ", "123")
        assert sesion == UsuarioSesion(nombre="ana", rol="rector")

    with patch.object(
        modelo_procesos,
        "autenticar_usuario",
        return_value=Mock(username="ana", estado="inactive", rol="rector"),
    ):
        with pytest.raises(CuentaInhabilitadaError):
            m.autenticar("ana", "123")


def test_controlador_login_flujo_exitoso() -> None:
    modelo_auth = Mock(spec=ModeloAutenticacion)
    modelo_auth.autenticar.return_value = UsuarioSesion("ana", "admin")
    al_autenticar = Mock()
    estado = Mock()
    vista = Mock(spec=VistaLogin)
    vista.obtener_usuario.return_value = " ana "
    vista.obtener_contrasena.return_value = "123"

    ctrl = ControladorLogin(
        modelo_auth=modelo_auth,
        modelo_procesos=ModeloProcesos(),
        obtener_vista=lambda: vista,
        establecer_estado=estado,
        al_autenticar=al_autenticar,
        programar_ui=lambda cb: cb(),
        fabrica_hilo=_HiloFake,
    )
    _HiloFake.instancias.clear()
    ctrl.intentar_login()
    ctrl.intentar_login()  # Enter repetido: no envía otra petición.
    # Hasta que responde el servidor, la ventana sigue libre y el botón ocupado.
    al_autenticar.assert_not_called()
    vista.establecer_cargando.assert_called_once_with(True)
    assert len(_HiloFake.instancias) == 1
    _HiloFake.instancias[0].target()

    modelo_auth.autenticar.assert_called_once_with("ana", "123")
    vista.establecer_cargando.assert_any_call(True)
    vista.establecer_cargando.assert_called_with(False)
    estado.assert_any_call(TextosLogin.VALIDANDO)
    al_autenticar.assert_called_once_with(UsuarioSesion("ana", "admin"))


@pytest.mark.parametrize(
    "error,fragmento",
    [
        (AuthError("Credenciales inválidas"), "Credenciales inválidas"),
        (CuentaInhabilitadaError(), TextosLogin.CUENTA_INHABILITADA),
        (RuntimeError("sin red"), TextosLogin.ERROR_CONEXION),
    ],
)
def test_controlador_login_maneja_errores(error, fragmento) -> None:
    modelo_auth = Mock(spec=ModeloAutenticacion)
    modelo_auth.autenticar.side_effect = error
    al_autenticar = Mock()
    estado = Mock()
    vista = Mock(spec=VistaLogin)
    vista.obtener_usuario.return_value = "ana"
    vista.obtener_contrasena.return_value = "123"

    ctrl = ControladorLogin(
        modelo_auth=modelo_auth,
        modelo_procesos=ModeloProcesos(),
        obtener_vista=lambda: vista,
        establecer_estado=estado,
        al_autenticar=al_autenticar,
        programar_ui=lambda cb: cb(),
        fabrica_hilo=_HiloFake,
    )
    _HiloFake.instancias.clear()
    ctrl.intentar_login()
    ctrl.intentar_login()  # Enter repetido: no envía otra petición.
    # Hasta que responde el servidor, la ventana sigue libre y el botón ocupado.
    al_autenticar.assert_not_called()
    vista.establecer_cargando.assert_called_once_with(True)
    assert len(_HiloFake.instancias) == 1
    _HiloFake.instancias[0].target()

    vista.establecer_error.assert_any_call(fragmento)
    estado.assert_any_call(TextosLogin.FALLO)
    vista.establecer_cargando.assert_called_with(False)
    al_autenticar.assert_not_called()
