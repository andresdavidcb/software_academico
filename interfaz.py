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

from consolidados_sges import GeneradorConsolidadoFinal
from generar_reporte_simat import GeneradorReportesSimat
from matriculas_masivas import MatriculadorMasivo
from reportar_reprobados import ReportadorReprobados
from simat.auth import AuthError, autenticar_usuario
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
        self.selected_menu = tk.StringVar(value="fin")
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
        self.select_menu("fin")

    def select_menu(self, key: str) -> None:
        self.selected_menu.set(key)
        for k, btn in self.menu_buttons.items():
            active = k == key
            btn.config(
                bg=self.colors["sidebar_alt"] if active else self.colors["sidebar"],
                fg=self.colors["white"] if active else "#D7E6F3",
            )
        self._render_menu_content(key)

    def _render_menu_content(self, key: str) -> None:
        for w in self.actions_frame.winfo_children():
            w.destroy()
        self.action_buttons = []

        if key == "fin":
            self.header_title.config(text="Finalización año escolar")
            self.header_subtitle.config(text="Cierre académico y control de resultados del periodo.")
            self.content_title.config(text="Procesos de finalización")
            self.content_desc.config(text="Selecciona una acción para ejecutar el proceso correspondiente.")
        else:
            self.header_title.config(text="Inicio de año escolar")
            self.header_subtitle.config(text="Preparación operativa y sincronización para el nuevo año lectivo.")
            self.content_title.config(text="Procesos de inicio")
            self.content_desc.config(text="Ejecuta matrículas, reportes y sincronización con las plataformas integradas.")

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
