"""Menú principal de EduSync: barra lateral de navegación y reglas de acceso.

Contiene únicamente los elementos del menú (botones laterales, indicador de
bloqueo, cabecera y marco contenedor) y su controlador de navegación. El contenido
propio de cada opción vive en su archivo específico:

- ``menu_finalizacion.py``
- ``menu_inicio.py``
- ``menu_docentes.py``
- ``menu_configuracion.py``
- ``menu_perfil.py`` y ``menu_usuarios.py`` (menú propio de superadmin)
"""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable

from componentes import dibujar_logo
from menu_base import ControladorMenuBase, MenuItem
from textos import APP_NAME, TextosConfiguracion, TextosMenuPrincipal


class MenuPrincipalVista:
    """Vista del marco principal: sidebar de menús, cabecera y tarjeta de contenido."""

    def __init__(
        self,
        app_view: tk.Frame,
        colores: dict[str, str],
        *,
        items: list[MenuItem],
        user_var: tk.StringVar,
        status_var: tk.StringVar,
        on_select_menu: Callable[[str], None],
        on_logout: Callable[[], None],
    ) -> None:
        self.colores = colores
        self.user_var = user_var
        self.status_var = status_var
        self.menu_buttons: dict[str, tk.Button] = {}

        # ---------------- Sidebar ---------------- #
        sidebar = tk.Frame(app_view, bg=colores["sidebar"], width=280)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=colores["sidebar"], padx=20, pady=20)
        brand.pack(fill="x")
        logo_row = tk.Frame(brand, bg=colores["sidebar"])
        logo_row.pack(anchor="w")
        dibujar_logo(logo_row, size=52, bg=colores["sidebar"]).pack(side="left")
        txt = tk.Frame(logo_row, bg=colores["sidebar"])
        txt.pack(side="left", padx=(10, 0))
        tk.Label(
            txt,
            text=APP_NAME,
            bg=colores["sidebar"],
            fg=colores["white"],
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w")
        tk.Label(
            txt,
            text=TextosMenuPrincipal.PANEL_PROCESOS,
            bg=colores["sidebar"],
            fg="#AFC3D6",
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        tk.Frame(sidebar, bg="#234B6E", height=1).pack(fill="x", padx=20, pady=(0, 12))

        tk.Label(
            sidebar,
            text=TextosMenuPrincipal.TITULO_MENU,
            bg=colores["sidebar"],
            fg="#8FA9C2",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", padx=20, pady=(4, 8))

        for item in items:
            btn = tk.Button(
                sidebar,
                text=item.label,
                command=lambda k=item.key: on_select_menu(k),
                anchor="w",
                bg=colores["sidebar"],
                fg="#D7E6F3",
                activebackground=colores["sidebar_alt"],
                activeforeground=colores["white"],
                relief="flat",
                bd=0,
                padx=18,
                pady=12,
                font=("Segoe UI", 10, "bold"),
                cursor="hand2",
                justify="left",
                wraplength=220,
            )
            btn.pack(fill="x", padx=12, pady=4)
            self.menu_buttons[item.key] = btn

        side_footer = tk.Frame(sidebar, bg=colores["sidebar"], padx=18, pady=18)
        side_footer.pack(side="bottom", fill="x")
        tk.Label(
            side_footer,
            textvariable=self.user_var,
            bg=colores["sidebar"],
            fg="#D7E6F3",
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(0, 10))
        tk.Button(
            side_footer,
            text=TextosMenuPrincipal.CERRAR_SESION,
            command=on_logout,
            bg="#1A4468",
            fg=colores["white"],
            activebackground="#24557F",
            activeforeground=colores["white"],
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(fill="x")

        # ---------------- Área principal ---------------- #
        main = tk.Frame(app_view, bg=colores["bg"])
        main.pack(side="left", fill="both", expand=True)

        header = tk.Frame(main, bg=colores["bg"], padx=28, pady=14)
        header.pack(fill="x")
        title_box = tk.Frame(header, bg=colores["bg"])
        title_box.pack(side="left", fill="x", expand=True)
        tk.Label(
            title_box,
            text=TextosMenuPrincipal.CENTRO_AUTOMATIZACION,
            bg=colores["bg"],
            fg=colores["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w")
        self.header_title = tk.Label(
            title_box,
            text="",
            bg=colores["bg"],
            fg=colores["text"],
            font=("Segoe UI", 24, "bold"),
        )
        self.header_title.pack(anchor="w", pady=(2, 0))
        self.header_subtitle = tk.Label(
            title_box,
            text="",
            bg=colores["bg"],
            fg=colores["muted"],
            font=("Segoe UI", 10),
        )
        self.header_subtitle.pack(anchor="w", pady=(4, 0))

        badge = tk.Frame(
            header,
            bg=colores["card"],
            highlightthickness=1,
            highlightbackground=colores["border"],
        )
        badge.pack(side="right")
        tk.Label(
            badge,
            text=TextosMenuPrincipal.BADGE,
            bg=colores["card"],
            fg=colores["primary"],
            font=("Segoe UI", 10, "bold"),
            padx=10,
            pady=8,
        ).pack()

        # Se empaqueta antes del contenido para que siempre conserve su altura.
        status = tk.Frame(main, bg="#E9EEF5", padx=28, pady=10)
        status.pack(fill="x", side="bottom")
        tk.Label(
            status,
            textvariable=self.status_var,
            bg="#E9EEF5",
            fg="#475569",
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x")

        content_wrap = tk.Frame(main, bg=colores["bg"], padx=28, pady=0)
        content_wrap.pack(fill="both", expand=True)

        self.content_card = tk.Frame(
            content_wrap,
            bg=colores["card"],
            highlightthickness=1,
            highlightbackground=colores["border"],
            padx=24,
            pady=24,
        )
        self.content_card.pack(fill="both", expand=True)

        self.content_title = tk.Label(
            self.content_card,
            text="",
            bg=colores["card"],
            fg=colores["text"],
            font=("Segoe UI", 16, "bold"),
        )
        self.content_title.pack(anchor="w")

        self.content_desc = tk.Label(
            self.content_card,
            text="",
            bg=colores["card"],
            fg=colores["muted"],
            font=("Segoe UI", 10),
        )
        self.content_desc.pack(anchor="w", pady=(4, 10))

        self.actions_frame = tk.Frame(self.content_card, bg=colores["card"])
        self.actions_frame.pack(fill="both", expand=True, anchor="nw")

    def pintar_lateral(
        self,
        etiquetas: dict[str, str],
        seleccionado: str,
        completa: bool,
    ) -> None:
        """Refleja en los botones del menú cuáles están habilitados o bloqueados."""
        colores = self.colores
        for key, btn in self.menu_buttons.items():
            bloqueado = key not in TextosMenuPrincipal.KEYS_SIN_BLOQUEO and not completa
            activo = key == seleccionado
            etiqueta = etiquetas.get(key, key)
            texto = (
                f"{etiqueta}{TextosMenuPrincipal.SUFIJO_BLOQUEADO}"
                if bloqueado else etiqueta
            )
            bg = colores["sidebar_alt"] if activo else colores["sidebar"]
            fg = colores["white"] if activo else "#D7E6F3"
            if bloqueado and not activo:
                fg = "#8DA2B8"
            btn.config(
                text=texto,
                bg=bg,
                fg=fg,
                activebackground=(
                    colores["sidebar"] if bloqueado else colores["sidebar_alt"]
                ),
                activeforeground=("#8DA2B8" if bloqueado else colores["white"]),
                cursor="arrow" if bloqueado else "hand2",
            )

    def mostrar_menus(self, keys: tuple[str, ...]) -> None:
        """Deja visibles solo los botones laterales indicados, en ese orden."""
        for btn in self.menu_buttons.values():
            btn.pack_forget()
        for key in keys:
            self.menu_buttons[key].pack(fill="x", padx=12, pady=4)

    def mostrar_encabezado(self, header: tuple[str, str, str, str]) -> None:
        self.header_title.config(text=header[0])
        self.header_subtitle.config(text=header[1])
        self.content_title.config(text=header[2])
        self.content_desc.config(text=header[3])

    def limpiar_acciones(self) -> None:
        for w in self.actions_frame.winfo_children():
            w.destroy()

    def set_estado(self, texto: str) -> None:
        self.status_var.set(texto)


class MenuPrincipalControlador:
    """Reglas de navegación entre menús y bloqueo por configuración incompleta."""

    def __init__(
        self,
        *,
        colores: dict[str, str],
        modelo_config: Any,
        selected_menu: tk.StringVar,
        establecer_estado: Callable[[str], None],
        on_menu_renderizado: Callable[[str, ControladorMenuBase], None] | None = None,
    ) -> None:
        self.colores = colores
        self.modelo_config = modelo_config
        self.selected_menu = selected_menu
        self._establecer_estado = establecer_estado
        self._on_menu_renderizado = on_menu_renderizado
        self.vista: MenuPrincipalVista | None = None
        self.menus: dict[str, ControladorMenuBase] = {}
        self.keys_visibles = TextosMenuPrincipal.KEYS_USUARIO

        self.items: list[MenuItem] = [
            # Orden de trabajo del usuario: de arriba hacia abajo.
            MenuItem(TextosMenuPrincipal.KEY_CONFIG, *TextosMenuPrincipal.ITEM_CONFIG),
            MenuItem(TextosMenuPrincipal.KEY_DOCENTES, *TextosMenuPrincipal.ITEM_DOCENTES),
            MenuItem(TextosMenuPrincipal.KEY_FIN, *TextosMenuPrincipal.ITEM_FIN),
            MenuItem(TextosMenuPrincipal.KEY_INICIO, *TextosMenuPrincipal.ITEM_INICIO),
            MenuItem(TextosMenuPrincipal.KEY_PERFIL, *TextosMenuPrincipal.ITEM_PERFIL),
            MenuItem(TextosMenuPrincipal.KEY_USUARIOS, *TextosMenuPrincipal.ITEM_USUARIOS),
        ]

    def set_vista(self, vista: MenuPrincipalVista) -> None:
        self.vista = vista
        self.vista.mostrar_menus(self.keys_visibles)

    def establecer_superadmin(self, es_superadmin: bool) -> None:
        """Cambia todo el menú según el rol (el servidor también exige el permiso)."""
        self.keys_visibles = (
            TextosMenuPrincipal.KEYS_SUPERADMIN
            if es_superadmin
            else TextosMenuPrincipal.KEYS_USUARIO
        )
        if self.vista is not None:
            self.vista.mostrar_menus(self.keys_visibles)

    def registrar(self, controlador: ControladorMenuBase) -> None:
        """Registra el controlador de una sección del menú principal."""
        self.menus[controlador.key] = controlador

    def pendientes_seguros(self) -> list[tuple[str, str]]:
        return self.modelo_config.pendientes_seguros()

    def configuracion_completa(self) -> bool:
        return self.modelo_config.esta_completa_seguro()

    @staticmethod
    def pendientes_texto(pendientes: list[tuple[str, str]]) -> str:
        agrupados: dict[str, list[str]] = {}
        for seccion, campo in pendientes:
            agrupados.setdefault(seccion, []).append(campo)
        return "; ".join(f"{sec}: {', '.join(cams)}" for sec, cams in agrupados.items())

    def pintar_lateral(self, completa: bool | None = None) -> None:
        if self.vista is None:
            return
        if completa is None:
            completa = self.modelo_config.esta_completa_seguro()
        etiquetas = {m.key: m.label for m in self.items}
        self.vista.pintar_lateral(etiquetas, self.selected_menu.get(), completa)

    def esta_en_config_renderizada(self) -> bool:
        if self.selected_menu.get() != TextosMenuPrincipal.KEY_CONFIG:
            return False
        cfg = self.menus.get(TextosMenuPrincipal.KEY_CONFIG)
        return bool(cfg is not None and cfg.esta_renderizada())

    def select_menu(self, key: str) -> None:
        # Cambiar de sección destruiría el formulario y se perdería la imagen.
        cfg = self.menus.get(TextosMenuPrincipal.KEY_CONFIG)
        if cfg is not None and cfg.procesando_firma:  # type: ignore[attr-defined]
            self._establecer_estado(TextosConfiguracion.FIRMA_PROCESANDO_STATUS)
            return
        if key not in self.keys_visibles:
            key = self.keys_visibles[0]
        pendientes = self.modelo_config.pendientes_seguros()
        completa = not pendientes
        if key not in TextosMenuPrincipal.KEYS_SIN_BLOQUEO and not completa:
            self.manejar_menu_bloqueado(pendientes)
            return
        self.selected_menu.set(key)
        self.pintar_lateral(completa=completa)
        self.renderizar_contenido(key)

    def manejar_menu_bloqueado(
        self, pendientes: list[tuple[str, str]] | None = None
    ) -> None:
        cfg = self.menus.get(TextosMenuPrincipal.KEY_CONFIG)
        if pendientes is None:
            pendientes = self.modelo_config.pendientes_seguros()
        completa = not pendientes

        if not completa and not self.esta_en_config_renderizada():
            self.selected_menu.set(TextosMenuPrincipal.KEY_CONFIG)
            self.pintar_lateral(completa=False)
            self.renderizar_contenido(TextosMenuPrincipal.KEY_CONFIG)
            pendientes = self.modelo_config.pendientes_seguros()
        else:
            self.pintar_lateral(completa=completa)

        if pendientes and cfg is not None:
            cfg.mostrar_primer_pendiente(pendientes)  # type: ignore[attr-defined]
            cfg.mostrar_aviso_bloqueo()  # type: ignore[attr-defined]

    def renderizar_contenido(self, key: str) -> None:
        # Protección adicional: ningún refresco interno abre menús bloqueados.
        if key not in self.keys_visibles or (
            key not in TextosMenuPrincipal.KEYS_SIN_BLOQUEO
            and not self.modelo_config.esta_completa_seguro()
        ):
            key = self.keys_visibles[0]
            self.selected_menu.set(key)
            self.pintar_lateral()

        if self.vista is None:
            return

        self.vista.limpiar_acciones()
        controlador = self.menus.get(key)
        if controlador is None:
            key = self.keys_visibles[0]
            self.selected_menu.set(key)
            controlador = self.menus.get(key)
        if controlador is None:
            return

        self.vista.mostrar_encabezado(controlador.header)
        controlador.renderizar(self.vista.actions_frame)
        if self._on_menu_renderizado is not None:
            self._on_menu_renderizado(key, controlador)
        self.vista.set_estado(
            TextosMenuPrincipal.SECCION_ACTIVA.format(seccion=controlador.header[0])
        )
