"""Menú Docentes (carga desde SGES y listado editable): Modelo, Vista y Controlador."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from cargar_docentes import CargadorDocentesSGES
from componentes import BarraPestanas, Dialogos, crear_tabla, etiqueta_estado_realizado
from menu_base import CallbacksProceso, ControladorProcesoBase
from modelo_procesos import ModeloProcesos, registrar_error
from simat.personas import (
    DatoInvalidoError,
    Persona,
    actualizar_persona,
    listar_personas,
    obtener_catalogos,
)
from textos import TextosDocentes, TextosProcesos


class DocentesModelo:
    """Proceso de carga desde SGES y datos de los docentes guardados."""

    def crear_cargador(self) -> CargadorDocentesSGES:
        return CargadorDocentesSGES()

    def listar(self) -> list[Persona]:
        return listar_personas()

    def catalogos(self) -> dict[str, dict[int, str]]:
        return obtener_catalogos()

    def actualizar(self, persona_id: int, campo: str, valor: str | int) -> None:
        actualizar_persona(persona_id, campo, valor)


class ListadoDocentes:
    """Tabla de docentes; el doble clic abre un editor sobre la celda.

    Enter o salir de la celda guarda; Escape cancela.
    """

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        *,
        catalogos: dict[str, dict[int, str]],
        on_editar: Callable[[int, str, str | int], None],
    ) -> None:
        self.colores = colores
        self._catalogos = catalogos
        self._on_editar = on_editar
        self.editor: tk.Entry | ttk.Combobox | None = None
        self._celda = ("", "")

        self.lbl_mensaje = tk.Label(
            contenedor, text="", bg=colores["card"], fg=colores["muted"],
            font=("Segoe UI", 9), anchor="w",
        )
        self.lbl_mensaje.pack(side="bottom", fill="x", pady=(8, 0))
        self.tabla, barra = crear_tabla(contenedor, TextosDocentes.COLUMNAS_LISTADO, colores)
        self.tabla.bind("<Double-1>", self._al_doble_clic)
        # Si la tabla se mueve, el editor quedaría sobre otra fila: se guarda y cierra.
        self.tabla.bind("<MouseWheel>", lambda _e: self.confirmar())
        self.tabla.bind("<Configure>", lambda _e: self.confirmar())
        barra.configure(command=self._desplazar)

    def _desplazar(self, *movimiento: str) -> None:
        self.confirmar()
        self.tabla.yview(*movimiento)

    def mostrar(self, docentes: list[Persona]) -> None:
        self.tabla.delete(*self.tabla.get_children())
        for docente in docentes:
            self.tabla.insert(
                "", "end", iid=str(docente.id),
                values=[
                    self._catalogos.get(campo, {}).get(valor, valor)
                    for campo in TextosDocentes.COLUMNAS_LISTADO
                    for valor in (getattr(docente, campo),)
                ],
            )

    def seleccionar(self, docente_id: int) -> None:
        if self.tabla.exists(str(docente_id)):
            self.tabla.selection_set(str(docente_id))
            self.tabla.see(str(docente_id))

    def mostrar_mensaje(self, texto: str, *, error: bool = False) -> None:
        self.lbl_mensaje.config(text=texto, fg=self.colores["danger" if error else "muted"])

    def _al_doble_clic(self, evento: tk.Event) -> str:
        fila = self.tabla.identify_row(evento.y)
        columna = self.tabla.identify_column(evento.x)
        if fila and columna and self.tabla.identify_region(evento.x, evento.y) == "cell":
            campo = tuple(TextosDocentes.COLUMNAS_LISTADO)[int(columna[1:]) - 1]
            self.abrir_editor(fila, campo)
        return "break"

    def abrir_editor(self, fila: str, campo: str) -> None:
        self.confirmar()
        self.tabla.see(fila)
        caja = self.tabla.bbox(fila, campo)
        if not caja:
            return
        # tabla.set() devuelve el texto exacto; item()["values"] convertiría "0123" en 123.
        actual = self.tabla.set(fila, campo)
        if campo in self._catalogos:
            editor: tk.Entry | ttk.Combobox = ttk.Combobox(
                self.tabla, state="readonly", font=("Segoe UI", 10),
                values=list(self._catalogos[campo].values()),
            )
            editor.set(actual)
            editor.bind("<<ComboboxSelected>>", lambda _e: self.confirmar())
        else:
            editor = tk.Entry(
                self.tabla, font=("Segoe UI", 10), relief="flat",
                highlightthickness=1, highlightcolor=self.colores["primary"],
            )
            editor.insert(0, actual)
            editor.select_range(0, "end")
        editor.bind("<Return>", lambda _e: self.confirmar())
        editor.bind("<Escape>", lambda _e: self.cancelar())
        editor.bind("<FocusOut>", lambda _e: editor.after_idle(self._al_perder_foco, editor))
        x, y, ancho, alto = caja
        editor.place(x=x, y=y, width=ancho, height=alto)
        editor.focus_set()
        self.editor, self._celda = editor, (fila, campo)

    def _al_perder_foco(self, editor: tk.Widget) -> None:
        # La lista desplegable del Combobox también le quita el foco: no es salir.
        if editor is self.editor and not str(editor.tk.call("focus")).startswith(str(editor)):
            self.confirmar()

    def cancelar(self) -> None:
        editor, self.editor = self.editor, None
        if editor is not None:
            editor.destroy()

    def confirmar(self) -> None:
        """Cierra el editor y, si el dato cambió, pide guardarlo."""
        if self.editor is None:
            return
        texto = self.editor.get().strip()
        fila, campo = self._celda
        self.cancelar()
        if texto == self.tabla.set(fila, campo):
            return
        valor: str | int = texto
        for clave, nombre in self._catalogos.get(campo, {}).items():
            if nombre == texto:
                valor = clave
        self._on_editar(int(fila), campo, valor)


class DocentesVista:
    """Construye las pestañas ``Docentes SGES`` y ``Listado docentes``."""

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        *,
        completado: bool,
        fecha: str,
        on_obtener: Callable[[], None],
        catalogos: dict[str, dict[int, str]],
        on_editar: Callable[[int, str, str | int], None],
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

        self.listado = ListadoDocentes(
            self.pestanas.agregar(TextosDocentes.TAB_LISTADO, TextosDocentes.DESC_TAB_LISTADO),
            colores,
            catalogos=catalogos,
            on_editar=on_editar,
        )
        self.pestanas.mostrar(TextosDocentes.TAB_SGES)


class DocentesControlador(ControladorProcesoBase):
    """Controlador del menú Docentes (carga desde SGES y listado editable)."""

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
            catalogos=self.modelo.catalogos(),
            on_editar=self.editar_docente,
        )
        # Tras cargar de SGES este menú se vuelve a dibujar: así se abre en la tabla.
        if self.mostrar_listado():
            self.vista.pestanas.mostrar(TextosDocentes.TAB_LISTADO)

    def mostrar_listado(self) -> list[Persona]:
        docentes = self.modelo.listar()
        self.vista.listado.mostrar(docentes)
        self.vista.listado.mostrar_mensaje(
            TextosDocentes.LISTADO_AYUDA.format(total=len(docentes))
            if docentes
            else TextosDocentes.LISTADO_VACIO
        )
        return docentes

    def editar_docente(self, docente_id: int, campo: str, valor: str | int) -> None:
        listado = self.vista.listado
        try:
            self.modelo.actualizar(docente_id, campo, valor)
        except DatoInvalidoError as error:
            listado.mostrar_mensaje(str(error), error=True)
            return
        except Exception as error:
            registrar_error(error)
            listado.mostrar_mensaje(TextosDocentes.ERROR_GUARDAR, error=True)
            return
        docentes = self.mostrar_listado()
        listado.seleccionar(docente_id)
        nombre = next((d.nombre for d in docentes if d.id == docente_id), "")
        listado.mostrar_mensaje(TextosDocentes.DATO_GUARDADO.format(nombre=nombre))

    def obtener_docentes_sges(self) -> None:
        proceso_id = TextosDocentes.ID_PROCESO
        if not self.confirmar_reejecucion(proceso_id):
            return
        self.iniciar_proceso(
            self.modelo.crear_cargador(),
            TextosDocentes.STATUS_PROCESO,
            proceso_id=proceso_id,
        )
