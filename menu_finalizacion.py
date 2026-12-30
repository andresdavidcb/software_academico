"""Menú Finalización año escolar: Modelo de procesos, Vista (base) y Controlador."""

from __future__ import annotations

import tkinter as tk

from consolidados_sges import GeneradorConsolidadoFinal
from menu_base import (
    AccionMenu,
    CallbacksProceso,
    ControladorProcesoBase,
    VistaTarjetasProcesos,
)
from componentes import Dialogos
from modelo_procesos import ModeloProcesos
from reportar_reprobados import ReportadorReprobados
from textos import TextosFinalizacion, TextosProcesos


class FinalizacionModelo:
    """Fábrica de los procesos de negocio del cierre del año escolar."""

    def crear_reprobador(self) -> ReportadorReprobados:
        return ReportadorReprobados()

    def crear_consolidado(self, *, limpiar_antes: bool) -> GeneradorConsolidadoFinal:
        return GeneradorConsolidadoFinal(limpiar_antes=limpiar_antes)


class FinalizacionVista(VistaTarjetasProcesos):
    """Vista del menú Finalización año escolar (tarjetas de procesos)."""


class FinalizacionControlador(ControladorProcesoBase):
    """Controlador de las acciones de Finalización año escolar."""

    key = TextosFinalizacion.KEY
    label = TextosFinalizacion.LABEL
    description = TextosFinalizacion.DESCRIPCION_MENU
    header = TextosFinalizacion.HEADER

    def __init__(
        self,
        *,
        modelo: FinalizacionModelo,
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
        self.acciones: list[AccionMenu] = [
            AccionMenu(
                TextosFinalizacion.ID_CONSOLIDADO,
                TextosFinalizacion.TITULO_CONSOLIDADO,
                TextosFinalizacion.DESC_CONSOLIDADO,
                self.generar_consolidado_final,
                True,
            ),
            AccionMenu(
                TextosFinalizacion.ID_REPROBADOS,
                TextosFinalizacion.TITULO_REPROBADOS,
                TextosFinalizacion.DESC_REPROBADOS,
                self.confirmar_reprobados,
                True,
            ),
            AccionMenu(
                TextosFinalizacion.ID_EFICIENCIA,
                TextosFinalizacion.TITULO_EFICIENCIA,
                TextosFinalizacion.DESC_EFICIENCIA,
                self.proximamente,
                False,
            ),
        ]

    def renderizar(self, contenedor: tk.Frame) -> None:
        self.vista = FinalizacionVista(
            contenedor,
            self.colores,
            self.acciones,
            self.modelo_procesos.estado,
        )

    def confirmar_reprobados(self) -> None:
        if not self.confirmar_reejecucion(TextosFinalizacion.ID_REPROBADOS):
            return
        confirmado = self.dialogos.confirmar_si_no(
            TextosFinalizacion.CONFIRMAR_TITULO,
            TextosFinalizacion.MENSAJE_CONFIRMACION,
        )
        if confirmado:
            self.iniciar_proceso(
                self.modelo.crear_reprobador(),
                TextosFinalizacion.STATUS_REPROBADOS,
                proceso_id=TextosFinalizacion.ID_REPROBADOS,
            )

    def generar_consolidado_final(self) -> None:
        proceso_id = TextosFinalizacion.ID_CONSOLIDADO
        if not self.confirmar_reejecucion(
            proceso_id, texto_aceptar=TextosProcesos.OPCION_REEMPLAZAR
        ):
            return
        limpiar_antes = self.modelo_procesos.ya_realizado(proceso_id)
        self.iniciar_proceso(
            self.modelo.crear_consolidado(limpiar_antes=limpiar_antes),
            TextosFinalizacion.STATUS_CONSOLIDADO,
            proceso_id=proceso_id,
        )

    def proximamente(self) -> None:
        self.dialogos.info(
            TextosProcesos.PROXIMAMENTE,
            TextosFinalizacion.PROXIMAMENTE_MENSAJE,
        )
