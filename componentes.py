"""Componentes visuales reutilizables y paleta de colores de EduSync.

Este módulo pertenece exclusivamente a la capa de **Vista** (Tkinter): dibuja
widgets y encapsula los diálogos modales para que los controladores puedan
recibirlos por inyección de dependencias (y sustituirlos en pruebas).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from textos import TextosProcesos

COLORES: dict[str, str] = {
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


def dibujar_logo(parent: tk.Frame, size: int = 120, bg: str = "#FFFFFF") -> tk.Canvas:
    """Dibuja el isotipo vectorial de EduSync en un Canvas."""
    c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
    pad = int(size * 0.08)
    c.create_oval(pad, pad, size - pad, size - pad, fill="#1E88A8", outline="")
    c.create_oval(
        int(size * 0.18), int(size * 0.18),
        int(size * 0.82), int(size * 0.82),
        fill="#0F2A43", outline="",
    )
    mid = size // 2
    c.create_arc(
        int(size * 0.28), int(size * 0.30), int(size * 0.72), int(size * 0.74),
        start=30, extent=220, style="arc", outline="#7DD3FC", width=max(2, size // 30),
    )
    c.create_arc(
        int(size * 0.28), int(size * 0.30), int(size * 0.72), int(size * 0.74),
        start=250, extent=80, style="arc", outline="#F59E0B", width=max(2, size // 30),
    )
    c.create_polygon(
        int(size * 0.68), int(size * 0.33), int(size * 0.76), int(size * 0.40),
        int(size * 0.64), int(size * 0.42), fill="#7DD3FC", outline="",
    )
    c.create_polygon(
        int(size * 0.32), int(size * 0.67), int(size * 0.24), int(size * 0.60),
        int(size * 0.36), int(size * 0.58), fill="#F59E0B", outline="",
    )
    r = max(3, size // 16)
    c.create_oval(mid - r, mid - r, mid + r, mid + r, fill="#FFFFFF", outline="")
    return c


class DialogoReejecucion(tk.Toplevel):
    """Diálogo modal de advertencia cuando un proceso ya fue completado."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        titulo: str = TextosProcesos.DIALOGO_REEJEC_TITULO,
        mensaje: str = TextosProcesos.MENSAJE_REEJECUCION,
        texto_aceptar: str = TextosProcesos.OPCION_REEMPLAZAR,
        texto_cancelar: str = TextosProcesos.OPCION_CANCELAR,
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
            text=TextosProcesos.DIALOGO_REEJEC_ICONO,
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


class Dialogos:
    """Fachada de diálogos modales y selectores de archivos.

    Los controladores dependen de esta interfaz en lugar de llamar directamente
    a ``messagebox``, lo que facilita probarlos con un ``Mock`` sin ventanas.
    """

    def __init__(self, parent: tk.Misc) -> None:
        self.parent = parent

    def info(self, titulo: str, mensaje: str) -> None:
        messagebox.showinfo(titulo, mensaje, parent=self.parent)

    def advertencia(self, titulo: str, mensaje: str) -> None:
        messagebox.showwarning(titulo, mensaje, parent=self.parent)

    def error(self, titulo: str, mensaje: str) -> None:
        messagebox.showerror(titulo, mensaje, parent=self.parent)

    def confirmar_si_no(self, titulo: str, mensaje: str, *, icono: str = "warning") -> bool:
        return bool(
            messagebox.askyesno(
                titulo,
                mensaje,
                icon=icono,
                default=messagebox.NO,
                parent=self.parent,
            )
        )

    def elegir_imagen(self, titulo: str, filetypes) -> str:
        return filedialog.askopenfilename(
            title=titulo,
            filetypes=list(filetypes),
            parent=self.parent,
        ) or ""

    def confirmar_reejecucion(
        self,
        *,
        mensaje: str = TextosProcesos.MENSAJE_REEJECUCION,
        texto_aceptar: str = TextosProcesos.EJECUTAR_DE_NUEVO,
        texto_cancelar: str = TextosProcesos.OPCION_CANCELAR,
        titulo: str = TextosProcesos.DIALOGO_REEJEC_TITULO,
    ) -> bool:
        dialogo = DialogoReejecucion(
            self.parent,
            titulo=titulo,
            mensaje=mensaje,
            texto_aceptar=texto_aceptar,
            texto_cancelar=texto_cancelar,
        )
        return bool(dialogo.resultado)


class BarraPestanas:
    """Componente de pestañas simple reutilizable (Configuración, Docentes, etc.)."""

    def __init__(
        self,
        parent: tk.Frame,
        colores: dict[str, str],
        *,
        al_mostrar: Callable[[], None] | None = None,
    ) -> None:
        self.colores = colores
        self._al_mostrar = al_mostrar
        self.barra = tk.Frame(parent, bg=colores["card"])
        self.barra.pack(fill="x", pady=(0, 10))
        self.area = tk.Frame(parent, bg=colores["card"])
        self.area.pack(fill="both", expand=True)
        self.paneles: dict[str, tk.Frame] = {}
        self.botones: dict[str, tk.Button] = {}
        self._descripciones: dict[str, str] = {}
        self.actual: str = ""

    def agregar(self, nombre: str, descripcion: str = "") -> tk.Frame:
        cont = tk.Frame(self.area, bg=self.colores["card"])
        self.paneles[nombre] = cont
        self._descripciones[nombre] = descripcion
        btn = tk.Button(
            self.barra,
            text=nombre,
            command=lambda n=nombre: self.mostrar(n),
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        btn.pack(side="left", padx=(0, 8))
        self.botones[nombre] = btn
        return cont

    def descripcion_de(self, nombre: str) -> str:
        return self._descripciones.get(nombre, "")

    def mostrar(self, nombre: str) -> None:
        if nombre not in self.paneles:
            return
        for clave, frame in self.paneles.items():
            frame.pack_forget()
            activo = clave == nombre
            self.botones[clave].configure(
                bg=self.colores["primary"] if activo else self.colores["card_soft"],
                fg=self.colores["white"] if activo else self.colores["text"],
            )
        self.paneles[nombre].pack(fill="both", expand=True)
        self.actual = nombre
        if self._al_mostrar is not None:
            self._al_mostrar()

    def bloquear(self, nombre: str, bloqueada: bool) -> None:
        """Impide (o vuelve a permitir) abrir una pestaña con el ratón o el teclado."""
        self.botones[nombre].configure(
            state=tk.DISABLED if bloqueada else tk.NORMAL,
            disabledforeground="#A3AFBF",
            cursor="arrow" if bloqueada else "hand2",
        )

    def mostrar_si_existe(self, nombre: str) -> None:
        if nombre in self.paneles:
            self.mostrar(nombre)


def crear_campo_formulario(
    parent: tk.Frame,
    etiqueta: str,
    colores: dict[str, str],
    *,
    valor: str = "",
    show: str | None = None,
    fila: int = 0,
    columna: int = 0,
    ancho: int = 38,
) -> tk.Entry:
    """Crea una etiqueta y su caja de texto alineadas en una cuadrícula."""
    tk.Label(
        parent,
        text=etiqueta,
        bg=colores["card_soft"],
        fg=colores["text"],
        font=("Segoe UI", 9, "bold"),
    ).grid(row=fila * 2, column=columna, sticky="w", padx=(0, 16), pady=(0, 4))
    entrada = tk.Entry(
        parent,
        font=("Segoe UI", 10),
        relief="flat",
        bd=0,
        bg=colores["white"],
        fg=colores["text"],
        insertbackground=colores["text"],
        highlightthickness=1,
        highlightbackground=colores["border"],
        show=show or "",
        width=ancho,
    )
    entrada.grid(
        row=fila * 2 + 1, column=columna, sticky="ew", padx=(0, 16), pady=(0, 10)
    )
    if valor:
        entrada.insert(0, valor)
    return entrada


def crear_tarjeta_formulario(
    parent: tk.Frame, descripcion: str, colores: dict[str, str]
) -> tk.Frame:
    """Crea el contenedor visual de un formulario dentro de una pestaña."""
    marco = tk.Frame(
        parent,
        bg=colores["card_soft"],
        highlightthickness=1,
        highlightbackground=colores["border"],
        padx=18,
        pady=16,
    )
    marco.pack(fill="x", pady=(0, 12))
    tk.Label(
        marco,
        text=descripcion,
        bg=colores["card_soft"],
        fg=colores["muted"],
        font=("Segoe UI", 9),
        justify="left",
    ).pack(anchor="w", pady=(0, 10))
    cuerpo = tk.Frame(marco, bg=colores["card_soft"])
    cuerpo.pack(fill="x")
    cuerpo.grid_columnconfigure(0, weight=1)
    cuerpo.grid_columnconfigure(1, weight=1)
    return cuerpo


class ZonaDesplazable(tk.Frame):
    """Marco cuyo ``contenido`` se desplaza en vertical solo cuando no cabe."""

    def __init__(self, parent: tk.Frame, colores: dict[str, str]) -> None:
        super().__init__(parent, bg=colores["card"])
        self._lienzo = tk.Canvas(
            self, bg=colores["card"], highlightthickness=0, bd=0, height=1, yscrollincrement=40
        )
        self._barra = ttk.Scrollbar(self, orient="vertical", command=self._lienzo.yview)
        self._lienzo.configure(yscrollcommand=self._barra.set)
        self._lienzo.pack(side="left", fill="both", expand=True)
        self.contenido = tk.Frame(self._lienzo, bg=colores["card"])
        self._ventana = self._lienzo.create_window(0, 0, window=self.contenido, anchor="nw")
        self._cabe = True
        self.contenido.bind("<Configure>", lambda _e: self._ajustar())
        self._lienzo.bind("<Configure>", lambda _e: self._ajustar())
        # La rueda debe funcionar también con el puntero sobre las tarjetas.
        self.bind("<Enter>", lambda _e: self.bind_all("<MouseWheel>", self._rueda))
        self.bind("<Leave>", lambda _e: self.unbind_all("<MouseWheel>"))
        self.bind("<Destroy>", self._al_destruir)

    def _al_destruir(self, evento: tk.Event) -> None:
        if evento.widget is self:
            self.unbind_all("<MouseWheel>")

    def _ajustar(self) -> None:
        self._lienzo.itemconfigure(self._ventana, width=self._lienzo.winfo_width())
        alto = self.contenido.winfo_reqheight()
        self._lienzo.configure(scrollregion=(0, 0, 0, alto))
        cabe = alto <= self._lienzo.winfo_height()
        if cabe == self._cabe:
            return
        self._cabe = cabe
        if cabe:
            self._barra.pack_forget()
            self._lienzo.yview_moveto(0)
        else:
            self._barra.pack(side="right", fill="y", before=self._lienzo)

    def _rueda(self, evento: tk.Event) -> None:
        if not self._cabe:
            self._lienzo.yview_scroll(-1 if evento.delta > 0 else 1, "units")


def crear_tabla(
    parent: tk.Frame, columnas: dict[str, tuple[str, int]], colores: dict[str, str]
) -> tuple[ttk.Treeview, ttk.Scrollbar]:
    """Crea una tabla con barra vertical. ``columnas``: clave -> (título, ancho)."""
    estilo = ttk.Style(parent)
    estilo.configure("EduSync.Treeview", font=("Segoe UI", 10), rowheight=30)
    estilo.configure("EduSync.Treeview.Heading", font=("Segoe UI", 9, "bold"))
    zona = tk.Frame(parent, bg=colores["card"])
    zona.pack(fill="both", expand=True)
    tabla = ttk.Treeview(
        zona, columns=tuple(columnas), show="headings",
        selectmode="browse", style="EduSync.Treeview", height=4,
    )
    for clave, (titulo, ancho) in columnas.items():
        tabla.heading(clave, text=titulo, anchor="w")
        tabla.column(clave, width=ancho, minwidth=60, anchor="w")
    barra = ttk.Scrollbar(zona, orient="vertical", command=tabla.yview)
    tabla.configure(yscrollcommand=barra.set)
    barra.pack(side="right", fill="y")
    tabla.pack(side="left", fill="both", expand=True)
    return tabla, barra


def etiqueta_estado_realizado(parent: tk.Frame, colores: dict[str, str]) -> tk.Label:
    return tk.Label(
        parent,
        text=TextosProcesos.REALIZADO,
        bg="#D1FAE5",
        fg="#047857",
        font=("Segoe UI", 9, "bold"),
        padx=10,
        pady=4,
    )
