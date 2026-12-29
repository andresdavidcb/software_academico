"""Interfaz gráfica profesional de EduSync."""

from __future__ import annotations

import sys
import threading
import tkinter as tk
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

from cargar_docentes import CargadorDocentesSGES
from consolidados_sges import GeneradorConsolidadoFinal
from generar_reporte_simat import GeneradorReportesSimat
from matriculas_masivas import MatriculadorMasivo
from reportar_reprobados import ReportadorReprobados
from simat.auth import AuthError, autenticar_usuario
from simat.configuracion import (
    guardar_configuracion,
    guardar_credenciales_portal,
    obtener_configuracion,
    obtener_credenciales_portal,
    obtener_pendientes_configuracion,
    ruta_carpeta_modelo,
)
from simat.entorno import cargar_env
from simat.estado import formatear_fecha_estado, marcar_proceso_completado, obtener_estado_procesos
from sincronizar_matriculas_sges import SincronizadorMatriculasSGES

APP_NAME = "EduSync"
APP_TAGLINE = "Gestión académica automatizada"
ANCHO = 1100
ALTO = 700
MENSAJE_CONFIRMACION = (
    "Está a punto de reprobar los estudiantes del año lectivo. "
    "Una vez presione Sí, el proceso se hará efectivo y no se podrán deshacer los cambios."
)


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    description: str


MENSAJE_REEJECUCION = "Este proceso ya se realizó, ¿qué desea hacer?"
OPCION_REEMPLAZAR = "Descargar nuevamente y reemplazarlos"
OPCION_CANCELAR = "No deseo ejecutar este proceso"

class DialogoReejecucion(tk.Toplevel):
    """Diálogo modal de advertencia cuando un proceso ya fue completado."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        titulo: str = "Proceso ya realizado",
        mensaje: str = MENSAJE_REEJECUCION,
        texto_aceptar: str = OPCION_REEMPLAZAR,
        texto_cancelar: str = OPCION_CANCELAR,
    ) -> None:
        super().__init__(parent)
        self.resultado = False
        self.title(titulo)
        self.configure(bg="#FFFFFF")
        self.resizable(False, False)
        self.transient(parent)

        contenedor = tk.Frame(self, bg="#FFFFFF", padx=26, pady=22)
        contenedor.pack(fill="both", expand=True)

        encabezado = tk.Frame(contenedor, bg="#FFFFFF")
        encabezado.pack(fill="x")
        tk.Label(
            encabezado,
            text="⚠",
            bg="#FEF3C7",
            fg="#B45309",
            font=("Segoe UI", 18, "bold"),
            width=3,
            pady=6,
        ).pack(side="left", padx=(0, 12))
        tk.Label(
            encabezado,
            text=titulo,
            bg="#FFFFFF",
            fg="#1F2937",
            font=("Segoe UI", 14, "bold"),
        ).pack(side="left", anchor="w")

        tk.Label(
            contenedor,
            text=mensaje,
            bg="#FFFFFF",
            fg="#475569",
            font=("Segoe UI", 10),
            wraplength=400,
            justify="left",
        ).pack(anchor="w", pady=(16, 20))

        botones = tk.Frame(contenedor, bg="#FFFFFF")
        botones.pack(fill="x")
        tk.Button(
            botones,
            text=texto_cancelar,
            command=self._cancelar,
            bg="#E2E8F0",
            fg="#334155",
            activebackground="#CBD5E1",
            activeforeground="#1E293B",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            bd=0,
            padx=14,
            pady=9,
            cursor="hand2",
        ).pack(side="right", padx=(8, 0))
        tk.Button(
            botones,
            text=texto_aceptar,
            command=self._aceptar,
            bg="#D97706",
            fg="#FFFFFF",
            activebackground="#B45309",
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            bd=0,
            padx=14,
            pady=9,
            cursor="hand2",
        ).pack(side="right")

        self.bind("<Escape>", lambda _evento: self._cancelar())
        self.protocol("WM_DELETE_WINDOW", self._cancelar)
        self.update_idletasks()
        ancho = max(460, self.winfo_reqwidth())
        alto = self.winfo_reqheight()
        x = parent.winfo_rootx() + (parent.winfo_width() - ancho) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - alto) // 2
        self.geometry(f"{ancho}x{alto}+{max(0, x)}+{max(0, y)}")
        self.grab_set()
        self.focus_set()
        self.wait_window(self)

    def _aceptar(self) -> None:
        self.resultado = True
        self.destroy()

    def _cancelar(self) -> None:
        self.resultado = False
        self.destroy()


class EduSyncApp(tk.Tk):
    """Aplicación principal con login y navegación por módulos."""

    def __init__(self) -> None:
        super().__init__()
        cargar_env()
        self.title(APP_NAME)
        self.geometry(f"{ANCHO}x{ALTO}")
        self.minsize(980, 640)
        self.configure(bg="#F3F6FB")

        self.colors = {
            "bg": "#F3F6FB",
            "sidebar": "#0F2A43",
            "sidebar_alt": "#163B5D",
            "card": "#FFFFFF",
            "card_soft": "#F8FAFC",
            "primary": "#1E88A8",
            "primary_hover": "#176E89",
            "accent": "#F59E0B",
            "text": "#1F2937",
            "muted": "#64748B",
            "white": "#FFFFFF",
            "danger": "#DC2626",
            "border": "#D9E2EC",
            "success": "#0F9D58",
        }

        self.menu_items = [
            MenuItem(
                "fin",
                "Finalización año escolar",
                "Procesos de cierre y control del año lectivo.",
            ),
            MenuItem(
                "inicio",
                "Inicio de año escolar",
                "Procesos de preparación y sincronización del nuevo año.",
            ),
            MenuItem(
                "docentes",
                "Docentes",
                "Consulta y carga de docentes desde SGES.",
            ),
            MenuItem(
                "config",
                "Configuración",
                "Datos de la institución y credenciales de los portales.",
            ),
        ]
        # (id, título, descripción, comando, habilitado)
        self.menu_actions = {
            "fin": [
                ("reprobados", "Registrar reprobados", "Marca en SIMAT los estudiantes reprobados según el consolidado.", self._confirmar_reprobados, True),
                ("consolidado_final", "Generar consolidado final", "Descarga el consolidado final desde SGES en la carpeta consolidados.", self._generar_consolidado_final, True),
                ("eficiencia_interna", "Generar cuadro de eficiencia interna", "Módulo en preparación. Próximamente disponible.", self._proximamente, False),
            ],
            "inicio": [
                ("matriculas_masivas", "Matrículas masivas", "Matrículas masivas por sede y grado en SIMAT.", self._ejecutar_matriculas_masivas, True),
                ("reportes_simat", "Generar reportes SIMAT", "Genera, descarga y procesa el reporte de matrículas desde SIMAT.", self._generar_reportes_simat, True),
                ("sincronizacion_sges", "Sincronización matrículas SGES", "Conecta con SGES y valida/configura el año escolar para sincronización.", self._sincronizar_matriculas_sges, True),
            ],
        }
        self.selected_menu = tk.StringVar(value="config")
        self.status_var = tk.StringVar(value="Listo para iniciar sesión.")
        self.user_var = tk.StringVar(value="")
        self.user_name = ""
        self.action_buttons: list[tk.Button] = []
        self.process_states: dict[str, dict[str, object]] = {}

        self._build_ui()
        self.show_login()

    # ----------------------------- UI base ----------------------------- #
    def _build_ui(self) -> None:
        self.container = tk.Frame(self, bg=self.colors["bg"])
        self.container.pack(fill="both", expand=True)

        self.login_view = tk.Frame(self.container, bg=self.colors["bg"])
        self.app_view = tk.Frame(self.container, bg=self.colors["bg"])

        self._build_login_view()
        self._build_app_view()

    def _build_login_view(self) -> None:
        # Panel izquierdo (branding)
        left = tk.Frame(self.login_view, bg=self.colors["sidebar"], width=460)
        left.pack(side="left", fill="both")
        left.pack_propagate(False)

        brand_wrap = tk.Frame(left, bg=self.colors["sidebar"])
        brand_wrap.place(relx=0.5, rely=0.5, anchor="center")

        self._draw_logo(brand_wrap, size=150, bg=self.colors["sidebar"]).pack(pady=(0, 20))

        tk.Label(
            brand_wrap,
            text=APP_NAME,
            bg=self.colors["sidebar"],
            fg=self.colors["white"],
            font=("Segoe UI", 34, "bold"),
        ).pack()
        tk.Label(
            brand_wrap,
            text=APP_TAGLINE,
            bg=self.colors["sidebar"],
            fg="#C9D8E6",
            font=("Segoe UI", 12),
        ).pack(pady=(8, 0))

        tk.Label(
            brand_wrap,
            text="Automatiza procesos SIMAT y SGES\ncon una experiencia clara y segura.",
            bg=self.colors["sidebar"],
            fg="#AFC3D6",
            font=("Segoe UI", 10),
            justify="center",
        ).pack(pady=(28, 0))

        # Panel derecho (formulario)
        right = tk.Frame(self.login_view, bg=self.colors["bg"])
        right.pack(side="left", fill="both", expand=True)

        card = tk.Frame(
            right,
            bg=self.colors["card"],
            bd=0,
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            padx=34,
            pady=34,
        )
        card.place(relx=0.5, rely=0.5, anchor="center", width=430)

        tk.Label(
            card,
            text="Iniciar sesión",
            bg=self.colors["card"],
            fg=self.colors["text"],
            font=("Segoe UI", 24, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text="Ingresa tus credenciales para continuar.",
            bg=self.colors["card"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(6, 24))

        self._labeled_entry(card, "Usuario", "usuario")
        self._labeled_entry(card, "Contraseña", "contrasena", show="*")

        self.login_error_var = tk.StringVar(value="")
        tk.Label(
            card,
            textvariable=self.login_error_var,
            bg=self.colors["card"],
            fg=self.colors["danger"],
            font=("Segoe UI", 9),
            wraplength=340,
            justify="left",
        ).pack(anchor="w", pady=(4, 10), fill="x")

        self.btn_login = tk.Button(
            card,
            text="Ingresar",
            command=self._login,
            bg=self.colors["primary"],
            fg=self.colors["white"],
            activebackground=self.colors["primary_hover"],
            activeforeground=self.colors["white"],
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            bd=0,
            padx=16,
            pady=10,
            cursor="hand2",
        )
        self.btn_login.pack(fill="x", pady=(6, 8))
        self.btn_login.bind("<Return>", lambda _e: self._login())

        tk.Label(
            card,
            text="Acceso local de la aplicación EduSync.",
            bg=self.colors["card"],
            fg=self.colors["muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(12, 0))

        # Permitir Enter en campos
        self.entry_usuario.bind("<Return>", lambda _e: self.entry_contrasena.focus_set())
        self.entry_contrasena.bind("<Return>", lambda _e: self._login())

    def _labeled_entry(self, parent: tk.Frame, label: str, key: str, show: str | None = None) -> None:
        tk.Label(
            parent,
            text=label,
            bg=self.colors["card"],
            fg=self.colors["text"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        wrap = tk.Frame(
            parent,
            bg=self.colors["white"],
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            bd=0,
        )
        wrap.pack(fill="x", pady=(0, 14))
        entry = tk.Entry(
            wrap,
            font=("Segoe UI", 11),
            relief="flat",
            bd=0,
            bg=self.colors["white"],
            fg=self.colors["text"],
            insertbackground=self.colors["text"],
            show=show or "",
        )
        entry.pack(fill="x", padx=12, pady=10)
        if key == "usuario":
            self.entry_usuario = entry
        else:
            self.entry_contrasena = entry

    def _build_app_view(self) -> None:
        # Sidebar
        sidebar = tk.Frame(self.app_view, bg=self.colors["sidebar"], width=280)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        brand = tk.Frame(sidebar, bg=self.colors["sidebar"], padx=20, pady=20)
        brand.pack(fill="x")
        logo_row = tk.Frame(brand, bg=self.colors["sidebar"])
        logo_row.pack(anchor="w")
        self._draw_logo(logo_row, size=52, bg=self.colors["sidebar"]).pack(side="left")
        txt = tk.Frame(logo_row, bg=self.colors["sidebar"])
        txt.pack(side="left", padx=(10, 0))
        tk.Label(
            txt, text=APP_NAME, bg=self.colors["sidebar"], fg=self.colors["white"],
            font=("Segoe UI", 18, "bold")
        ).pack(anchor="w")
        tk.Label(
            txt, text="Panel de procesos", bg=self.colors["sidebar"], fg="#AFC3D6",
            font=("Segoe UI", 9)
        ).pack(anchor="w")

        tk.Frame(sidebar, bg="#234B6E", height=1).pack(fill="x", padx=20, pady=(0, 12))

        tk.Label(
            sidebar,
            text="MENÚ PRINCIPAL",
            bg=self.colors["sidebar"],
            fg="#8FA9C2",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", padx=20, pady=(4, 8))

        self.menu_buttons: dict[str, tk.Button] = {}
        for item in self.menu_items:
            btn = tk.Button(
                sidebar,
                text=item.label,
                command=lambda k=item.key: self.select_menu(k),
                anchor="w",
                bg=self.colors["sidebar"],
                fg="#D7E6F3",
                activebackground=self.colors["sidebar_alt"],
                activeforeground=self.colors["white"],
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

        self.menu_hint_var = tk.StringVar(value="")
        self.menu_hint_label = tk.Label(
            sidebar,
            textvariable=self.menu_hint_var,
            bg=self.colors["sidebar"],
            fg="#FCD34D",
            font=("Segoe UI", 8),
            justify="left",
            anchor="w",
            wraplength=235,
        )
        self.menu_hint_label.pack(fill="x", padx=20, pady=(8, 4))

        # Footer sidebar
        side_footer = tk.Frame(sidebar, bg=self.colors["sidebar"], padx=18, pady=18)
        side_footer.pack(side="bottom", fill="x")
        tk.Label(
            side_footer,
            textvariable=self.user_var,
            bg=self.colors["sidebar"],
            fg="#D7E6F3",
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(0, 10))
        tk.Button(
            side_footer,
            text="Cerrar sesión",
            command=self.logout,
            bg="#1A4468",
            fg=self.colors["white"],
            activebackground="#24557F",
            activeforeground=self.colors["white"],
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(fill="x")

        # Main area
        main = tk.Frame(self.app_view, bg=self.colors["bg"])
        main.pack(side="left", fill="both", expand=True)

        header = tk.Frame(main, bg=self.colors["bg"], padx=28, pady=22)
        header.pack(fill="x")
        title_box = tk.Frame(header, bg=self.colors["bg"])
        title_box.pack(side="left", fill="x", expand=True)
        tk.Label(
            title_box,
            text="Centro de automatización académica",
            bg=self.colors["bg"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w")
        self.header_title = tk.Label(
            title_box,
            text="",
            bg=self.colors["bg"],
            fg=self.colors["text"],
            font=("Segoe UI", 24, "bold"),
        )
        self.header_title.pack(anchor="w", pady=(2, 0))
        self.header_subtitle = tk.Label(
            title_box,
            text="",
            bg=self.colors["bg"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10),
        )
        self.header_subtitle.pack(anchor="w", pady=(4, 0))

        badge = tk.Frame(header, bg=self.colors["card"], highlightthickness=1, highlightbackground=self.colors["border"])
        badge.pack(side="right")
        tk.Label(
            badge, text="  EduSync  ", bg=self.colors["card"], fg=self.colors["primary"],
            font=("Segoe UI", 10, "bold"), padx=10, pady=8
        ).pack()

        # Content card
        content_wrap = tk.Frame(main, bg=self.colors["bg"], padx=28, pady=0)
        content_wrap.pack(fill="both", expand=True)

        self.content_card = tk.Frame(
            content_wrap,
            bg=self.colors["card"],
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            padx=24,
            pady=24,
        )
        self.content_card.pack(fill="both", expand=True)

        self.content_title = tk.Label(
            self.content_card,
            text="",
            bg=self.colors["card"],
            fg=self.colors["text"],
            font=("Segoe UI", 16, "bold"),
        )
        self.content_title.pack(anchor="w")

        self.content_desc = tk.Label(
            self.content_card,
            text="",
            bg=self.colors["card"],
            fg=self.colors["muted"],
            font=("Segoe UI", 10),
        )
        self.content_desc.pack(anchor="w", pady=(4, 18))

        self.actions_frame = tk.Frame(self.content_card, bg=self.colors["card"])
        self.actions_frame.pack(fill="both", expand=True, anchor="nw")

        # Status bar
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

    def _draw_logo(self, parent: tk.Frame, size: int = 120, bg: str = "#FFFFFF") -> tk.Canvas:
        c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        pad = int(size * 0.08)
        # Círculo exterior
        c.create_oval(pad, pad, size - pad, size - pad, fill="#1E88A8", outline="")
        c.create_oval(int(size*0.18), int(size*0.18), int(size*0.82), int(size*0.82), fill="#0F2A43", outline="")
        # Libro / sync estilizado
        mid = size // 2
        c.create_arc(int(size*0.28), int(size*0.30), int(size*0.72), int(size*0.74),
                     start=30, extent=220, style="arc", outline="#7DD3FC", width=max(2, size//30))
        c.create_arc(int(size*0.28), int(size*0.30), int(size*0.72), int(size*0.74),
                     start=250, extent=80, style="arc", outline="#F59E0B", width=max(2, size//30))
        # Flechas de sync
        c.create_polygon(int(size*0.68), int(size*0.33), int(size*0.76), int(size*0.40), int(size*0.64), int(size*0.42),
                         fill="#7DD3FC", outline="")
        c.create_polygon(int(size*0.32), int(size*0.67), int(size*0.24), int(size*0.60), int(size*0.36), int(size*0.58),
                         fill="#F59E0B", outline="")
        # Nodo central
        r = max(3, size // 16)
        c.create_oval(mid-r, mid-r, mid+r, mid+r, fill="#FFFFFF", outline="")
        return c

    # ----------------------------- Navegación ----------------------------- #
    def show_login(self) -> None:
        self.app_view.pack_forget()
        self.login_view.pack(fill="both", expand=True)
        self.status_var.set("Listo para iniciar sesión.")
        self.login_error_var.set("")
        self.entry_usuario.delete(0, tk.END)
        self.entry_contrasena.delete(0, tk.END)
        self.after(100, lambda: self.entry_usuario.focus_set())

    def show_app(self) -> None:
        self.login_view.pack_forget()
        self.app_view.pack(fill="both", expand=True)
        inicial = "config" if not self._configuracion_completa_segura() else "fin"
        self.select_menu(inicial)

    # ------------------- Bloqueo de menús por configuración ------------------- #
    def _pendientes_config_segura(self) -> list[tuple[str, str]]:
        try:
            return obtener_pendientes_configuracion()
        except Exception:
            return [("Configuración", "No se pudo leer la configuración local")]

    def _configuracion_completa_segura(self) -> bool:
        return not self._pendientes_config_segura()

    @staticmethod
    def _pendientes_config_texto(pendientes: list[tuple[str, str]]) -> str:
        agrupados: dict[str, list[str]] = {}
        for seccion, campo in pendientes:
            agrupados.setdefault(seccion, []).append(campo)
        return "; ".join(f"{sec}: {', '.join(cams)}" for sec, cams in agrupados.items())

    def _pintar_menu_lateral(self, completa: bool | None = None) -> None:
        buttons = self.__dict__.get("menu_buttons") or {}
        items = {m.key: m.label for m in (self.__dict__.get("menu_items") or [])}
        sel_var = self.__dict__.get("selected_menu")
        seleccionado = sel_var.get() if sel_var is not None else ""
        if completa is None:
            completa = self._configuracion_completa_segura()
        for k, btn in buttons.items():
            bloqueado = k != "config" and not completa
            activo = k == seleccionado
            etiqueta = items.get(k, k)
            texto = f"{etiqueta} (bloqueado)" if bloqueado else etiqueta
            bg = self.colors["sidebar_alt"] if activo else self.colors["sidebar"]
            fg = self.colors["white"] if activo else "#D7E6F3"
            if bloqueado and not activo:
                fg = "#8DA2B8"
            btn.config(
                text=texto,
                bg=bg,
                fg=fg,
                activebackground=(
                    self.colors["sidebar"] if bloqueado else self.colors["sidebar_alt"]
                ),
                activeforeground=(
                    "#8DA2B8" if bloqueado else self.colors["white"]
                ),
                cursor="arrow" if bloqueado else "hand2",
            )
        hint = self.__dict__.get("menu_hint_var")
        if hint is not None:
            if completa:
                hint.set("")
            else:
                hint.set(
                    "Menús bloqueados: completa y guarda Configuración para habilitarlos."
                )

    def _esta_en_config_renderizada(self) -> bool:
        btn = self.__dict__.get("btn_guardar_config")
        if self.selected_menu.get() != "config" or btn is None:
            return False
        try:
            return bool(btn.winfo_exists())
        except Exception:
            return False

    def _manejar_menu_bloqueado(
        self, pendientes: list[tuple[str, str]] | None = None
    ) -> None:
        if pendientes is None:
            pendientes = self._pendientes_config_segura()
        completa = not pendientes
        if not completa and not self._esta_en_config_renderizada():
            self.selected_menu.set("config")
            self._pintar_menu_lateral(completa=False)
            self._render_menu_content("config")
            pendientes = self._pendientes_config_segura()
        else:
            self._pintar_menu_lateral(completa=completa)
            self._actualizar_aviso_configuracion(pendientes)

        if pendientes:
            mostrar_tab = self.__dict__.get("_config_mostrar_pestana")
            if mostrar_tab is not None:
                try:
                    mostrar_tab(pendientes[0][0])
                except Exception:
                    pass
            self.status_var.set(
                "Completa y guarda Configuración para habilitar los demás menús."
            )
            self._mostrar_mensaje_config(
                "Debes completar Configuración antes de entrar a otros menús.",
                "warning",
                ms=5000,
            )

    def select_menu(self, key: str) -> None:
        pendientes = self._pendientes_config_segura()
        completa = not pendientes
        if key != "config" and not completa:
            self._manejar_menu_bloqueado(pendientes)
            return
        self.selected_menu.set(key)
        self._pintar_menu_lateral(completa=completa)
        self._render_menu_content(key)

    def _render_menu_content(self, key: str) -> None:
        # Protección adicional: ningún refresco interno abre menús bloqueados.
        if key != "config" and not self._configuracion_completa_segura():
            key = "config"
            self.selected_menu.set("config")
            self._pintar_menu_lateral()
        for w in self.actions_frame.winfo_children():
            w.destroy()
        self.action_buttons = []

        if key == "fin":
            self.header_title.config(text="Finalización año escolar")
            self.header_subtitle.config(text="Cierre académico y control de resultados del periodo.")
            self.content_title.config(text="Procesos de finalización")
            self.content_desc.config(text="Selecciona una acción para ejecutar el proceso correspondiente.")
        elif key == "inicio":
            self.header_title.config(text="Inicio de año escolar")
            self.header_subtitle.config(text="Preparación operativa y sincronización para el nuevo año lectivo.")
            self.content_title.config(text="Procesos de inicio")
            self.content_desc.config(text="Ejecuta matrículas, reportes y sincronización con las plataformas integradas.")
        elif key == "docentes":
            self.header_title.config(text="Docentes")
            self.header_subtitle.config(text="Carga información de docentes desde SGES.")
            self.content_title.config(text="Docentes")
            self.content_desc.config(text="Selecciona una pestaña y ejecuta la acción disponible.")
            self._render_docentes()
            self.status_var.set(f"Sección activa: {self.header_title.cget('text')}")
            return
        else:
            self.header_title.config(text="Configuración")
            self.header_subtitle.config(text="Administra los datos locales de la institución y los accesos a portales.")
            self.content_title.config(text="Configuración de la institución")
            self.content_desc.config(text="Completa los campos y pulsa Guardar para habilitar los demás menús.")

            self._render_configuracion()
            self.status_var.set(f"Sección activa: {self.header_title.cget('text')}")
            return

        actions = self.menu_actions.get(key, [])

        grid = tk.Frame(self.actions_frame, bg=self.colors["card"])
        grid.pack(fill="both", expand=True, anchor="nw")

        for i, action in enumerate(actions):
            proceso_id, titulo, desc, cmd, enabled = action
            estado = self.process_states.get(proceso_id, {}) if enabled else {}
            completado = bool(estado.get("completado"))
            fecha = formatear_fecha_estado(str(estado.get("ultima_ejecucion") or ""))

            card_bg = "#ECFDF5" if completado else self.colors["card_soft"]
            border = self.colors["success"] if completado else self.colors["border"]

            card = tk.Frame(
                grid,
                bg=card_bg,
                highlightthickness=2 if completado else 1,
                highlightbackground=border,
                padx=18,
                pady=18,
            )
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=10, pady=10)
            grid.grid_columnconfigure(0, weight=1, uniform="cards")
            grid.grid_columnconfigure(1, weight=1, uniform="cards")

            title_row = tk.Frame(card, bg=card_bg)
            title_row.pack(fill="x")
            tk.Label(
                title_row, text=titulo, bg=card_bg, fg=self.colors["text"],
                font=("Segoe UI", 13, "bold"), anchor="w", justify="left", wraplength=300,
            ).pack(side="left", anchor="w", fill="x", expand=True)

            if completado:
                tk.Label(
                    title_row,
                    text="✓ Realizado",
                    bg="#D1FAE5",
                    fg="#047857",
                    font=("Segoe UI", 9, "bold"),
                    padx=10,
                    pady=4,
                ).pack(side="right", anchor="ne")

            tk.Label(
                card, text=desc, bg=card_bg, fg=self.colors["muted"],
                font=("Segoe UI", 9), anchor="w", justify="left", wraplength=360,
            ).pack(anchor="w", pady=(8, 10), fill="x")

            if completado and fecha:
                tk.Label(
                    card,
                    text=f"Última ejecución: {fecha}",
                    bg=card_bg,
                    fg="#065F46",
                    font=("Segoe UI", 8, "italic"),
                    anchor="w",
                ).pack(anchor="w", pady=(0, 10))

            btn_text = "Próximamente"
            if enabled:
                btn_text = "Ejecutar de nuevo" if completado else "Ejecutar"
            btn = tk.Button(
                card,
                text=btn_text,
                command=cmd,
                bg=("#059669" if completado else self.colors["primary"]) if enabled else "#CBD5E1",
                fg=self.colors["white"] if enabled else "#475569",
                activebackground=("#047857" if completado else self.colors["primary_hover"]) if enabled else "#CBD5E1",
                activeforeground=self.colors["white"] if enabled else "#475569",
                relief="flat",
                bd=0,
                padx=14,
                pady=9,
                font=("Segoe UI", 10, "bold"),
                cursor="hand2" if enabled else "arrow",
                state=tk.NORMAL if enabled else tk.DISABLED,
            )
            btn.pack(anchor="w")
            self.action_buttons.append(btn)

        self.status_var.set(f"Sección activa: {self.header_title.cget('text')}")

    # ----------------------------- Login ----------------------------- #
    def _login(self) -> None:
        usuario = (self.entry_usuario.get() or "").strip()
        contrasena = self.entry_contrasena.get() or ""

        self.login_error_var.set("")
        self.status_var.set("Validando credenciales...")
        self.btn_login.config(state=tk.DISABLED)
        self.update_idletasks()
        try:
            usuario_db = autenticar_usuario(usuario, contrasena)
        except AuthError as error:
            self.login_error_var.set(str(error))
            self.status_var.set("Inicio de sesión fallido.")
            return
        except Exception:
            self.login_error_var.set(
                "No se pudo iniciar sesión. Verifica la conexión e intenta de nuevo."
            )
            self.status_var.set("Inicio de sesión fallido.")
            return
        finally:
            try:
                self.btn_login.config(state=tk.NORMAL)
            except Exception:
                pass

        if str(usuario_db.estado).strip().lower() not in {"active", "activo"}:
            self.login_error_var.set("Tu cuenta está inhabilitada. Contacta al administrador.")
            self.status_var.set("Inicio de sesión fallido.")
            return

        self.user_name = usuario_db.username
        rol = f" ({usuario_db.rol})" if usuario_db.rol else ""
        self.user_var.set(f"Sesión iniciada\n{self.user_name}{rol}")
        self.status_var.set(f"Bienvenido, {self.user_name}.")
        try:
            self.process_states = obtener_estado_procesos(self.user_name)
        except Exception:
            self.process_states = {}
        self.show_app()

    def logout(self) -> None:
        if self._acciones_en_ejecucion():
            messagebox.showwarning(
                "Proceso en ejecución",
                "Espera a que finalice el proceso actual antes de cerrar sesión.",
            )
            return
        self.user_name = ""
        self.user_var.set("")
        self.process_states = {}
        self.selected_menu.set("config")
        self.show_login()

    # ----------------------------- Acciones ----------------------------- #
    def _proceso_ya_realizado(self, proceso_id: str) -> bool:
        estados = self.__dict__.get("process_states") or {}
        return bool((estados.get(proceso_id) or {}).get("completado"))

    def _confirmar_reejecucion(
        self,
        proceso_id: str,
        *,
        texto_aceptar: str = "Ejecutar de nuevo",
    ) -> bool:
        """Muestra la advertencia si el proceso ya se realizó.

        Devuelve True si puede continuar, False si el usuario canceló.
        """
        if not self._proceso_ya_realizado(proceso_id):
            return True
        dialogo = DialogoReejecucion(
            self,
            mensaje=MENSAJE_REEJECUCION,
            texto_aceptar=texto_aceptar,
            texto_cancelar=OPCION_CANCELAR,
        )
        return bool(dialogo.resultado)

    def _confirmar_reprobados(self) -> None:
        if not self._confirmar_reejecucion("reprobados"):
            return
        confirmado = messagebox.askyesno(
            "Confirmar acción",
            MENSAJE_CONFIRMACION,
            icon=messagebox.WARNING,
            default=messagebox.NO,
        )
        if confirmado:
            self._iniciar_proceso(
                ReportadorReprobados(),
                "Registrando reprobados en SIMAT...",
                proceso_id="reprobados",
            )

    def _ejecutar_matriculas_masivas(self) -> None:
        if not self._confirmar_reejecucion("matriculas_masivas"):
            return
        self._iniciar_proceso(
            MatriculadorMasivo(),
            "Ejecutando matrículas masivas en SIMAT...",
            proceso_id="matriculas_masivas",
        )

    def _generar_reportes_simat(self) -> None:
        if not self._confirmar_reejecucion("reportes_simat"):
            return
        self._iniciar_proceso(
            GeneradorReportesSimat(),
            "Generando reportes SIMAT...",
            proceso_id="reportes_simat",
        )

    def _sincronizar_matriculas_sges(self) -> None:
        if not self._confirmar_reejecucion("sincronizacion_sges"):
            return
        self._iniciar_proceso(
            SincronizadorMatriculasSGES(),
            "Sincronizando matrículas con SGES...",
            proceso_id="sincronizacion_sges",
        )

    def _generar_consolidado_final(self) -> None:
        if not self._confirmar_reejecucion(
            "consolidado_final", texto_aceptar=OPCION_REEMPLAZAR
        ):
            return
        limpiar_antes = self._proceso_ya_realizado("consolidado_final")
        self._iniciar_proceso(
            GeneradorConsolidadoFinal(limpiar_antes=limpiar_antes),
            "Generando consolidado final desde SGES...",
            proceso_id="consolidado_final",
        )

    def _proximamente(self) -> None:
        messagebox.showinfo(
            "Próximamente",
            "El módulo 'Generar cuadro de eficiencia interna' estará disponible en una próxima fase.",
        )

    # ----------------------------- Configuración ----------------------------- #
    def _render_configuracion(self) -> None:
        self.action_buttons = []
        # Cargar valores actuales desde la base de datos local.
        try:
            config = obtener_configuracion()
        except Exception:
            config = None
        try:
            cred_sges = obtener_credenciales_portal("SGES")
        except Exception:
            cred_sges = None
        try:
            cred_simat = obtener_credenciales_portal("SIMAT")
        except Exception:
            cred_simat = None
        try:
            cred_humano = obtener_credenciales_portal("HUMANO")
        except Exception:
            cred_humano = None

        outer = tk.Frame(self.actions_frame, bg=self.colors["card"])
        outer.pack(fill="both", expand=True, anchor="nw")

        def campo(parent, etiqueta, valor="", show=None, fila=0, columna=0, ancho=38):
            tk.Label(
                parent,
                text=etiqueta,
                bg=self.colors["card_soft"],
                fg=self.colors["text"],
                font=("Segoe UI", 9, "bold"),
            ).grid(row=fila * 2, column=columna, sticky="w", padx=(0, 16), pady=(0, 4))
            entrada = tk.Entry(
                parent,
                font=("Segoe UI", 10),
                relief="flat",
                bd=0,
                bg=self.colors["white"],
                fg=self.colors["text"],
                insertbackground=self.colors["text"],
                highlightthickness=1,
                highlightbackground=self.colors["border"],
                show=show or "",
                width=ancho,
            )
            entrada.grid(row=fila * 2 + 1, column=columna, sticky="ew", padx=(0, 16), pady=(0, 10))
            if valor:
                entrada.insert(0, valor)
            return entrada

        def crear_pestana(nombre, descripcion):
            cont = tk.Frame(area, bg=self.colors["card"])
            cont._descripcion = descripcion
            paneles[nombre] = cont
            return cont

        def crear_formulario(parent):
            marco = tk.Frame(
                parent,
                bg=self.colors["card_soft"],
                highlightthickness=1,
                highlightbackground=self.colors["border"],
                padx=18,
                pady=16,
            )
            marco.pack(fill="x", pady=(0, 12))
            desc = tk.Label(
                marco,
                text=getattr(parent, "_descripcion", ""),
                bg=self.colors["card_soft"],
                fg=self.colors["muted"],
                font=("Segoe UI", 9),
                justify="left",
            )
            desc.pack(anchor="w", pady=(0, 10))
            cuerpo = tk.Frame(marco, bg=self.colors["card_soft"])
            cuerpo.pack(fill="x")
            return cuerpo

        # Aviso fijo de campos obligatorios pendientes (no es mensaje temporal).
        self._config_aviso_label = tk.Label(
            outer,
            text="",
            bg="#FEF3C7",
            fg="#92400E",
            font=("Segoe UI", 9, "bold"),
            justify="left",
            anchor="w",
            wraplength=640,
            padx=12,
            pady=8,
        )
        self._config_aviso_visible = False

        # Barra de pestañas
        barra = tk.Frame(outer, bg=self.colors["card"])
        barra.pack(fill="x", pady=(0, 10))
        self._config_barra_pestana = barra
        paneles: dict[str, tk.Frame] = {}
        botones_pestana: dict[str, tk.Button] = {}

        def mostrar_pestana(nombre: str) -> None:
            for n, frame in paneles.items():
                frame.pack_forget()
                activo = n == nombre
                botones_pestana[n].configure(
                    bg=self.colors["primary"] if activo else self.colors["card_soft"],
                    fg=self.colors["white"] if activo else self.colors["text"],
                )
            paneles[nombre].pack(fill="both", expand=True)

        for nombre in ("Datos institucionales", "SIMAT", "SGES", "Humano en línea"):
            btn = tk.Button(
                barra,
                text=nombre,
                command=lambda n=nombre: mostrar_pestana(n),
                relief="flat",
                bd=0,
                padx=14,
                pady=8,
                font=("Segoe UI", 9, "bold"),
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 8))
            botones_pestana[nombre] = btn

        # Acciones (abajo, siempre visible): se empaqueta antes del área
        # para que el botón Guardar nunca quede oculto.
        acciones = tk.Frame(outer, bg=self.colors["card"])
        acciones.pack(fill="x", side="bottom", pady=(10, 0))

        self.btn_guardar_config = tk.Button(
            acciones,
            text="Guardar",
            command=self._guardar_configuracion,
            bg=self.colors["primary"],
            fg=self.colors["white"],
            activebackground=self.colors["primary_hover"],
            activeforeground=self.colors["white"],
            relief="flat",
            bd=0,
            padx=16,
            pady=10,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self.btn_guardar_config.pack(side="left")
        self.action_buttons.append(self.btn_guardar_config)

        self.config_msg_var = tk.StringVar(value="")
        self.config_msg_label = tk.Label(
            acciones,
            textvariable=self.config_msg_var,
            bg=self.colors["card"],
            fg=self.colors["success"],
            font=("Segoe UI", 9, "bold"),
            justify="left",
            wraplength=420,
        )
        self.config_msg_label.pack(side="left", padx=(14, 0))

        area = tk.Frame(outer, bg=self.colors["card"])
        area.pack(fill="both", expand=True)

        # --- Datos institucionales ---
        tab_inst = crear_pestana(
            "Datos institucionales",
            "Completa los datos de la institución.",
        )
        f_inst = crear_formulario(tab_inst)
        f_inst.grid_columnconfigure(0, weight=1)
        f_inst.grid_columnconfigure(1, weight=1)
        self.cfg_nombre_institucion = campo(
            f_inst, "Nombre de la institución", valor=(config.nombre if config else "") or "", fila=0, columna=0, ancho=50
        )
        self.cfg_documento_institucion = campo(
            f_inst,
            "Documento de identificación",
            valor=(config.documento_identificacion if config else "") or "",
            fila=0,
            columna=1,
        )
        self.cfg_nombre_rector = campo(
            f_inst,
            "Nombre del rector",
            valor=(config.nombre_rector if config else "") or "",
            fila=1,
            columna=0,
            ancho=50,
        )

        # Firma digital (archivo de imagen)
        tk.Label(
            f_inst,
            text="Firma digital",
            bg=self.colors["card_soft"],
            fg=self.colors["text"],
            font=("Segoe UI", 9, "bold"),
        ).grid(row=2, column=1, sticky="w", padx=(0, 16), pady=(0, 4))
        marco_firma = tk.Frame(f_inst, bg=self.colors["card_soft"])
        marco_firma.grid(row=3, column=1, sticky="nw", padx=(0, 16), pady=(0, 10))
        self._firma_digital_ruta = (config.firma_digital if config else "") or ""
        self._firma_digital_preview = None
        self.cfg_firma_digital_var = tk.StringVar(value=self._ruta_firma_visible(self._firma_digital_ruta))
        tk.Button(
            marco_firma,
            text="Seleccionar imagen",
            command=self._seleccionar_firma_digital,
            bg=self.colors["card"],
            fg=self.colors["text"],
            activebackground=self.colors["card_soft"],
            activeforeground=self.colors["text"],
            font=("Segoe UI", 9),
            relief="flat",
            bd=0,
            padx=10,
            pady=6,
            cursor="hand2",
        ).grid(row=0, column=0, sticky="w")
        self._firma_preview_label = tk.Label(
            marco_firma,
            text="Sin imagen seleccionada",
            bg=self.colors["white"],
            fg=self.colors["muted"],
            font=("Segoe UI", 9),
            justify="center",
            width=28,
            height=4,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.colors["border"],
        )
        self._firma_preview_label.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self._mostrar_preview_firma(self._firma_digital_ruta)

        # --- SIMAT ---
        tab_simat = crear_pestana("SIMAT", "Datos para ingresar a SIMAT.")
        f_simat = crear_formulario(tab_simat)
        f_simat.grid_columnconfigure(0, weight=1)
        f_simat.grid_columnconfigure(1, weight=1)
        self.cfg_simat_usuario = campo(
            f_simat,
            "Usuario",
            valor=(cred_simat.usuario if cred_simat else "") or "",
            fila=0,
            columna=0,
        )
        self.cfg_simat_contrasena = campo(
            f_simat,
            "Contraseña",
            valor=(cred_simat.contrasena if cred_simat else "") or "",
            show="*",
            fila=0,
            columna=1,
        )

        # --- SGES ---
        tab_sges = crear_pestana("SGES", "Datos para ingresar a SGES.")
        f_sges = crear_formulario(tab_sges)
        f_sges.grid_columnconfigure(0, weight=1)
        f_sges.grid_columnconfigure(1, weight=1)
        self.cfg_sges_url = campo(
            f_sges,
            "Página web",
            valor=((cred_sges.url if cred_sges else "") or "").strip(),
            fila=0,
            columna=0,
            ancho=60,
        )
        self.cfg_sges_usuario = campo(
            f_sges,
            "Usuario",
            valor=(cred_sges.usuario if cred_sges else "") or "",
            fila=1,
            columna=0,
        )
        self.cfg_sges_contrasena = campo(
            f_sges,
            "Contraseña",
            valor=(cred_sges.contrasena if cred_sges else "") or "",
            show="*",
            fila=1,
            columna=1,
        )

        # --- Humano en línea ---
        tab_humano = crear_pestana("Humano en línea", "Datos para ingresar a Humano en línea.")
        f_humano = crear_formulario(tab_humano)
        f_humano.grid_columnconfigure(0, weight=1)
        f_humano.grid_columnconfigure(1, weight=1)
        self.cfg_humano_usuario = campo(
            f_humano,
            "Documento de identidad",
            valor=(cred_humano.usuario if cred_humano else "") or "",
            fila=0,
            columna=0,
        )
        self.cfg_humano_contrasena = campo(
            f_humano,
            "Contraseña",
            valor=(cred_humano.contrasena if cred_humano else "") or "",
            show="*",
            fila=0,
            columna=1,
        )


        self._config_mostrar_pestana = mostrar_pestana
        mostrar_pestana("Datos institucionales")
        self._actualizar_aviso_configuracion()

    @staticmethod
    def _pendientes_config_multilinea(pendientes: list[tuple[str, str]]) -> str:
        agrupados: dict[str, list[str]] = {}
        for seccion, campo in pendientes:
            agrupados.setdefault(seccion, []).append(campo)
        return "\n".join(
            f"• {sec}: {', '.join(cams)}" for sec, cams in agrupados.items()
        )

    def _actualizar_aviso_configuracion(
        self, pendientes: list[tuple[str, str]] | None = None
    ) -> None:
        label = self.__dict__.get("_config_aviso_label")
        if label is None:
            return
        try:
            if not label.winfo_exists():
                return
        except Exception:
            return

        if pendientes is None:
            pendientes = self._pendientes_config_segura()

        if pendientes:
            label.configure(
                text=(
                    "Para desbloquear los demás menús, completa y pulsa Guardar en:\n"
                    + self._pendientes_config_multilinea(pendientes)
                )
            )
            if not self.__dict__.get("_config_aviso_visible"):
                barra = self.__dict__.get("_config_barra_pestana")
                if barra is not None:
                    label.pack(fill="x", pady=(0, 10), before=barra)
                else:
                    label.pack(fill="x", pady=(0, 10))
                self._config_aviso_visible = True
        else:
            label.pack_forget()
            self._config_aviso_visible = False

    def _mostrar_mensaje_config(self, mensaje: str, tipo: str = "success", ms: int = 5000) -> None:
        """Muestra un mensaje temporal en Configuración (se oculta automáticamente)."""
        if not hasattr(self, "config_msg_var"):
            return
        color = self.colors.get("success", "#166534")
        if tipo == "danger":
            color = self.colors.get("danger", "#dc2626")
        elif tipo == "warning":
            color = "#B45309"
        elif tipo == "muted":
            color = self.colors.get("muted", "#64748b")

        self.config_msg_var.set(mensaje)
        if hasattr(self, "config_msg_label"):
            self.config_msg_label.configure(fg=color)

        # Cancelar ocultamiento previo para no borrar un mensaje nuevo.
        after_id = getattr(self, "_config_msg_after_id", None)
        if after_id:
            try:
                self.after_cancel(after_id)
            except Exception:
                pass

        def _limpiar() -> None:
            # Solo limpiar si el mensaje no cambió.
            if getattr(self, "config_msg_var", None) is not None and self.config_msg_var.get() == mensaje:
                self.config_msg_var.set("")

        self._config_msg_after_id = self.after(ms, _limpiar)

    def _ruta_firma_visible(self, ruta: str) -> str:
        ruta = (ruta or "").strip()
        if not ruta:
            return ""
        p = Path(ruta)
        try:
            return str(p.relative_to(Path.cwd()))
        except Exception:
            return str(p)

    def _ruta_firma_guardada(self) -> str:
        """Guarda la firma digital en la carpeta local del modelo.

        El proceso de cargar/convertir/recortar se delega al módulo compartido de
        imágenes; la decisión de dónde guardar la firma es específica de esta
        configuración institucional.
        """
        ruta = (self._firma_digital_ruta or "").strip()
        if not ruta:
            return ""
        origen = Path(ruta)
        destino = ruta_carpeta_modelo() / "firma_digital.png"
        try:
            # Si ya es el archivo destino, conservarlo.
            if origen.resolve() == destino.resolve():
                return str(destino)
        except Exception:
            pass

        from simat.imagenes import convertir_imagen_a_png

        # Al guardar, normalizamos a PNG y recortamos bordes transparentes.
        # La eliminación de fondo se ejecuta al seleccionar la imagen.
        convertir_imagen_a_png(origen, destino, quitar_fondo=False, recortar=True)
        return str(destino)

    def _mostrar_preview_firma(self, ruta: str) -> None:
        ruta = (ruta or "").strip()
        label = getattr(self, "_firma_preview_label", None)
        if label is None:
            return
        if not ruta:
            self._firma_digital_preview = None
            label.configure(image="", text="Sin imagen\nseleccionada", compound="center", width=28, height=4)
            return
        path = Path(ruta)
        if not path.exists():
            self._firma_digital_preview = None
            label.configure(image="", text="No se encontró\nla imagen", compound="center", width=28, height=4)
            return
        try:
            from PIL import Image, ImageTk

            with Image.open(path) as img:
                vista = img.copy()
            # Vista previa compacta para no ocupar espacio.
            vista.thumbnail((220, 80))
            self._firma_digital_preview = ImageTk.PhotoImage(vista)
            label.configure(image=self._firma_digital_preview, text="", compound="center", width=220, height=80)
        except Exception:
            self._firma_digital_preview = None
            label.configure(
                image="",
                text="No se pudo mostrar\nla imagen",
                compound="center",
                width=28,
                height=4,
            )

    def _seleccionar_firma_digital(self) -> None:
        from tkinter import filedialog

        ruta = filedialog.askopenfilename(
            title="Seleccionar firma digital",
            filetypes=[
                ("Imágenes (PNG o JPG)", "*.png *.jpg *.jpeg"),
                ("PNG", "*.png"),
                ("JPG", "*.jpg *.jpeg"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not ruta:
            return

        try:
            from simat.imagenes import procesar_imagen_seleccionada

            # Procesa en el momento de selección: quita fondo cuando aplica y
            # recorta al área visible de la firma. Guarda un PNG temporal para
            # previsualizar y para que "Guardar" lo copie al modelo.
            tmp_dir = ruta_carpeta_modelo() / ".tmp"
            destino_tmp = tmp_dir / "firma_digital_seleccionada.png"
            procesada, info = procesar_imagen_seleccionada(ruta, destino_tmp)
            ruta_final = str(procesada)
            accion = str(info.get("accion") or "procesada")
        except Exception as error:
            # Si falla el procesamiento IA (p. ej. falta rembg), conservamos la
            # imagen seleccionada para no bloquear al usuario.
            ruta_final = ruta
            accion = "original"
            if hasattr(self, "config_msg_var"):
                self._mostrar_mensaje_config(f"No se pudo procesar la imagen automáticamente: {error}", "danger")

        self._firma_digital_ruta = ruta_final
        if hasattr(self, "cfg_firma_digital_var"):
            self.cfg_firma_digital_var.set(self._ruta_firma_visible(ruta))
        self._mostrar_preview_firma(ruta_final)
        if accion != "original" and hasattr(self, "config_msg_var"):
            mensajes = {
                "fondo_removido": "Imagen cargada: se quitó el fondo y se ajustó la firma.",
                "recortada": "Imagen cargada: ya tenía fondo transparente; se ajustó al tamaño de la firma.",
                "sin_cambios": "Imagen cargada.",
            }
            self._mostrar_mensaje_config(mensajes.get(accion, "Imagen cargada."), "success")

    def _guardar_configuracion(self) -> None:
        try:
            ruta_firma = self._ruta_firma_guardada()
            guardar_configuracion(
                nombre_institucion=self.cfg_nombre_institucion.get() or "",
                documento_identificacion=self.cfg_documento_institucion.get() or "",
                nombre_rector=self.cfg_nombre_rector.get() or "",
                firma_digital=ruta_firma,
            )
            guardar_credenciales_portal(
                "SGES",
                url=self.cfg_sges_url.get() or "",
                usuario=self.cfg_sges_usuario.get() or "",
                contrasena=self.cfg_sges_contrasena.get() or "",
            )
            guardar_credenciales_portal(
                "SIMAT",
                usuario=self.cfg_simat_usuario.get() or "",
                contrasena=self.cfg_simat_contrasena.get() or "",
            )
            guardar_credenciales_portal(
                "HUMANO",
                usuario=self.cfg_humano_usuario.get() or "",
                contrasena=self.cfg_humano_contrasena.get() or "",
            )
        except Exception as error:
            _registrar_error(error)
            self._mostrar_mensaje_config("No se pudo guardar la configuración. Intenta de nuevo.", "danger", ms=5000)
            messagebox.showerror("Error", "No se pudo guardar la configuración. Intenta de nuevo.")
            return

        self._firma_digital_ruta = ruta_firma
        pendientes = self._pendientes_config_segura()
        completa = not pendientes
        self._pintar_menu_lateral(completa=completa)
        self._actualizar_aviso_configuracion(pendientes)

        if not completa:
            self.status_var.set(
                "Configuración guardada parcialmente. Faltan datos para habilitar los menús."
            )
            self._mostrar_mensaje_config(
                "Guardado, pero aún faltan datos obligatorios.", "warning", ms=5000
            )
            messagebox.showwarning(
                "Faltan datos obligatorios",
                "Se guardó lo diligenciado, pero los demás menús seguirán bloqueados hasta completar:\n\n"
                + self._pendientes_config_multilinea(pendientes),
            )
            mostrar_tab = self.__dict__.get("_config_mostrar_pestana")
            if mostrar_tab is not None and pendientes:
                try:
                    mostrar_tab(pendientes[0][0])
                except Exception:
                    pass
            return

        self.status_var.set("Configuración guardada. Todos los menús están habilitados.")
        self._mostrar_mensaje_config("Configuración guardada.", "success", ms=5000)
        messagebox.showinfo(
            "Configuración guardada",
            "La configuración se guardó correctamente. Ya puedes acceder a todos los menús.",
        )
    def _obtener_docentes_sges(self) -> None:
        if not self._confirmar_reejecucion("docentes_sges"):
            return
        self._iniciar_proceso(
            CargadorDocentesSGES(),
            "Obteniendo docentes desde SGES...",
            proceso_id="docentes_sges",
        )

    def _render_docentes(self) -> None:
        """Pantalla de docentes con pestaña Docentes SGES."""
        self.action_buttons = []

        outer = tk.Frame(self.actions_frame, bg=self.colors["card"])
        outer.pack(fill="both", expand=True, anchor="nw")

        barra = tk.Frame(outer, bg=self.colors["card"])
        barra.pack(fill="x", pady=(0, 10))
        paneles: dict[str, tk.Frame] = {}
        botones_pestana: dict[str, tk.Button] = {}

        def mostrar_pestana(nombre: str) -> None:
            for n, frame in paneles.items():
                frame.pack_forget()
                activo = n == nombre
                botones_pestana[n].configure(
                    bg=self.colors["primary"] if activo else self.colors["card_soft"],
                    fg=self.colors["white"] if activo else self.colors["text"],
                )
            paneles[nombre].pack(fill="both", expand=True)

        for nombre in ("Docentes SGES",):
            btn = tk.Button(
                barra,
                text=nombre,
                command=lambda n=nombre: mostrar_pestana(n),
                relief="flat",
                bd=0,
                padx=14,
                pady=8,
                font=("Segoe UI", 9, "bold"),
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 8))
            botones_pestana[nombre] = btn

        area = tk.Frame(outer, bg=self.colors["card"])
        area.pack(fill="both", expand=True)

        tab = tk.Frame(area, bg=self.colors["card"])
        paneles["Docentes SGES"] = tab

        card = tk.Frame(
            tab,
            bg=self.colors["card_soft"],
            highlightthickness=1,
            highlightbackground=self.colors["border"],
            padx=18,
            pady=18,
        )
        card.pack(fill="x", anchor="nw")

        estado = self.process_states.get("docentes_sges", {})
        completado = bool(estado.get("completado"))
        fecha = formatear_fecha_estado(str(estado.get("ultima_ejecucion") or ""))

        tk.Label(
            card,
            text="Obtener docentes SGES",
            bg=self.colors["card_soft"],
            fg=self.colors["text"],
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")

        if completado:
            tk.Label(
                card,
                text="✓ Realizado",
                bg="#D1FAE5",
                fg="#047857",
                font=("Segoe UI", 9, "bold"),
                padx=10,
                pady=4,
            ).pack(anchor="w", pady=(8, 0))

        tk.Label(
            card,
            text="Inicia sesión en SGES, consulta la lista de docentes y guarda el resultado en modelo/docentes.csv.",
            bg=self.colors["card_soft"],
            fg=self.colors["muted"],
            font=("Segoe UI", 9),
            justify="left",
            wraplength=700,
        ).pack(anchor="w", pady=(8, 10))

        if completado and fecha:
            tk.Label(
                card,
                text=f"Última ejecución: {fecha}",
                bg=self.colors["card_soft"],
                fg="#065F46",
                font=("Segoe UI", 8, "italic"),
            ).pack(anchor="w", pady=(0, 10))

        btn = tk.Button(
            card,
            text=("Ejecutar de nuevo" if completado else "Obtener docentes SGES"),
            command=self._obtener_docentes_sges,
            bg=("#059669" if completado else self.colors["primary"]),
            fg=self.colors["white"],
            activebackground=("#047857" if completado else self.colors["primary_hover"]),
            activeforeground=self.colors["white"],
            relief="flat",
            bd=0,
            padx=14,
            pady=9,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        btn.pack(anchor="w")
        self.action_buttons.append(btn)

        mostrar_pestana("Docentes SGES")

    def _acciones_en_ejecucion(self) -> bool:
        return any(str(btn.cget("state")) == tk.DISABLED for btn in self.action_buttons)

    def _set_actions_state(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        for btn in self.action_buttons:
            # No reactivar el botón "Próximamente"
            if btn.cget("text") == "Próximamente":
                btn.config(state=tk.DISABLED)
                continue
            btn.config(state=state)

    def _iniciar_proceso(
        self, proceso: object, mensaje_estado: str = "", proceso_id: str | None = None
    ) -> None:
        if not self._configuracion_completa_segura():
            self._manejar_menu_bloqueado()
            return
        self._set_actions_state(False)
        if mensaje_estado:
            self.status_var.set(mensaje_estado)
        threading.Thread(
            target=self._ejecutar_proceso,
            args=(proceso, proceso_id),
            daemon=True,
        ).start()

    def _ejecutar_proceso(self, proceso: object, proceso_id: str | None = None) -> None:
        try:
            proceso.ejecutar(esperar_enter=False)
        except (Exception, SystemExit) as error:
            _registrar_error(error)
            self.after(0, self._mostrar_error)
        else:
            self.after(0, lambda: self._mostrar_exito(proceso_id))
        finally:
            self.after(0, self._finalizar_proceso)

    def _mostrar_error(self) -> None:
        self.status_var.set("Ocurrió un error durante la ejecución.")
        messagebox.showerror("Error", "Ops, algo salió mal, intento de nuevo más tarde!")

    def _mostrar_exito(self, proceso_id: str | None = None) -> None:
        if proceso_id:
            try:
                registro = marcar_proceso_completado(self.user_name, proceso_id)
                self.process_states[proceso_id] = registro
            except Exception as error:
                _registrar_error(error)
            self._refrescar_menu_actual()
        self.status_var.set("Proceso completado correctamente.")
        messagebox.showinfo("Proceso finalizado", "El procedimiento se realizó correctamente")

    def _refrescar_menu_actual(self) -> None:
        try:
            self._render_menu_content(self.selected_menu.get())
        except Exception:
            pass

    def _finalizar_proceso(self) -> None:
        self._set_actions_state(True)


def _registrar_error(error: BaseException) -> None:
    """Guarda el detalle técnico del fallo para diagnosticar incidencias."""
    try:
        base = (
            Path(sys.executable).resolve().parent
            if getattr(sys, "frozen", False)
            else Path.cwd()
        )
        archivo = base / "edusync_errores.log"
        with archivo.open("a", encoding="utf-8") as salida:
            salida.write(f"\n[{datetime.now().isoformat(timespec='seconds')}]\n")
            salida.write(
                "".join(traceback.format_exception(type(error), error, error.__traceback__))
            )
    except Exception:
        pass


# Compatibilidad con código existente
class InterfazReporte(EduSyncApp):
    """Alias de compatibilidad para la app principal."""


def main() -> None:
    EduSyncApp().mainloop()


if __name__ == "__main__":
    main()
