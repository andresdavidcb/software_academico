"""Punto de entrada y composición de la interfaz gráfica de EduSync (MVC).

Este archivo es deliberadamente pequeño: instancia los modelos, las vistas y los
controladores de cada módulo y los conecta entre sí.

Estructura de la interfaz:
- ``vista_login.py``: pantalla de inicio de sesión (Vista + Controlador).
- ``menu_principal.py``: barra lateral de menús, bloqueo por Configuración y
  navegación (MenuPrincipalVista + MenuPrincipalControlador).
- ``menu_finalizacion.py``: Finalización año escolar (Modelo + Vista + Controlador).
- ``menu_inicio.py``: Inicio de año escolar (Modelo + Vista + Controlador).
- ``menu_docentes.py``: Docentes (Modelo + Vista + Controlador).
- ``menu_configuracion.py``: Configuración y firma digital (Modelo + Vista + Controlador).
- ``menu_perfil.py``: Perfil de usuario, solo para superadmin (Vista + Controlador).
- ``menu_usuarios.py``: Usuarios, solo para superadmin (Modelo + Vista + Controlador).

Capas transversales:
- ``modelo_procesos.py``: Modelo de autenticación, sesión, estado e hilos de procesos.
- ``componentes.py``: componentes visuales reutilizables, diálogos y paleta de colores.
- ``textos.py``: todos los textos visibles de la interfaz.
- ``menu_base.py``: contratos MVC y vistas/controladores base reutilizables.
"""

from __future__ import annotations

import tkinter as tk
from typing import Any

from componentes import COLORES, Dialogos, DialogoReejecucion
from menu_base import CallbacksProceso, MenuItem
from menu_configuracion import (
    ConfiguracionControlador,
    ConfiguracionVista,
    ModeloConfiguracion,
)
from menu_docentes import DocentesControlador, DocentesModelo
from menu_finalizacion import FinalizacionControlador, FinalizacionModelo
from menu_inicio import InicioControlador, InicioModelo
from menu_perfil import PerfilControlador
from menu_principal import MenuPrincipalControlador, MenuPrincipalVista
from menu_usuarios import ModeloUsuarios, UsuariosControlador
from modelo_procesos import ModeloAutenticacion, ModeloProcesos, UsuarioSesion
from simat.entorno import cargar_env
from textos import (
    ALTO,
    ALTO_MIN,
    ANCHO,
    ANCHO_MIN,
    APP_NAME,
    APP_TAGLINE,
    MS_ESPERA_OCULTA,
    MS_MENSAJE_TEMPORAL,
    TextosFinalizacion,
    TextosLogin,
    TextosMenuPrincipal,
    TextosProcesos,
)
from vista_login import ControladorLogin, VistaCarga, VistaLogin

# Constantes de compatibilidad para código externo que las importaba de interfaz.py
MENSAJE_CONFIRMACION = TextosFinalizacion.MENSAJE_CONFIRMACION
MENSAJE_REEJECUCION = TextosProcesos.MENSAJE_REEJECUCION
OPCION_REEMPLAZAR = TextosProcesos.OPCION_REEMPLAZAR
OPCION_CANCELAR = TextosProcesos.OPCION_CANCELAR


class EduSyncApp(tk.Tk):
    """Ventana raíz y compositor MVC de la aplicación."""

    def __init__(self) -> None:
        super().__init__()
        cargar_env()
        self.title(APP_NAME)
        self.geometry(f"{ANCHO}x{ALTO}")
        self.minsize(ANCHO_MIN, ALTO_MIN)
        self.colors = dict(COLORES)
        self.configure(bg=self.colors["bg"])

        # Variables de estado observadas por las vistas.
        self.selected_menu = tk.StringVar(value=TextosMenuPrincipal.KEY_CONFIG)
        self.status_var = tk.StringVar(value=TextosLogin.ESTADO_INICIAL)
        self.user_var = tk.StringVar(value="")
        self.user_name = ""
        self.action_buttons: list[tk.Button] = []
        self.btn_guardar_config: Any = None
        self._config_mostrar_pestana: Any = None

        # Capa Modelo.
        self.modelo_auth = ModeloAutenticacion()
        self.modelo_config = ModeloConfiguracion()
        self.modelo_procesos = ModeloProcesos()
        # Misma referencia mutable: la vista/consultas siempre ven el estado vivo.
        self.process_states = self.modelo_procesos.estados
        self.dialogos = Dialogos(self)

        self._construir_modulos()
        self._build_ui()
        self.show_login()
        if self.modelo_auth.hay_sesion_guardada():
            self._restaurar_sesion()

    # ------------------------- Composición MVC ------------------------- #

    def _construir_modulos(self) -> None:
        """Instancia y conecta los controladores del menú principal y secciones."""
        self.menu_controlador = MenuPrincipalControlador(
            colores=self.colors,
            modelo_config=self.modelo_config,
            selected_menu=self.selected_menu,
            establecer_estado=self.status_var.set,
            on_menu_renderizado=self._on_menu_renderizado,
        )
        self.menu_items = self.menu_controlador.items

        callbacks_procesos = CallbacksProceso(
            programar_ui=lambda cb: self.after(0, cb),
            obtener_usuario=lambda: self.user_name,
            establecer_estado=self.status_var.set,
            refrescar_actual=self._refrescar_menu_actual,
            al_menu_bloqueado=lambda: self.menu_controlador.manejar_menu_bloqueado(),
            set_acciones_estado=self._set_actions_state,
            al_acceso_denegado=self._al_acceso_denegado,
        )

        self.controlador_fin = FinalizacionControlador(
            modelo=FinalizacionModelo(),
            colores=self.colors,
            modelo_config=self.modelo_config,
            modelo_procesos=self.modelo_procesos,
            dialogos=self.dialogos,
            callbacks=callbacks_procesos,
        )
        self.controlador_inicio = InicioControlador(
            modelo=InicioModelo(),
            colores=self.colors,
            modelo_config=self.modelo_config,
            modelo_procesos=self.modelo_procesos,
            dialogos=self.dialogos,
            callbacks=callbacks_procesos,
        )
        self.controlador_docentes = DocentesControlador(
            modelo=DocentesModelo(),
            colores=self.colors,
            modelo_config=self.modelo_config,
            modelo_procesos=self.modelo_procesos,
            dialogos=self.dialogos,
            callbacks=callbacks_procesos,
        )
        self.controlador_config = ConfiguracionControlador(
            modelo=self.modelo_config,
            colores=self.colors,
            dialogos=self.dialogos,
            on_estado_cambiado=self._on_config_estado_cambiado,
            establecer_estado=self.status_var.set,
            programar_ui=lambda cb: self.after(0, cb),
        )

        self.controlador_perfil = PerfilControlador(
            colores=self.colors, obtener_usuario=lambda: self.user_name
        )
        self.controlador_usuarios = UsuariosControlador(
            modelo=ModeloUsuarios(),
            colores=self.colors,
            dialogos=self.dialogos,
            establecer_estado=self.status_var.set,
            programar_ui=lambda cb: self.after(0, cb),
            al_acceso_denegado=self._al_acceso_denegado,
        )

        for controlador in (
            self.controlador_fin,
            self.controlador_inicio,
            self.controlador_docentes,
            self.controlador_config,
            self.controlador_perfil,
            self.controlador_usuarios,
        ):
            self.menu_controlador.registrar(controlador)

        # Vista auxiliar de compatibilidad con el formato (id, título, desc, cmd, enabled).
        self.menu_actions = {
            "fin": [a.como_tupla() for a in self.controlador_fin.acciones],
            "inicio": [a.como_tupla() for a in self.controlador_inicio.acciones],
        }

    def _build_ui(self) -> None:
        self.container = tk.Frame(self, bg=self.colors["bg"])
        self.container.pack(fill="both", expand=True)

        self.login_view = tk.Frame(self.container, bg=self.colors["bg"])
        self.app_view = tk.Frame(self.container, bg=self.colors["bg"])

        # Login (Vista + Controlador)
        self.vista_login = VistaLogin(
            self.login_view, self.colors, on_login=self._login
        )
        self.entry_usuario = self.vista_login.entry_usuario
        self.entry_contrasena = self.vista_login.entry_contrasena
        self.login_error_var = self.vista_login.login_error_var
        self.btn_login = self.vista_login.btn_login

        self.controlador_login = ControladorLogin(
            modelo_auth=self.modelo_auth,
            modelo_procesos=self.modelo_procesos,
            obtener_vista=lambda: self.vista_login,
            establecer_estado=self.status_var.set,
            al_autenticar=self._al_login_exitoso,
            programar_ui=lambda cb: self.after(0, cb),
        )

        self.vista_carga = VistaCarga(self.container, self.colors)

        # Menú principal (barra lateral + contenedor de cada módulo)
        self.menu_vista = MenuPrincipalVista(
            self.app_view,
            self.colors,
            items=self.menu_items,
            user_var=self.user_var,
            status_var=self.status_var,
            on_select_menu=self.select_menu,
            on_logout=self.logout,
        )
        self.menu_controlador.set_vista(self.menu_vista)

        # Referencias de compatibilidad con atributos históricos de la ventana.
        self.menu_buttons = self.menu_vista.menu_buttons
        self.header_title = self.menu_vista.header_title
        self.header_subtitle = self.menu_vista.header_subtitle
        self.content_title = self.menu_vista.content_title
        self.content_desc = self.menu_vista.content_desc
        self.content_card = self.menu_vista.content_card
        self.actions_frame = self.menu_vista.actions_frame

    def _on_menu_renderizado(self, key: str, controlador: Any) -> None:
        self.action_buttons = list(controlador.action_buttons)
        if key == TextosMenuPrincipal.KEY_CONFIG and controlador.vista is not None:
            self.btn_guardar_config = controlador.vista.btn_guardar
            self._config_mostrar_pestana = controlador.vista.mostrar_pestana

    def _on_config_estado_cambiado(
        self, completa: bool, pendientes: list[tuple[str, str]]
    ) -> None:
        self.menu_controlador.pintar_lateral(completa=completa)

    # ------------------------- Navegación ------------------------- #

    def select_menu(self, key: str) -> None:
        self.menu_controlador.select_menu(key)

    def _render_menu_content(self, key: str) -> None:
        self.menu_controlador.renderizar_contenido(key)

    def _pintar_menu_lateral(self, completa: bool | None = None) -> None:
        self.menu_controlador.pintar_lateral(completa)

    def _pendientes_config_segura(self) -> list[tuple[str, str]]:
        return self.modelo_config.pendientes_seguros()

    def _configuracion_completa_segura(self) -> bool:
        return self.modelo_config.esta_completa_seguro()

    @staticmethod
    def _pendientes_config_texto(pendientes: list[tuple[str, str]]) -> str:
        return MenuPrincipalControlador.pendientes_texto(pendientes)

    @staticmethod
    def _pendientes_config_multilinea(pendientes: list[tuple[str, str]]) -> str:
        return ConfiguracionVista.pendientes_multilinea(pendientes)

    def _esta_en_config_renderizada(self) -> bool:
        return self.menu_controlador.esta_en_config_renderizada()

    def _manejar_menu_bloqueado(
        self, pendientes: list[tuple[str, str]] | None = None
    ) -> None:
        self.menu_controlador.manejar_menu_bloqueado(pendientes)

    def _mostrar_mensaje_config(
        self, mensaje: str, tipo: str = "success", ms: int = MS_MENSAJE_TEMPORAL
    ) -> None:
        self.controlador_config.mostrar_mensaje(mensaje, tipo, ms=ms)

    def _refrescar_menu_actual(self) -> None:
        try:
            self.menu_controlador.renderizar_contenido(self.selected_menu.get())
        except Exception:
            pass

    # ------------------------- Sesión / Login ------------------------- #

    def show_login(self) -> None:
        self.app_view.pack_forget()
        self.login_view.pack(fill="both", expand=True)
        self.status_var.set(TextosLogin.ESTADO_INICIAL)
        self.vista_login.limpiar()
        self.after(100, self.vista_login.enfocar_usuario)

    def _restaurar_sesion(self) -> None:
        """Valida la sesión guardada con la ventana oculta y la muestra ya en su pantalla."""
        self.withdraw()
        self.login_view.pack_forget()
        self.vista_carga.mostrar()
        # Con internet lento se muestra la espera: parecería que la aplicación no abrió.
        espera = self.after(MS_ESPERA_OCULTA, self.deiconify)

        def _al_terminar() -> None:
            self.after_cancel(espera)
            if not self.user_name:
                self.vista_carga.ocultar()
                self.login_view.pack(fill="both", expand=True)
                self.vista_login.enfocar_usuario()
            self.deiconify()

        # El hilo solo puede avisar a la ventana cuando mainloop ya está en marcha.
        self.after(0, lambda: self.controlador_login.restaurar_sesion(_al_terminar))

    def show_app(self) -> None:
        self.login_view.pack_forget()
        self.vista_carga.ocultar()
        self.app_view.pack(fill="both", expand=True)
        if self.menu_controlador.keys_visibles == TextosMenuPrincipal.KEYS_SUPERADMIN:
            self.select_menu(TextosMenuPrincipal.KEY_USUARIOS)
            return
        inicial = (
            TextosMenuPrincipal.KEY_FIN
            if self._configuracion_completa_segura()
            else TextosMenuPrincipal.KEY_CONFIG
        )
        self.select_menu(inicial)

    def _login(self) -> None:
        self.controlador_login.intentar_login()

    def _al_login_exitoso(self, sesion: UsuarioSesion) -> None:
        self.user_name = sesion.nombre
        rol = f" ({sesion.rol})" if sesion.rol else ""
        self.user_var.set(
            TextosLogin.SESION_INICIADA.format(nombre=sesion.nombre, rol=rol)
        )
        self.status_var.set(TextosLogin.BIENVENIDA.format(nombre=self.user_name))
        self.modelo_procesos.sesion = sesion.servidor
        self.controlador_usuarios.modelo.sesion = sesion.servidor
        self.menu_controlador.establecer_superadmin(sesion.es_superadmin)
        self.modelo_procesos.cargar_estados(self.user_name)
        self.show_app()

    def logout(self) -> None:
        if self._acciones_en_ejecucion():
            self.dialogos.advertencia(
                TextosMenuPrincipal.PROCESO_EN_EJECUCION_TITULO,
                TextosMenuPrincipal.PROCESO_EN_EJECUCION_MSG,
            )
            return
        self._cerrar_sesion()

    def _al_acceso_denegado(self, mensaje: str) -> None:
        """La cuenta se suspendió con la aplicación abierta: vuelve al inicio de sesión."""
        if not self.user_name:
            return
        self._cerrar_sesion()
        self.vista_login.establecer_error(mensaje)

    def _cerrar_sesion(self) -> None:
        self.modelo_auth.olvidar()
        self.user_name = ""
        self.user_var.set("")
        self.modelo_procesos.limpiar_estados()
        self.modelo_procesos.sesion = None
        self.controlador_usuarios.cerrar_sesion()
        self.menu_controlador.establecer_superadmin(False)
        self.selected_menu.set(TextosMenuPrincipal.KEY_CONFIG)
        self.show_login()

    # ------------------------- Estado de botones ------------------------- #

    def _acciones_en_ejecucion(self) -> bool:
        if self.controlador_config.procesando_firma:
            return True
        # "Próximamente" siempre está desactivado: no indica un proceso en marcha.
        return any(
            str(btn.cget("state")) == tk.DISABLED
            and btn.cget("text") != TextosProcesos.PROXIMAMENTE
            for btn in self.action_buttons
        )

    def _set_actions_state(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        for btn in self.action_buttons:
            # No reactivar el botón "Próximamente"
            if btn.cget("text") == TextosProcesos.PROXIMAMENTE:
                btn.config(state=tk.DISABLED)
                continue
            btn.config(state=state)


# Compatibilidad con código existente
class InterfazReporte(EduSyncApp):
    """Alias de compatibilidad para la app principal."""


def main() -> None:
    EduSyncApp().mainloop()


if __name__ == "__main__":
    main()
