"""Pantalla de inicio de sesión (Vista + Controlador) bajo el patrón MVC."""

from __future__ import annotations

import threading
import tkinter as tk
from typing import Any, Callable

from componentes import dibujar_logo
from modelo_procesos import (
    AuthError,
    CuentaInhabilitadaError,
    ModeloAutenticacion,
    ModeloProcesos,
    UsuarioSesion,
    registrar_error,
)
from textos import APP_NAME, APP_TAGLINE, TextosLogin


class VistaLogin:
    """Dibuja el formulario de acceso y expone métodos simples de lectura/UI."""

    def __init__(
        self,
        parent: tk.Frame,
        colores: dict[str, str],
        on_login: Callable[[], None],
    ) -> None:
        self.colores = colores
        self.widget_raiz = parent
        self.on_login = on_login
        self._construir(parent)

    def _construir(self, login_view: tk.Frame) -> None:
        colores = self.colores
        # Panel izquierdo (branding)
        left = tk.Frame(login_view, bg=colores["sidebar"], width=460)
        left.pack(side="left", fill="both")
        left.pack_propagate(False)

        brand_wrap = tk.Frame(left, bg=colores["sidebar"])
        brand_wrap.place(relx=0.5, rely=0.5, anchor="center")

        dibujar_logo(brand_wrap, size=150, bg=colores["sidebar"]).pack(pady=(0, 20))

        tk.Label(
            brand_wrap,
            text=APP_NAME,
            bg=colores["sidebar"],
            fg=colores["white"],
            font=("Segoe UI", 34, "bold"),
        ).pack()
        tk.Label(
            brand_wrap,
            text=APP_TAGLINE,
            bg=colores["sidebar"],
            fg="#C9D8E6",
            font=("Segoe UI", 12),
        ).pack(pady=(8, 0))

        tk.Label(
            brand_wrap,
            text=TextosLogin.BRANDING_DESC,
            bg=colores["sidebar"],
            fg="#AFC3D6",
            font=("Segoe UI", 10),
            justify="center",
        ).pack(pady=(28, 0))

        # Panel derecho (formulario)
        right = tk.Frame(login_view, bg=colores["bg"])
        right.pack(side="left", fill="both", expand=True)

        card = tk.Frame(
            right,
            bg=colores["card"],
            bd=0,
            highlightthickness=1,
            highlightbackground=colores["border"],
            padx=34,
            pady=34,
        )
        card.place(relx=0.5, rely=0.5, anchor="center", width=430)

        tk.Label(
            card,
            text=TextosLogin.TITULO,
            bg=colores["card"],
            fg=colores["text"],
            font=("Segoe UI", 24, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text=TextosLogin.SUBTITULO,
            bg=colores["card"],
            fg=colores["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(6, 24))

        self.entry_usuario = self._campo(card, TextosLogin.USUARIO)
        self.entry_contrasena = self._campo(card, TextosLogin.CONTRASENA, show="*")

        self.login_error_var = tk.StringVar(value="")
        tk.Label(
            card,
            textvariable=self.login_error_var,
            bg=colores["card"],
            fg=colores["danger"],
            font=("Segoe UI", 9),
            wraplength=340,
            justify="left",
        ).pack(anchor="w", pady=(4, 10), fill="x")

        self.btn_login = tk.Button(
            card,
            text=TextosLogin.BOTON_INGRESAR,
            command=self.on_login,
            bg=colores["primary"],
            fg=colores["white"],
            activebackground=colores["primary_hover"],
            activeforeground=colores["white"],
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            bd=0,
            padx=16,
            pady=10,
            cursor="hand2",
        )
        self.btn_login.pack(fill="x", pady=(6, 8))
        self.btn_login.bind("<Return>", lambda _e: self.on_login())

        tk.Label(
            card,
            text=TextosLogin.PIE,
            bg=colores["card"],
            fg=colores["muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(12, 0))

        self.entry_usuario.bind("<Return>", lambda _e: self.entry_contrasena.focus_set())
        self.entry_contrasena.bind("<Return>", lambda _e: self.on_login())

    def _campo(self, parent: tk.Frame, etiqueta: str, show: str | None = None) -> tk.Entry:
        colores = self.colores
        tk.Label(
            parent,
            text=etiqueta,
            bg=colores["card"],
            fg=colores["text"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        wrap = tk.Frame(
            parent,
            bg=colores["white"],
            highlightthickness=1,
            highlightbackground=colores["border"],
            bd=0,
        )
        wrap.pack(fill="x", pady=(0, 14))
        entry = tk.Entry(
            wrap,
            font=("Segoe UI", 11),
            relief="flat",
            bd=0,
            bg=colores["white"],
            fg=colores["text"],
            insertbackground=colores["text"],
            show=show or "",
        )
        entry.pack(fill="x", padx=12, pady=10)
        return entry

    # ---- Métodos de interfaz que usa el Controlador ---- #
    def obtener_usuario(self) -> str:
        return self.entry_usuario.get() or ""

    def obtener_contrasena(self) -> str:
        return self.entry_contrasena.get() or ""

    def establecer_error(self, mensaje: str) -> None:
        self.login_error_var.set(mensaje or "")

    def establecer_cargando(self, cargando: bool) -> None:
        self.btn_login.config(
            state=tk.DISABLED if cargando else tk.NORMAL,
            text=TextosLogin.BOTON_VALIDANDO if cargando else TextosLogin.BOTON_INGRESAR,
            disabledforeground=self.colores["white"],
        )

    def limpiar(self) -> None:
        self.establecer_error("")
        self.entry_usuario.delete(0, tk.END)
        self.entry_contrasena.delete(0, tk.END)

    def enfocar_usuario(self) -> None:
        self.entry_usuario.focus_set()


class VistaCarga:
    """Pantalla de espera mientras se comprueba la sesión guardada."""

    def __init__(self, parent: tk.Frame, colores: dict[str, str]) -> None:
        self.widget_raiz = tk.Frame(parent, bg=colores["sidebar"])
        centro = tk.Frame(self.widget_raiz, bg=colores["sidebar"])
        centro.place(relx=0.5, rely=0.5, anchor="center")
        dibujar_logo(centro, size=130, bg=colores["sidebar"]).pack(pady=(0, 20))
        tk.Label(
            centro,
            text=TextosLogin.RESTAURANDO,
            bg=colores["sidebar"],
            fg=colores["white"],
            font=("Segoe UI", 13),
        ).pack()

    def mostrar(self) -> None:
        self.widget_raiz.pack(fill="both", expand=True)

    def ocultar(self) -> None:
        self.widget_raiz.pack_forget()


class ControladorLogin:
    """Coordina la validación del login entre la Vista y el Modelo de auth."""

    def __init__(
        self,
        *,
        modelo_auth: ModeloAutenticacion,
        modelo_procesos: ModeloProcesos,
        obtener_vista: Callable[[], VistaLogin],
        establecer_estado: Callable[[str], None],
        al_autenticar: Callable[[UsuarioSesion], None],
        programar_ui: Callable[[Callable[[], None]], None],
        fabrica_hilo: Callable[..., Any] | None = None,
    ) -> None:
        self.modelo_auth = modelo_auth
        self.modelo_procesos = modelo_procesos
        self._obtener_vista = obtener_vista
        self._establecer_estado = establecer_estado
        self._al_autenticar = al_autenticar
        self._programar_ui = programar_ui
        self._fabrica_hilo = fabrica_hilo if fabrica_hilo is not None else threading.Thread
        self._validando = False

    def intentar_login(self) -> None:
        """Valida en segundo plano para que la ventana no se congele."""
        if self._validando:
            return  # Enter repetido mientras responde el servidor.
        vista = self._obtener_vista()
        usuario = vista.obtener_usuario().strip()
        contrasena = vista.obtener_contrasena()

        self._validar(
            vista,
            lambda: self.modelo_auth.autenticar(usuario, contrasena),
            TextosLogin.VALIDANDO,
        )

    def restaurar_sesion(self, al_terminar: Callable[[], None]) -> None:
        """Entra sin pedir la contraseña con la sesión guardada.

        ``al_terminar`` se llama siempre, haya podido entrar o no.
        """
        self._validar(
            self._obtener_vista(),
            self.modelo_auth.restaurar,
            TextosLogin.RESTAURANDO,
            al_terminar,
        )

    def _validar(
        self,
        vista: VistaLogin,
        obtener_sesion: Callable[[], UsuarioSesion | None],
        estado: str,
        al_terminar: Callable[[], None] = lambda: None,
    ) -> None:
        vista.establecer_error("")
        self._establecer_estado(estado)
        vista.establecer_cargando(True)
        self._validando = True

        def _trabajo() -> None:
            sesion: UsuarioSesion | None = None
            mensaje = ""
            try:
                sesion = obtener_sesion()
            except AuthError as error:
                mensaje = str(error)
            except CuentaInhabilitadaError:
                mensaje = TextosLogin.CUENTA_INHABILITADA
            except Exception as error:
                registrar_error(error)
                mensaje = TextosLogin.ERROR_CONEXION

            def _mostrar() -> None:
                try:
                    self._terminar(vista, sesion, mensaje)
                finally:
                    al_terminar()

            self._programar_ui(_mostrar)

        self._fabrica_hilo(target=_trabajo, daemon=True).start()

    def _terminar(
        self, vista: VistaLogin, sesion: UsuarioSesion | None, mensaje: str
    ) -> None:
        self._validando = False
        vista.establecer_cargando(False)
        if sesion is None:
            vista.establecer_error(mensaje)
            self._establecer_estado(TextosLogin.FALLO)
            return
        self._al_autenticar(sesion)
