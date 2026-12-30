"""Menú Docentes (pestaña Docentes SGES): Modelo, Vista y Controlador."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from cargar_docentes import CargadorDocentesSGES
from componentes import BarraPestanas, Dialogos, etiqueta_estado_realizado
from menu_base import CallbacksProceso, ControladorProcesoBase
from modelo_procesos import ModeloProcesos
from textos import TextosDocentes, TextosProcesos


class DocentesModelo:
    """Fábrica del proceso de carga de docentes desde SGES."""

    def crear_cargador(self) -> CargadorDocentesSGES:
        return CargadorDocentesSGES()


class DocentesVista:
    """Construye la pestaña ``Docentes SGES`` y su tarjeta de acción."""

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        *,
        completado: bool,
        fecha: str,
        on_obtener: Callable[[], None],
    ) -> None:
        self.colores = colores
        self.action_buttons: list[tk.Button] = []

        outer = tk.Frame(contenedor, bg=colores["card"])
        outer.pack(fill="both", expand=True, anchor="nw")
        self.widget_raiz = outer

        self.pestanas = BarraPestanas(outer, colores)
        tab = self.pestanas.agregar(
            TextosDocentes.TAB_SGES, TextosDocentes.DESC_TAB_SGES
        )

        card = tk.Frame(
            tab,
            bg=colores["card_soft"],
            highlightthickness=1,
            highlightbackground=colores["border"],
            padx=18,
            pady=18,
        )
        card.pack(fill="x", anchor="nw")

        tk.Label(
            card,
            text=TextosDocentes.TITULO_TARJETA,
            bg=colores["card_soft"],
            fg=colores["text"],
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")

        if completado:
            etiqueta_estado_realizado(card, colores).pack(anchor="w", pady=(8, 0))

        tk.Label(
            card,
            text=TextosDocentes.DESCRIPCION_TARJETA,
            bg=colores["card_soft"],
            fg=colores["muted"],
            font=("Segoe UI", 9),
            justify="left",
            wraplength=700,
        ).pack(anchor="w", pady=(8, 10))

        if completado and fecha:
            tk.Label(
                card,
                text=TextosProcesos.ULTIMA_EJECUCION.format(fecha=fecha),
                bg=colores["card_soft"],
                fg="#065F46",
                font=("Segoe UI", 8, "italic"),
            ).pack(anchor="w", pady=(0, 10))

        texto_boton = (
            TextosProcesos.EJECUTAR_DE_NUEVO if completado else TextosDocentes.BOTON_INICIAL
        )
        btn = tk.Button(
            card,
            text=texto_boton,
            command=on_obtener,
            bg=("#059669" if completado else colores["primary"]),
            fg=colores["white"],
            activebackground=("#047857" if completado else colores["primary_hover"]),
            activeforeground=colores["white"],
            relief="flat",
            bd=0,
            padx=14,
            pady=9,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        btn.pack(anchor="w")
        self.action_buttons.append(btn)

        self.pestanas.mostrar(TextosDocentes.TAB_SGES)


class DocentesControlador(ControladorProcesoBase):
    """Controlador del menú Docentes (pestaña Docentes SGES)."""

    key = TextosDocentes.KEY
    label = TextosDocentes.LABEL
    description = TextosDocentes.DESCRIPCION_MENU
    header = TextosDocentes.HEADER

    def __init__(
        self,
        *,
        modelo: DocentesModelo,
        colores: dict[str, str],
        modelo_config,
        modelo_procesos: ModeloProcesos,
        dialogos: Dialogos,
        callbacks: CallbacksProceso,
    ) -> None:
        super().__init__(
            colores=colores,
            modelo_config=modelo_config,
            modelo_procesos=modelo_procesos,
            dialogos=dialogos,
            callbacks=callbacks,
        )
        self.modelo = modelo

    def renderizar(self, contenedor: tk.Frame) -> None:
        completado, fecha = self.modelo_procesos.estado(TextosDocentes.ID_PROCESO)
        self.vista = DocentesVista(
            contenedor,
            self.colores,
            completado=completado,
            fecha=fecha,
            on_obtener=self.obtener_docentes_sges,
        )

    def obtener_docentes_sges(self) -> None:
        proceso_id = TextosDocentes.ID_PROCESO
        if not self.confirmar_reejecucion(proceso_id):
            return
        self.iniciar_proceso(
            self.modelo.crear_cargador(),
            TextosDocentes.STATUS_PROCESO,
            proceso_id=proceso_id,
        )
