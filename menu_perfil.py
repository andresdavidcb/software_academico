"""Menú Perfil de usuario (solo superadmin): Vista y Controlador.

Por ahora solo existe el formulario. Las acciones se implementarán en
``guardar_nombre`` y ``solicitar_contrasena`` del controlador.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from componentes import crear_campo_formulario, crear_tarjeta_formulario
from menu_base import ControladorMenuBase
from textos import TextosPerfil


class PerfilVista:
    """Formulario con el nombre de usuario y la solicitud de contraseña."""

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        *,
        usuario: str,
        on_guardar: Callable[[], None],
        on_contrasena: Callable[[], None],
    ) -> None:
        self.colores = colores
        raiz = tk.Frame(contenedor, bg=colores["card"])
        raiz.pack(fill="both", expand=True, anchor="nw")
        self.widget_raiz = raiz

        nombre = crear_tarjeta_formulario(raiz, TextosPerfil.DESC_NOMBRE, colores)
        self.entry_usuario = crear_campo_formulario(
            nombre, TextosPerfil.NOMBRE_USUARIO, colores, valor=usuario
        )
        self.btn_guardar = self._boton(nombre, TextosPerfil.GUARDAR, on_guardar)
        self.btn_guardar.grid(row=2, column=0, sticky="w", pady=(4, 0))

        contrasena = crear_tarjeta_formulario(raiz, TextosPerfil.DESC_CONTRASENA, colores)
        self.btn_contrasena = self._boton(
            contrasena, TextosPerfil.SOLICITAR_CONTRASENA, on_contrasena
        )
        self.btn_contrasena.grid(row=0, column=0, sticky="w")

        self.lbl_mensaje = tk.Label(
            raiz, text="", bg=colores["card"], fg=colores["muted"],
            font=("Segoe UI", 9), anchor="w",
        )
        self.lbl_mensaje.pack(fill="x")

    def _boton(self, padre: tk.Frame, texto: str, comando: Callable[[], None]) -> tk.Button:
        return tk.Button(
            padre, text=texto, command=comando, relief="flat", bd=0,
            bg=self.colores["primary"], fg=self.colores["white"],
            activebackground=self.colores["primary_hover"],
            activeforeground=self.colores["white"],
            padx=14, pady=9, font=("Segoe UI", 10, "bold"), cursor="hand2",
        )

    def leer_usuario(self) -> str:
        return self.entry_usuario.get().strip()

    def mostrar_mensaje(self, texto: str) -> None:
        self.lbl_mensaje.config(text=texto)


class PerfilControlador(ControladorMenuBase):
    """Coordina el formulario del perfil de quien tiene la sesión abierta."""

    key = TextosPerfil.KEY
    label = TextosPerfil.LABEL
    description = TextosPerfil.DESCRIPCION_MENU
    header = TextosPerfil.HEADER

    def __init__(
        self, *, colores: dict[str, str], obtener_usuario: Callable[[], str]
    ) -> None:
        super().__init__(colores)
        self._obtener_usuario = obtener_usuario

    def renderizar(self, contenedor: tk.Frame) -> None:
        self.vista = PerfilVista(
            contenedor,
            self.colores,
            usuario=self._obtener_usuario(),
            on_guardar=self.guardar_nombre,
            on_contrasena=self.solicitar_contrasena,
        )

    def guardar_nombre(self) -> None:
        """Pendiente de implementar: cambiar el nombre de usuario en el servidor."""
        self.vista.mostrar_mensaje(TextosPerfil.PROXIMAMENTE)

    def solicitar_contrasena(self) -> None:
        """Pendiente de implementar: solicitar una nueva contraseña al servidor."""
        self.vista.mostrar_mensaje(TextosPerfil.PROXIMAMENTE)
