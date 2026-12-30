"""Pruebas del menú de superadmin (Perfil de usuario y Usuarios), sin red ni ventanas."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from menu_perfil import PerfilControlador
from menu_principal import MenuPrincipalControlador
from menu_usuarios import CuentaUsuario, ModeloUsuarios, UsuariosControlador
from modelo_procesos import AccesoDenegadoError, AuthError
from textos import TextosPerfil, TextosUsuarios


class _HiloInmediato:
    def __init__(self, target, daemon=None):
        self.start = target


FILAS = [
    {"username": "andrew", "rol": "usuario", "user_state": "active"},
    {"username": "jefe", "rol": "superadmin", "user_state": "active", "es_propia": True},
    {"username": "luz", "rol": "usuario", "user_state": "suspended", "due_date": "2027-01-31"},
]


def _controlador(respuestas=None, seleccion=""):
    modelo = ModeloUsuarios(fabrica_hilo=_HiloInmediato)
    modelo.sesion = Mock()
    respuestas = {"admin_listar_usuarios": (200, FILAS), "admin_cambiar_estado": (204, None)} | (
        respuestas or {}
    )
    modelo.sesion.llamar.side_effect = lambda funcion, cuerpo=None: respuestas[funcion]
    ctrl = UsuariosControlador(
        modelo=modelo,
        colores={},
        dialogos=Mock(),
        establecer_estado=Mock(),
        programar_ui=lambda cb: cb(),
        al_acceso_denegado=Mock(),
    )
    ctrl.vista = Mock()
    ctrl.vista.usuario_seleccionado.return_value = seleccion
    ctrl.actualizar()
    return ctrl


def _cambios(ctrl):
    return [
        c.args[1]
        for c in ctrl.modelo.sesion.llamar.call_args_list
        if c.args[0] == "admin_cambiar_estado"
    ]


def test_lista_las_cuentas() -> None:
    ctrl = _controlador()
    assert list(ctrl.cuentas) == ["andrew", "jefe", "luz"]
    ctrl.vista.mostrar_mensaje.assert_called_with("3 cuentas registradas.")


def test_fila_visible() -> None:
    assert CuentaUsuario("luz", "usuario", "suspended", "2027-01-31").como_fila() == (
        "luz", "Suspendida", "Usuario", "2027-01-31", "—",
    )
    assert CuentaUsuario("ana", "usuario", "active", vencida=True).como_fila()[1] == "Vencida"
    assert CuentaUsuario("yo", "superadmin", "active", es_propia=True).como_fila()[0] == "yo (tú)"


def test_suspender_pide_confirmacion() -> None:
    ctrl = _controlador(seleccion="andrew")
    ctrl.dialogos.confirmar_si_no.return_value = False
    ctrl.cambiar_estado()
    assert _cambios(ctrl) == []
    ctrl.dialogos.confirmar_si_no.return_value = True
    ctrl.cambiar_estado()
    assert _cambios(ctrl) == [{"p_username": "andrew", "p_estado": "suspended"}]
    ctrl.vista.mostrar_mensaje.assert_called_with("La cuenta de andrew quedó suspendida.")


def test_reactivar_no_pide_confirmacion() -> None:
    ctrl = _controlador(seleccion="luz")
    ctrl.cambiar_estado()
    ctrl.dialogos.confirmar_si_no.assert_not_called()
    assert _cambios(ctrl) == [{"p_username": "luz", "p_estado": "active"}]


def test_no_se_puede_suspender_la_cuenta_propia() -> None:
    ctrl = _controlador(seleccion="jefe")
    ctrl.cambiar_estado()
    assert _cambios(ctrl) == []
    assert ctrl.vista.configurar_cambio.call_args.kwargs["habilitado"] is False


@pytest.mark.parametrize(
    "respuesta,mensaje",
    [
        ((403, {"code": "42501"}), TextosUsuarios.ERROR_PERMISO),
        ((404, {}), TextosUsuarios.ERROR_NO_INSTALADO),
        ((400, {"code": "P0001", "message": "Aviso"}), "Aviso"),
        ((500, None), TextosUsuarios.ERROR_INESPERADO),
    ],
)
def test_errores_del_servidor(respuesta, mensaje) -> None:
    ctrl = _controlador({"admin_listar_usuarios": respuesta})
    ctrl.vista.mostrar_mensaje.assert_called_with(mensaje, error=True)
    ctrl.vista.habilitar_actualizar.assert_called_with(True)


def test_sesion_vencida_vuelve_al_login() -> None:
    ctrl = _controlador()
    ctrl.modelo.sesion.llamar.side_effect = AccesoDenegadoError("venció")
    ctrl.actualizar()
    ctrl._al_acceso_denegado.assert_called_once_with("venció")


def test_respuesta_tardia_se_descarta_al_cerrar_sesion() -> None:
    ctrl = _controlador()
    pendientes = []
    ctrl._programar_ui = pendientes.append
    vista = ctrl.vista
    ctrl.actualizar()
    ctrl.cerrar_sesion()
    vista.mostrar_cuentas.reset_mock()
    pendientes[0]()
    vista.mostrar_cuentas.assert_not_called()
    assert ctrl.cuentas == {} and ctrl.modelo.sesion is None


@pytest.mark.parametrize(
    "superadmin,pedido,destino",
    [
        (True, "usuarios", "usuarios"),
        (True, "perfil", "perfil"),
        (True, "config", "perfil"),
        (True, "fin", "perfil"),
        (False, "usuarios", "config"),
        (False, "perfil", "config"),
        (False, "fin", "fin"),
    ],
)
@pytest.mark.parametrize("metodo", ["select_menu", "renderizar_contenido"])
def test_cada_rol_solo_abre_su_menu(superadmin, pedido, destino, metodo) -> None:
    config = Mock()
    # Para superadmin no importa que falte la configuración de la institución.
    config.pendientes_seguros.return_value = [("SIMAT", "Usuario")] if superadmin else []
    config.esta_completa_seguro.return_value = not superadmin
    menu = MenuPrincipalControlador(
        colores={}, modelo_config=config, selected_menu=Mock(), establecer_estado=Mock()
    )
    for key in ("config", "fin", "perfil", "usuarios"):
        menu.registrar(Mock(key=key, header=("a", "b", "c", "d"), procesando_firma=False))
    menu.set_vista(Mock())
    menu.vista.mostrar_menus.assert_called_with(("config", "docentes", "fin", "inicio"))
    menu.establecer_superadmin(superadmin)
    if superadmin:
        menu.vista.mostrar_menus.assert_called_with(("perfil", "usuarios"))
    getattr(menu, metodo)(pedido)
    assert [k for k, m in menu.menus.items() if m.renderizar.called] == [destino]


def test_perfil_solo_avisa_que_estara_disponible() -> None:
    ctrl = PerfilControlador(colores={}, obtener_usuario=lambda: "jefe")
    ctrl.vista = Mock()
    for accion in (ctrl.guardar_nombre, ctrl.solicitar_contrasena):
        ctrl.vista.reset_mock()
        accion()
        ctrl.vista.mostrar_mensaje.assert_called_once_with(TextosPerfil.PROXIMAMENTE)


def test_modelo_sin_sesion_no_consulta() -> None:
    with pytest.raises(AuthError):
        ModeloUsuarios()._listar(None)


def test_funciones_sql_exigen_superadmin_y_estan_cerradas() -> None:
    sql = (Path(__file__).parents[1] / "supabase" / "02_administrar_usuarios.sql").read_text(
        encoding="utf-8"
    )
    assert sql.count("perform public.exigir_superadmin();") == 2
    assert sql.count("from public, anon, authenticated;") == 3
    assert "to anon" not in sql
