"""Menú Usuarios (solo superadmin): Modelo, Vista y Controlador.

Permite suspender y reactivar cuentas. Quién puede hacerlo lo decide el servidor
(``supabase/02_administrar_usuarios.sql``); aquí solo se muestra y se solicita.
"""

from __future__ import annotations

import threading
import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk
from typing import Any, Callable

from componentes import Dialogos
from menu_base import ControladorMenuBase
from modelo_procesos import AccesoDenegadoError, AuthError, registrar_error
from simat.auth import SesionServidor
from textos import TextosUsuarios

ACTIVA = "active"
SUSPENDIDA = "suspended"


@dataclass(frozen=True)
class CuentaUsuario:
    """Cuenta de EduSync tal como la informa el servidor."""

    usuario: str
    rol: str
    estado: str
    vence: str = ""
    vencida: bool = False
    institucion: str = ""
    es_propia: bool = False

    @property
    def activa(self) -> bool:
        return self.estado == ACTIVA

    def como_fila(self) -> tuple[str, ...]:
        estado = TextosUsuarios.ESTADOS.get(self.estado, self.estado)
        if self.activa and self.vencida:
            estado = TextosUsuarios.ESTADO_VENCIDA
        usuario = self.usuario
        if self.es_propia:
            usuario = TextosUsuarios.CUENTA_PROPIA.format(usuario=usuario)
        return (
            usuario,
            estado,
            TextosUsuarios.ROLES.get(self.rol, self.rol),
            self.vence or TextosUsuarios.SIN_VALOR,
            self.institucion or TextosUsuarios.SIN_VALOR,
        )


class ModeloUsuarios:
    """Consulta y cambia cuentas en el servidor, sin bloquear la ventana."""

    def __init__(self, fabrica_hilo: Callable[..., Any] | None = None) -> None:
        self.sesion: SesionServidor | None = None
        self._fabrica_hilo = fabrica_hilo if fabrica_hilo is not None else threading.Thread

    @staticmethod
    def _llamar(
        sesion: SesionServidor | None, funcion: str, cuerpo: dict[str, Any] | None = None
    ) -> Any:
        if sesion is None:
            raise AuthError(TextosUsuarios.ERROR_PERMISO)
        estado, datos = sesion.llamar(funcion, cuerpo)
        if estado in (200, 204):
            return datos
        if estado == 403:
            raise AuthError(TextosUsuarios.ERROR_PERMISO)
        if estado == 404:
            raise AuthError(TextosUsuarios.ERROR_NO_INSTALADO)
        if isinstance(datos, dict) and datos.get("code") == "P0001":
            raise AuthError(str(datos.get("message") or TextosUsuarios.ERROR_INESPERADO))
        raise AuthError(TextosUsuarios.ERROR_INESPERADO)

    def _listar(self, sesion: SesionServidor | None) -> list[CuentaUsuario]:
        filas = self._llamar(sesion, "admin_listar_usuarios") or []
        return [
            CuentaUsuario(
                usuario=str(f["username"]),
                rol=str(f["rol"]),
                estado=str(f["user_state"]),
                vence=str(f.get("due_date") or ""),
                vencida=bool(f.get("vencida")),
                institucion=str(f.get("institucion") or ""),
                es_propia=bool(f.get("es_propia")),
            )
            for f in filas
        ]

    def consultar_async(
        self,
        *,
        programar_ui: Callable[[Callable[[], None]], None],
        al_exito: Callable[[list[CuentaUsuario]], None],
        al_error: Callable[[AuthError], None],
        cambio: tuple[str, str] | None = None,
    ) -> None:
        """Aplica ``cambio`` (usuario, estado), si lo hay, y devuelve la lista al día."""
        sesion = self.sesion

        def _trabajo() -> None:
            try:
                if cambio is not None:
                    self._llamar(
                        sesion,
                        "admin_cambiar_estado",
                        {"p_username": cambio[0], "p_estado": cambio[1]},
                    )
                cuentas = self._listar(sesion)
            except AuthError as error:
                fallo = error
                programar_ui(lambda: al_error(fallo))
            except Exception as error:
                registrar_error(error)
                programar_ui(lambda: al_error(AuthError(TextosUsuarios.ERROR_INESPERADO)))
            else:
                programar_ui(lambda: al_exito(cuentas))

        self._fabrica_hilo(target=_trabajo, daemon=True).start()


class UsuariosVista:
    """Tabla de cuentas con un único botón que suspende o reactiva la seleccionada."""

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        *,
        on_actualizar: Callable[[], None],
        on_seleccionar: Callable[[], None],
        on_cambiar: Callable[[], None],
    ) -> None:
        self.colores = colores
        raiz = tk.Frame(contenedor, bg=colores["card"])
        raiz.pack(fill="both", expand=True, anchor="nw")
        self.widget_raiz = raiz

        # Los botones se empaquetan primero para que la tabla nunca los oculte.
        pie = tk.Frame(raiz, bg=colores["card"])
        pie.pack(side="bottom", fill="x", pady=(12, 0))
        self.btn_cambiar = self._boton(pie, TextosUsuarios.SUSPENDER, on_cambiar)
        self.btn_cambiar.pack(side="left")
        self.btn_actualizar = self._boton(pie, TextosUsuarios.ACTUALIZAR, on_actualizar)
        self.btn_actualizar.config(bg="#E2E8F0", fg="#334155", activebackground="#CBD5E1",
                                   activeforeground="#1E293B")
        self.btn_actualizar.pack(side="right")
        self.lbl_mensaje = tk.Label(
            pie, text="", bg=colores["card"], fg=colores["muted"],
            font=("Segoe UI", 9), anchor="w", justify="left", wraplength=360,
        )
        self.lbl_mensaje.pack(side="left", fill="x", expand=True, padx=14)

        estilo = ttk.Style(raiz)
        estilo.configure("Usuarios.Treeview", font=("Segoe UI", 10), rowheight=30)
        estilo.configure("Usuarios.Treeview.Heading", font=("Segoe UI", 9, "bold"))
        zona = tk.Frame(raiz, bg=colores["card"])
        zona.pack(fill="both", expand=True)
        self.tabla = ttk.Treeview(
            zona, columns=TextosUsuarios.COLUMNAS, show="headings",
            selectmode="browse", style="Usuarios.Treeview", height=4,
        )
        for columna, ancho in zip(TextosUsuarios.COLUMNAS, (130, 90, 150, 90, 100)):
            self.tabla.heading(columna, text=columna, anchor="w")
            self.tabla.column(columna, width=ancho, minwidth=60, anchor="w")
        barra = ttk.Scrollbar(zona, orient="vertical", command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.tabla.pack(side="left", fill="both", expand=True)
        self.tabla.tag_configure("sin_acceso", foreground=colores["danger"])
        self.tabla.bind("<<TreeviewSelect>>", lambda _e: on_seleccionar())

    def _boton(self, padre: tk.Frame, texto: str, comando: Callable[[], None]) -> tk.Button:
        return tk.Button(
            padre, text=texto, command=comando, width=17, relief="flat", bd=0,
            bg=self.colores["primary"], fg=self.colores["white"],
            activebackground=self.colores["primary_hover"],
            activeforeground=self.colores["white"],
            disabledforeground="#94A3B8",
            padx=14, pady=9, font=("Segoe UI", 10, "bold"), cursor="hand2",
        )

    def mostrar_cuentas(self, cuentas: list[CuentaUsuario]) -> None:
        """Rellena la tabla y conserva la cuenta que estaba seleccionada."""
        anterior = self.usuario_seleccionado()
        self.tabla.delete(*self.tabla.get_children())
        for cuenta in cuentas:
            sin_acceso = not cuenta.activa or cuenta.vencida
            self.tabla.insert(
                "", "end", iid=cuenta.usuario, values=cuenta.como_fila(),
                tags=("sin_acceso",) if sin_acceso else (),
            )
        if anterior and self.tabla.exists(anterior):
            self.tabla.selection_set(anterior)

    def usuario_seleccionado(self) -> str:
        seleccion = self.tabla.selection()
        return str(seleccion[0]) if seleccion else ""

    def configurar_cambio(self, texto: str, habilitado: bool, peligro: bool) -> None:
        color = self.colores["danger"] if peligro else self.colores["success"]
        self.btn_cambiar.config(
            text=texto,
            state=tk.NORMAL if habilitado else tk.DISABLED,
            bg=color if habilitado else "#E2E8F0",
            activebackground=color,
            cursor="hand2" if habilitado else "arrow",
        )

    def habilitar_actualizar(self, habilitado: bool) -> None:
        self.btn_actualizar.config(state=tk.NORMAL if habilitado else tk.DISABLED)

    def mensaje(self) -> str:
        return str(self.lbl_mensaje.cget("text"))

    def mostrar_mensaje(self, texto: str, *, error: bool = False) -> None:
        self.lbl_mensaje.config(
            text=texto, fg=self.colores["danger" if error else "muted"]
        )


class UsuariosControlador(ControladorMenuBase):
    """Coordina la lista de cuentas y sus cambios de estado."""

    key = TextosUsuarios.KEY
    label = TextosUsuarios.LABEL
    description = TextosUsuarios.DESCRIPCION_MENU
    header = TextosUsuarios.HEADER

    def __init__(
        self,
        *,
        modelo: ModeloUsuarios,
        colores: dict[str, str],
        dialogos: Dialogos,
        establecer_estado: Callable[[str], None],
        programar_ui: Callable[[Callable[[], None]], None],
        al_acceso_denegado: Callable[[str], None],
    ) -> None:
        super().__init__(colores)
        self.modelo = modelo
        self.dialogos = dialogos
        self._establecer_estado = establecer_estado
        self._programar_ui = programar_ui
        self._al_acceso_denegado = al_acceso_denegado
        self.cuentas: dict[str, CuentaUsuario] = {}
        self._ocupado = False

    def renderizar(self, contenedor: tk.Frame) -> None:
        self.cuentas = {}
        self.vista = UsuariosVista(
            contenedor,
            self.colores,
            on_actualizar=self.actualizar,
            on_seleccionar=self.revisar_seleccion,
            on_cambiar=self.cambiar_estado,
        )
        self.actualizar()

    def cerrar_sesion(self) -> None:
        """Olvida la sesión y las cuentas; las respuestas pendientes se descartan."""
        self.modelo.sesion = None
        self.vista = None
        self.cuentas = {}

    def actualizar(self) -> None:
        self._consultar(TextosUsuarios.CARGANDO)

    def revisar_seleccion(self) -> None:
        """Ajusta el botón a la cuenta elegida: suspender, reactivar o nada."""
        cuenta = self.cuentas.get(self.vista.usuario_seleccionado())
        suspender = cuenta is None or cuenta.activa
        self.vista.configurar_cambio(
            TextosUsuarios.SUSPENDER if suspender else TextosUsuarios.REACTIVAR,
            habilitado=cuenta is not None and not cuenta.es_propia and not self._ocupado,
            peligro=suspender,
        )
        if self._ocupado or cuenta is None:
            return
        # La tabla avisa de la selección con retraso: no se borra el resultado mostrado.
        if cuenta.es_propia:
            self.vista.mostrar_mensaje(TextosUsuarios.AYUDA_PROPIA)
        elif self.vista.mensaje() == TextosUsuarios.AYUDA_PROPIA:
            self.vista.mostrar_mensaje("")

    def cambiar_estado(self) -> None:
        cuenta = self.cuentas.get(self.vista.usuario_seleccionado())
        if cuenta is None or cuenta.es_propia or self._ocupado:
            return
        if cuenta.activa and not self.dialogos.confirmar_si_no(
            TextosUsuarios.CONFIRMAR_TITULO,
            TextosUsuarios.CONFIRMAR_MENSAJE.format(usuario=cuenta.usuario),
        ):
            return
        nuevo = SUSPENDIDA if cuenta.activa else ACTIVA
        hecho = TextosUsuarios.SUSPENDIDA if cuenta.activa else TextosUsuarios.REACTIVADA
        self._consultar(
            TextosUsuarios.GUARDANDO,
            cambio=(cuenta.usuario, nuevo),
            mensaje_final=hecho.format(usuario=cuenta.usuario),
        )

    def _consultar(
        self,
        mensaje: str,
        *,
        cambio: tuple[str, str] | None = None,
        mensaje_final: str = "",
    ) -> None:
        vista = self.vista
        self._ocupado = True
        vista.habilitar_actualizar(False)
        self.revisar_seleccion()
        vista.mostrar_mensaje(mensaje)

        def _vigente() -> bool:
            # Si se cambió de menú o se cerró sesión, la respuesta ya no aplica.
            return self.vista is vista and self.esta_renderizada()

        def _terminar() -> None:
            self._ocupado = False
            vista.habilitar_actualizar(True)

        def _exito(cuentas: list[CuentaUsuario]) -> None:
            if not _vigente():
                return
            _terminar()
            self.cuentas = {c.usuario: c for c in cuentas}
            vista.mostrar_cuentas(cuentas)
            self.revisar_seleccion()
            total = (
                TextosUsuarios.TOTAL_UNA
                if len(cuentas) == 1
                else TextosUsuarios.TOTAL.format(total=len(cuentas))
            )
            vista.mostrar_mensaje(mensaje_final or total)
            if mensaje_final:
                self._establecer_estado(mensaje_final)

        def _error(error: AuthError) -> None:
            if not _vigente():
                return
            _terminar()
            if isinstance(error, AccesoDenegadoError):
                self._al_acceso_denegado(str(error))
                return
            self.revisar_seleccion()
            vista.mostrar_mensaje(str(error), error=True)

        self.modelo.consultar_async(
            programar_ui=self._programar_ui,
            al_exito=_exito,
            al_error=_error,
            cambio=cambio,
        )
