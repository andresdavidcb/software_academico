"""Interfaz gr?fica profesional de EduSync."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from dataclasses import dataclass
from tkinter import messagebox

from dotenv import load_dotenv

from generar_reporte_simat import GeneradorReportesSimat
from matriculas_masivas import MatriculadorMasivo
from reportar_reprobados import ReportadorReprobados
from sincronizar_matriculas_sges import SincronizadorMatriculasSGES

APP_NAME = "EduSync"
APP_TAGLINE = "Gestión acad?mica automatizada"
ANCHO = 1100
ALTO = 700
MENSAJE_CONFIRMACION = (
    "Está a punto de reprobar los estudiantes del a?o lectivo. "
    "Una vez presione Sí, el proceso se hará efectivo y no se podrán deshacer los cambios."
)


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    description: str


class EduSyncApp(tk.Tk):
    """Aplicación principal con login y navegación por módulos."""

    def __init__(self) -> None:
        super().__init__()
        load_dotenv()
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
        self.menu_actions = {
            "fin": [
                ("Registrar reprobados", "Marca en SIMAT los estudiantes reprobados seg?n el consolidado.", self._confirmar_reprobados, True),
                ("Generar cuadro de eficiencia interna", "Módulo en preparación. Próximamente disponible.", self._proximamente, False),
            ],
            "inicio": [
                ("Matr?culas masivas", "Ejecuta la matrícula masiva por sede y grado en SIMAT.", self._ejecutar_matriculas_masivas, True),
                ("Generar reportes SIMAT", "Genera, descarga y procesa el reporte de matrículas desde SIMAT.", self._generar_reportes_simat, True),
                ("Sincronización matrículas SGES", "Conecta con SGES y valida/configura el año escolar para sincronización.", self._sincronizar_matriculas_sges, True),
            ],
        }
        self.selected_menu = tk.StringVar(value="fin")
        self.status_var = tk.StringVar(value="Listo para iniciar sesión.")
        self.user_var = tk.StringVar(value="")
        self.user_name = ""
        self.action_buttons: list[tk.Button] = []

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
        self._labeled_entry(card, "Contrase?a", "contrasena", show="*")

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
            text="Acceso local de la aplicaci?n EduSync.",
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
            text="MEN? PRINCIPAL",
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
            text="Cerrar sesi?n",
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
            text="Centro de automatizaci?n acad?mica",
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
        # C?rculo exterior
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

    # ----------------------------- Navegaci?n ----------------------------- #
    def show_login(self) -> None:
        self.app_view.pack_forget()
        self.login_view.pack(fill="both", expand=True)
        self.status_var.set("Listo para iniciar sesi?n.")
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
            self.header_title.config(text="Finalizaci?n a?o escolar")
            self.header_subtitle.config(text="Cierre acad?mico y control de resultados del periodo.")
            self.content_title.config(text="Procesos de finalizaci?n")
            self.content_desc.config(text="Selecciona una acci?n para ejecutar el proceso correspondiente.")
        else:
            self.header_title.config(text="Inicio de a?o escolar")
            self.header_subtitle.config(text="Preparaci?n operativa y sincronizaci?n para el nuevo a?o lectivo.")
            self.content_title.config(text="Procesos de inicio")
            self.content_desc.config(text="Ejecuta matr?culas, reportes y sincronizaci?n con las plataformas integradas.")

        actions = self.menu_actions.get(key, [])

        grid = tk.Frame(self.actions_frame, bg=self.colors["card"])
        grid.pack(fill="both", expand=True, anchor="nw")

        for i, (titulo, desc, cmd, enabled) in enumerate(actions):
            card = tk.Frame(
                grid,
                bg=self.colors["card_soft"],
                highlightthickness=1,
                highlightbackground=self.colors["border"],
                padx=18,
                pady=18,
            )
            card.grid(row=i // 2, column=i % 2, sticky="nsew", padx=10, pady=10)
            grid.grid_columnconfigure(0, weight=1, uniform="cards")
            grid.grid_columnconfigure(1, weight=1, uniform="cards")

            tk.Label(
                card, text=titulo, bg=self.colors["card_soft"], fg=self.colors["text"],
                font=("Segoe UI", 13, "bold"), anchor="w", justify="left", wraplength=360,
            ).pack(anchor="w")
            tk.Label(
                card, text=desc, bg=self.colors["card_soft"], fg=self.colors["muted"],
                font=("Segoe UI", 9), anchor="w", justify="left", wraplength=360,
            ).pack(anchor="w", pady=(8, 16), fill="x")

            btn = tk.Button(
                card,
                text="Ejecutar" if enabled else "Pr?ximamente",
                command=cmd,
                bg=self.colors["primary"] if enabled else "#CBD5E1",
                fg=self.colors["white"] if enabled else "#475569",
                activebackground=self.colors["primary_hover"] if enabled else "#CBD5E1",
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

        self.status_var.set(f"Secci?n activa: {self.header_title.cget('text')}")

    # ----------------------------- Login ----------------------------- #
    def _login(self) -> None:
        usuario = (self.entry_usuario.get() or "").strip()
        contrasena = self.entry_contrasena.get() or ""

        esperado_user = (os.getenv("app_user", "") or "").strip()
        esperado_pass = os.getenv("app_password", "") or ""

        if not esperado_user or not esperado_pass:
            self.login_error_var.set(
                "Faltan credenciales de la aplicaci?n en .env (app_user / app_password)."
            )
            return

        if usuario == esperado_user and contrasena == esperado_pass:
            self.user_name = usuario
            self.user_var.set(f"Sesi?n iniciada\n{self.user_name}")
            self.login_error_var.set("")
            self.status_var.set(f"Bienvenido, {self.user_name}.")
            self.show_app()
        else:
            self.login_error_var.set("Usuario o contrase?a incorrectos.")
            self.status_var.set("Inicio de sesi?n fallido.")

    def logout(self) -> None:
        if self._acciones_en_ejecucion():
            messagebox.showwarning(
                "Proceso en ejecuci?n",
                "Espera a que finalice el proceso actual antes de cerrar sesi?n.",
            )
            return
        self.user_name = ""
        self.user_var.set("")
        self.show_login()

    # ----------------------------- Acciones ----------------------------- #
    def _confirmar_reprobados(self) -> None:
        confirmado = messagebox.askyesno(
            "Confirmar acci?n",
            MENSAJE_CONFIRMACION,
            icon=messagebox.WARNING,
            default=messagebox.NO,
        )
        if confirmado:
            self._iniciar_proceso(ReportadorReprobados(), "Registrando reprobados en SIMAT...")

    def _ejecutar_matriculas_masivas(self) -> None:
        self._iniciar_proceso(MatriculadorMasivo(), "Ejecutando matr?culas masivas en SIMAT...")

    def _generar_reportes_simat(self) -> None:
        self._iniciar_proceso(GeneradorReportesSimat(), "Generando reportes SIMAT...")

    def _sincronizar_matriculas_sges(self) -> None:
        self._iniciar_proceso(SincronizadorMatriculasSGES(), "Sincronizando matr?culas con SGES...")

    def _proximamente(self) -> None:
        messagebox.showinfo(
            "Pr?ximamente",
            "El m?dulo 'Generar cuadro de eficiencia interna' estar? disponible en una pr?xima fase.",
        )

    def _acciones_en_ejecucion(self) -> bool:
        return any(str(btn["state"]) == tk.DISABLED for btn in self.action_buttons)

    def _set_actions_state(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        for btn in self.action_buttons:
            # No reactivar el bot?n "Pr?ximamente"
            if btn.cget("text") == "Pr?ximamente":
                btn.config(state=tk.DISABLED)
                continue
            btn.config(state=state)

    def _iniciar_proceso(self, proceso: object, mensaje_estado: str = "") -> None:
        self._set_actions_state(False)
        if mensaje_estado:
            self.status_var.set(mensaje_estado)
        threading.Thread(
            target=self._ejecutar_proceso,
            args=(proceso,),
            daemon=True,
        ).start()

    def _ejecutar_proceso(self, proceso: object) -> None:
        try:
            proceso.ejecutar(esperar_enter=False)
        except (Exception, SystemExit):
            self.after(0, self._mostrar_error)
        else:
            self.after(0, self._mostrar_exito)
        finally:
            self.after(0, self._finalizar_proceso)

    def _mostrar_error(self) -> None:
        self.status_var.set("Ocurrió un error durante la ejecución.")
        messagebox.showerror("Error", "Ops, algo sali? mal, intento de nuevo m?s tarde!")

    def _mostrar_exito(self) -> None:
        self.status_var.set("Proceso completado correctamente.")
        messagebox.showinfo("Proceso finalizado", "El procedimiento se realizó correctamente")

    def _finalizar_proceso(self) -> None:
        self._set_actions_state(True)


# Compatibilidad con c?digo existente
class InterfazReporte(EduSyncApp):
    """Alias de compatibilidad para la app principal."""


def main() -> None:
    EduSyncApp().mainloop()


if __name__ == "__main__":
    main()
