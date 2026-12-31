"""Contratos y clases base MVC para los módulos del menú principal.

Cada sección del menú (Finalización, Inicio, Docentes, Configuración) tiene su
propio archivo que define su Controlador y su Vista (y su Modelo cuando aplica),
reutilizando estas bases para no duplicar lógica de tarjetas o hilos.
"""

from __future__ import annotations

import tkinter as tk
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Callable

from componentes import Dialogos, ZonaDesplazable, etiqueta_estado_realizado
from modelo_procesos import AccesoDenegadoError, AuthError, ModeloProcesos
from textos import TextosProcesos


@dataclass(frozen=True)
class MenuItem:
    """Elemento del menú lateral (clave, texto y descripción)."""

    key: str
    label: str
    description: str


@dataclass(frozen=True)
class AccionMenu:
    """Acción ejecutable mostrada como tarjeta en un menú de procesos."""

    id: str
    titulo: str
    descripcion: str
    comando: Callable[[], None]
    habilitado: bool = True

    def como_tupla(self) -> tuple[str, str, str, Callable[[], None], bool]:
        return (self.id, self.titulo, self.descripcion, self.comando, self.habilitado)


@dataclass(frozen=True)
class CallbacksProceso:
    """Puertos de comunicación entre un controlador de procesos y la ventana.

    Evita que los controladores conozcan la implementación de ``EduSyncApp``.
    """

    programar_ui: Callable[[Callable[[], None]], None]
    obtener_usuario: Callable[[], str]
    establecer_estado: Callable[[str], None]
    refrescar_actual: Callable[[], None]
    al_menu_bloqueado: Callable[[], None]
    set_acciones_estado: Callable[[bool], None]
    al_acceso_denegado: Callable[[str], None]


class ControladorMenuBase(ABC):
    """Contrato común de los controladores de cada menú del sistema."""

    key: str = ""
    label: str = ""
    description: str = ""
    header: tuple[str, str, str, str] = ("", "", "", "")

    def __init__(self, colores: dict[str, str]) -> None:
        self.colores = colores
        self.vista: Any = None

    def item_menu(self) -> MenuItem:
        return MenuItem(self.key, self.label, self.description)

    @property
    def action_buttons(self) -> list[tk.Button]:
        if self.vista is None:
            return []
        return list(getattr(self.vista, "action_buttons", []) or [])

    def esta_renderizada(self) -> bool:
        if self.vista is None:
            return False
        raiz = getattr(self.vista, "widget_raiz", None)
        if raiz is None:
            return False
        try:
            return bool(raiz.winfo_exists())
        except Exception:
            return False

    @abstractmethod
    def renderizar(self, contenedor: tk.Frame) -> None:
        """Construye la Vista de este menú dentro de ``contenedor``."""
        raise NotImplementedError


class ControladorProcesoBase(ControladorMenuBase):
    """Base de controladores que ejecutan procesos automatizados en hilos."""

    def __init__(
        self,
        *,
        colores: dict[str, str],
        modelo_config: Any,
        modelo_procesos: ModeloProcesos,
        dialogos: Dialogos,
        callbacks: CallbacksProceso,
    ) -> None:
        super().__init__(colores)
        self.modelo_config = modelo_config
        self.modelo_procesos = modelo_procesos
        self.dialogos = dialogos
        self.callbacks = callbacks

    def confirmar_reejecucion(
        self,
        proceso_id: str,
        *,
        texto_aceptar: str = TextosProcesos.EJECUTAR_DE_NUEVO,
    ) -> bool:
        """True si puede ejecutarse; False si el usuario cancela un reproceso."""
        if not self.modelo_procesos.ya_realizado(proceso_id):
            return True
        return self.dialogos.confirmar_reejecucion(
            mensaje=TextosProcesos.MENSAJE_REEJECUCION,
            texto_aceptar=texto_aceptar,
            texto_cancelar=TextosProcesos.OPCION_CANCELAR,
        )

    def iniciar_proceso(
        self, proceso: object, mensaje_estado: str = "", proceso_id: str | None = None
    ) -> None:
        if not self.modelo_config.esta_completa_seguro():
            self.callbacks.al_menu_bloqueado()
            return
        self.callbacks.set_acciones_estado(False)
        if mensaje_estado:
            self.callbacks.establecer_estado(mensaje_estado)
        self.modelo_procesos.ejecutar_async(
            proceso,
            proceso_id=proceso_id,
            programar_ui=self.callbacks.programar_ui,
            al_exito=self._mostrar_exito,
            al_error=self._mostrar_error,
            al_finalizar=self._finalizar_proceso,
            al_sin_acceso=self._mostrar_sin_acceso,
        )

    def _mostrar_sin_acceso(self, error: AuthError) -> None:
        """Cuenta suspendida: vuelve al inicio de sesión. Sin conexión: solo avisa."""
        if isinstance(error, AccesoDenegadoError):
            self.callbacks.al_acceso_denegado(str(error))
            return
        self.callbacks.establecer_estado(TextosProcesos.SIN_COMPROBAR_STATUS)
        self.dialogos.error(TextosProcesos.SIN_COMPROBAR_TITULO, str(error))

    def _mostrar_error(self, motivo: str = "") -> None:
        self.callbacks.establecer_estado(TextosProcesos.ERROR_STATUS)
        self.dialogos.error(
            TextosProcesos.ERROR_TITULO, motivo or TextosProcesos.ERROR_MENSAJE
        )

    def _mostrar_exito(self, proceso_id: str | None = None) -> None:
        if proceso_id:
            self.modelo_procesos.marcar_completado(
                self.callbacks.obtener_usuario(), proceso_id
            )
            self.callbacks.refrescar_actual()
        self.callbacks.establecer_estado(TextosProcesos.EXITO_STATUS)
        self.dialogos.info(TextosProcesos.EXITO_TITULO, TextosProcesos.EXITO_MENSAJE)

    def _finalizar_proceso(self) -> None:
        self.callbacks.set_acciones_estado(True)


class VistaTarjetasProcesos:
    """Vista de tarjetas en una columna, en orden de ejecución (Fin / Inicio)."""

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        acciones: list[AccionMenu],
        estado_de: Callable[[str], tuple[bool, str]],
    ) -> None:
        self.colores = colores
        self.action_buttons: list[tk.Button] = []
        zona = ZonaDesplazable(contenedor, colores)
        zona.pack(fill="both", expand=True, anchor="nw")
        self.widget_raiz = zona
        grid = zona.contenido

        for i, accion in enumerate(acciones):
            self._crear_tarjeta(grid, i, accion, estado_de(accion.id))

    def _crear_tarjeta(
        self,
        grid: tk.Frame,
        indice: int,
        accion: AccionMenu,
        estado: tuple[bool, str],
    ) -> None:
        colores = self.colores
        completado, fecha = estado if accion.habilitado else (False, "")
        card_bg = "#ECFDF5" if completado else colores["card_soft"]
        border = colores["success"] if completado else colores["border"]

        card = tk.Frame(
            grid,
            bg=card_bg,
            highlightthickness=2 if completado else 1,
            highlightbackground=border,
            padx=18,
            pady=8,
        )
        card.grid(row=indice, column=0, sticky="ew", padx=10, pady=4)
        grid.grid_columnconfigure(0, weight=1)

        # Textos a la izquierda y botón a la derecha para aprovechar el alto.
        zona_boton = tk.Frame(card, bg=card_bg)
        zona_boton.pack(side="right", padx=(18, 0))
        zona_texto = tk.Frame(card, bg=card_bg)
        zona_texto.pack(side="left", fill="both", expand=True)

        tk.Label(
            zona_texto,
            text=accion.titulo,
            bg=card_bg,
            fg=colores["text"],
            font=("Segoe UI", 13, "bold"),
            anchor="w",
            justify="left",
            wraplength=335,
        ).pack(anchor="w", fill="x")

        if completado:
            etiqueta_estado_realizado(zona_boton, colores).pack(pady=(0, 6))

        tk.Label(
            zona_texto,
            text=accion.descripcion,
            bg=card_bg,
            fg=colores["muted"],
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=335,
        ).pack(anchor="w", pady=(6, 0), fill="x")

        if completado and fecha:
            tk.Label(
                zona_texto,
                text=TextosProcesos.ULTIMA_EJECUCION.format(fecha=fecha),
                bg=card_bg,
                fg="#065F46",
                font=("Segoe UI", 8, "italic"),
                anchor="w",
            ).pack(anchor="w", pady=(6, 0))

        habilitado = accion.habilitado
        if not habilitado:
            btn_text = TextosProcesos.PROXIMAMENTE
        elif completado:
            btn_text = TextosProcesos.EJECUTAR_DE_NUEVO
        else:
            btn_text = TextosProcesos.EJECUTAR

        btn = tk.Button(
            zona_boton,
            width=16,
            text=btn_text,
            command=accion.comando,
            bg=("#059669" if completado else colores["primary"]) if habilitado else "#CBD5E1",
            fg=colores["white"] if habilitado else "#475569",
            activebackground=(
                ("#047857" if completado else colores["primary_hover"])
                if habilitado else "#CBD5E1"
            ),
            activeforeground=colores["white"] if habilitado else "#475569",
            relief="flat",
            bd=0,
            padx=14,
            pady=9,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2" if habilitado else "arrow",
            state=tk.NORMAL if habilitado else tk.DISABLED,
        )
        btn.pack()
        self.action_buttons.append(btn)
