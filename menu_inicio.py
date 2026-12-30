"""Menú Inicio de año escolar: Modelo de procesos, Vista (base) y Controlador."""

from __future__ import annotations

import tkinter as tk

from componentes import Dialogos
from generar_reporte_simat import GeneradorReportesSimat
from matriculas_masivas import MatriculadorMasivo
from menu_base import (
    AccionMenu,
    CallbacksProceso,
    ControladorProcesoBase,
    VistaTarjetasProcesos,
)
from modelo_procesos import ModeloProcesos
from sincronizar_matriculas_sges import SincronizadorMatriculasSGES
from textos import TextosInicio


class InicioModelo:
    """Fábrica de los procesos de negocio del inicio del año lectivo."""

    def crear_matriculador(self) -> MatriculadorMasivo:
        return MatriculadorMasivo()

    def crear_generador_reportes(self) -> GeneradorReportesSimat:
        return GeneradorReportesSimat()

    def crear_sincronizador(self) -> SincronizadorMatriculasSGES:
        return SincronizadorMatriculasSGES()


class InicioVista(VistaTarjetasProcesos):
    """Vista del menú Inicio de año escolar (tarjetas de procesos)."""


class InicioControlador(ControladorProcesoBase):
    """Controlador de las acciones de Inicio de año escolar."""

    key = TextosInicio.KEY
    label = TextosInicio.LABEL
    description = TextosInicio.DESCRIPCION_MENU
    header = TextosInicio.HEADER

    def __init__(
        self,
        *,
        modelo: InicioModelo,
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
                TextosInicio.ID_REPORTES,
                TextosInicio.TITULO_REPORTES,
                TextosInicio.DESC_REPORTES,
                self.generar_reportes_simat,
                True,
            ),
            AccionMenu(
                TextosInicio.ID_MATRICULAS,
                TextosInicio.TITULO_MATRICULAS,
                TextosInicio.DESC_MATRICULAS,
                self.ejecutar_matriculas_masivas,
                True,
            ),
            AccionMenu(
                TextosInicio.ID_SINCRONIZACION,
                TextosInicio.TITULO_SINCRONIZACION,
                TextosInicio.DESC_SINCRONIZACION,
                self.sincronizar_matriculas_sges,
                True,
            ),
        ]

    def renderizar(self, contenedor: tk.Frame) -> None:
        self.vista = InicioVista(
            contenedor,
            self.colores,
            self.acciones,
            self.modelo_procesos.estado,
        )

    def ejecutar_matriculas_masivas(self) -> None:
        proceso_id = TextosInicio.ID_MATRICULAS
        if not self.confirmar_reejecucion(proceso_id):
            return
        self.iniciar_proceso(
            self.modelo.crear_matriculador(),
            TextosInicio.STATUS_MATRICULAS,
            proceso_id=proceso_id,
        )

    def generar_reportes_simat(self) -> None:
        proceso_id = TextosInicio.ID_REPORTES
        if not self.confirmar_reejecucion(proceso_id):
            return
        self.iniciar_proceso(
            self.modelo.crear_generador_reportes(),
            TextosInicio.STATUS_REPORTES,
            proceso_id=proceso_id,
        )

    def sincronizar_matriculas_sges(self) -> None:
        proceso_id = TextosInicio.ID_SINCRONIZACION
        if not self.confirmar_reejecucion(proceso_id):
            return
        self.iniciar_proceso(
            self.modelo.crear_sincronizador(),
            TextosInicio.STATUS_SINCRONIZACION,
            proceso_id=proceso_id,
        )
