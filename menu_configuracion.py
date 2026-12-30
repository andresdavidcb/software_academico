"""Menú Configuración: Modelo, Vista y Controlador (patrón MVC).

Agrupa los datos institucionales, las credenciales de SIMAT/SGES/Humano en línea
y la firma digital con IA. El bloqueo de los demás menús se consulta desde aquí a
través de ``ModeloConfiguracion.pendientes_seguros()``.
"""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from componentes import (
    BarraPestanas,
    Dialogos,
    crear_campo_formulario,
    crear_tarjeta_formulario,
)
from menu_base import ControladorMenuBase
from modelo_procesos import registrar_error
from simat.configuracion import (
    guardar_configuracion,
    guardar_credenciales_portal,
    obtener_configuracion,
    obtener_credenciales_portal,
    obtener_pendientes_configuracion,
    ruta_carpeta_modelo,
)
from textos import (
    MS_MENSAJE_TEMPORAL,
    TextosConfiguracion,
    TextosMenuPrincipal,
)


@dataclass
class DatosConfiguracion:
    """Valores del formulario de configuración (independiente de widgets)."""

    nombre_institucion: str = ""
    documento_identificacion: str = ""
    nombre_rector: str = ""
    firma_digital: str = ""
    simat_usuario: str = ""
    simat_contrasena: str = ""
    sges_url: str = ""
    sges_usuario: str = ""
    sges_contrasena: str = ""
    humano_usuario: str = ""
    humano_contrasena: str = ""


@dataclass(frozen=True)
class ResultadoFirma:
    """Resultado de procesar la imagen elegida para firma."""

    ruta: str
    accion: str
    error: str | None = None


class ModeloConfiguracion:
    """Acceso a persistencia local (SQLite + DPAPI) y procesamiento de firma."""

    def pendientes_seguros(self) -> list[tuple[str, str]]:
        try:
            return obtener_pendientes_configuracion()
        except Exception:
            return [TextosMenuPrincipal.PENDIENTE_LECTURA_FALLIDA]

    def esta_completa_seguro(self) -> bool:
        return not self.pendientes_seguros()

    @staticmethod
    def _leer_seguro(funcion: Callable[..., Any], *args: Any) -> Any:
        try:
            return funcion(*args)
        except Exception:
            return None

    def cargar(self) -> DatosConfiguracion:
        """Lee la configuración guardada para precargar el formulario."""
        config = self._leer_seguro(obtener_configuracion)
        cred_sges = self._leer_seguro(obtener_credenciales_portal, "SGES")
        cred_simat = self._leer_seguro(obtener_credenciales_portal, "SIMAT")
        cred_humano = self._leer_seguro(obtener_credenciales_portal, "HUMANO")
        return DatosConfiguracion(
            nombre_institucion=(config.nombre if config else "") or "",
            documento_identificacion=(config.documento_identificacion if config else "") or "",
            nombre_rector=(config.nombre_rector if config else "") or "",
            firma_digital=(config.firma_digital if config else "") or "",
            simat_usuario=(cred_simat.usuario if cred_simat else "") or "",
            simat_contrasena=(cred_simat.contrasena if cred_simat else "") or "",
            sges_url=((cred_sges.url if cred_sges else "") or "").strip(),
            sges_usuario=(cred_sges.usuario if cred_sges else "") or "",
            sges_contrasena=(cred_sges.contrasena if cred_sges else "") or "",
            humano_usuario=(cred_humano.usuario if cred_humano else "") or "",
            humano_contrasena=(cred_humano.contrasena if cred_humano else "") or "",
        )

    def guardar(self, datos: DatosConfiguracion) -> str:
        """Guarda institución y credenciales cifradas; devuelve ruta final de firma."""
        ruta_firma = self.guardar_firma_png(datos.firma_digital)
        guardar_configuracion(
            nombre_institucion=datos.nombre_institucion or "",
            documento_identificacion=datos.documento_identificacion or "",
            nombre_rector=datos.nombre_rector or "",
            firma_digital=ruta_firma,
        )
        guardar_credenciales_portal(
            "SGES",
            url=datos.sges_url or "",
            usuario=datos.sges_usuario or "",
            contrasena=datos.sges_contrasena or "",
        )
        guardar_credenciales_portal(
            "SIMAT",
            usuario=datos.simat_usuario or "",
            contrasena=datos.simat_contrasena or "",
        )
        guardar_credenciales_portal(
            "HUMANO",
            usuario=datos.humano_usuario or "",
            contrasena=datos.humano_contrasena or "",
        )
        return ruta_firma

    @staticmethod
    def guardar_firma_png(ruta: str) -> str:
        """Normaliza y recorta la firma elegida a ``modelo/firma_digital.png``."""
        ruta = (ruta or "").strip()
        if not ruta:
            return ""
        origen = Path(ruta)
        destino = ruta_carpeta_modelo() / "firma_digital.png"
        try:
            if origen.resolve() == destino.resolve():
                return str(destino)
        except Exception:
            pass

        from simat.imagenes import convertir_imagen_a_png

        convertir_imagen_a_png(origen, destino, quitar_fondo=False, recortar=True)
        return str(destino)

    @staticmethod
    def procesar_firma_seleccionada(ruta: str) -> ResultadoFirma:
        """Quita fondo (si aplica) y recorta en el momento de elegir la imagen."""
        try:
            from simat.imagenes import procesar_imagen_seleccionada

            tmp_dir = ruta_carpeta_modelo() / ".tmp"
            destino_tmp = tmp_dir / "firma_digital_seleccionada.png"
            procesada, info = procesar_imagen_seleccionada(ruta, destino_tmp)
            return ResultadoFirma(
                ruta=str(procesada),
                accion=str(info.get("accion") or "procesada"),
            )
        except Exception as error:
            # Si falla el procesamiento IA conservamos la original para no bloquear.
            return ResultadoFirma(ruta=ruta, accion="original", error=str(error))


class ConfiguracionVista:
    """Formulario con pestañas, firma con vista previa y botón Guardar siempre visible."""

    def __init__(
        self,
        contenedor: tk.Frame,
        colores: dict[str, str],
        datos: DatosConfiguracion,
        *,
        on_guardar: Callable[[], None],
        on_seleccionar_firma: Callable[[], None],
    ) -> None:
        self.colores = colores
        self._root_tk = contenedor.winfo_toplevel()
        self.action_buttons: list[tk.Button] = []

        outer = tk.Frame(contenedor, bg=colores["card"])
        outer.pack(fill="both", expand=True, anchor="nw")
        self.widget_raiz = outer

        # Acciones abajo: se empaquetan ANTES del contenido para que Guardar nunca
        # quede oculto por el tamaño de la ventana.
        acciones = tk.Frame(outer, bg=colores["card"])
        acciones.pack(fill="x", side="bottom", pady=(10, 0))

        self.btn_guardar = tk.Button(
            acciones,
            text=TextosConfiguracion.GUARDAR,
            command=on_guardar,
            bg=colores["primary"],
            fg=colores["white"],
            activebackground=colores["primary_hover"],
            activeforeground=colores["white"],
            relief="flat",
            bd=0,
            padx=16,
            pady=10,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self.btn_guardar.pack(side="left")
        self.btn_guardar_config = self.btn_guardar
        self.action_buttons.append(self.btn_guardar)

        self.config_msg_var = tk.StringVar(value="")
        self.config_msg_label = tk.Label(
            acciones,
            textvariable=self.config_msg_var,
            bg=colores["card"],
            fg=colores["success"],
            font=("Segoe UI", 9, "bold"),
            justify="left",
            wraplength=420,
        )
        self.config_msg_label.pack(side="left", padx=(14, 0))
        self._config_msg_after_id: str | None = None

        contenido = tk.Frame(outer, bg=colores["card"])
        contenido.pack(fill="both", expand=True)

        # Aviso fijo de pendientes (se inserta encima de la barra de pestañas).
        self._config_aviso_label = tk.Label(
            contenido,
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

        self.pestanas = BarraPestanas(contenido, colores)
        self._config_barra_pestana = self.pestanas.barra
        self._crear_pestanas(datos, on_seleccionar_firma)
        self.mostrar_pestana(TextosConfiguracion.TAB_INSTITUCION)

    def _crear_pestanas(
        self,
        datos: DatosConfiguracion,
        on_seleccionar_firma: Callable[[], None],
    ) -> None:
        colores = self.colores

        # --- Datos institucionales ---
        tab_inst = self.pestanas.agregar(
            TextosConfiguracion.TAB_INSTITUCION,
            TextosConfiguracion.DESC_TAB_INSTITUCION,
        )
        f_inst = crear_tarjeta_formulario(
            tab_inst, TextosConfiguracion.DESC_TAB_INSTITUCION, colores
        )
        self.cfg_nombre_institucion = crear_campo_formulario(
            f_inst, TextosConfiguracion.NOMBRE_INSTITUCION, colores,
            valor=datos.nombre_institucion, fila=0, columna=0, ancho=50,
        )
        self.cfg_documento_institucion = crear_campo_formulario(
            f_inst, TextosConfiguracion.DOCUMENTO_INSTITUCION, colores,
            valor=datos.documento_identificacion, fila=0, columna=1,
        )
        self.cfg_nombre_rector = crear_campo_formulario(
            f_inst, TextosConfiguracion.NOMBRE_RECTOR, colores,
            valor=datos.nombre_rector, fila=1, columna=0, ancho=50,
        )

        # Firma digital (sin mostrar el nombre/ruta del archivo en pantalla)
        tk.Label(
            f_inst,
            text=TextosConfiguracion.FIRMA_DIGITAL,
            bg=colores["card_soft"],
            fg=colores["text"],
            font=("Segoe UI", 9, "bold"),
        ).grid(row=2, column=1, sticky="w", padx=(0, 16), pady=(0, 4))
        marco_firma = tk.Frame(f_inst, bg=colores["card_soft"])
        marco_firma.grid(row=3, column=1, sticky="nw", padx=(0, 16), pady=(0, 10))
        self._firma_digital_ruta = datos.firma_digital or ""
        self._firma_digital_preview = None
        self.cfg_firma_digital_var = tk.StringVar(
            value=self._ruta_firma_visible(self._firma_digital_ruta)
        )
        tk.Button(
            marco_firma,
            text=TextosConfiguracion.SELECCIONAR_IMAGEN,
            command=on_seleccionar_firma,
            bg=colores["card"],
            fg=colores["text"],
            activebackground=colores["card_soft"],
            activeforeground=colores["text"],
            font=("Segoe UI", 9),
            relief="flat",
            bd=0,
            padx=10,
            pady=6,
            cursor="hand2",
        ).grid(row=0, column=0, sticky="w")
        self._firma_preview_label = tk.Label(
            marco_firma,
            text=TextosConfiguracion.PREVIEW_INICIAL,
            bg=colores["white"],
            fg=colores["muted"],
            font=("Segoe UI", 9),
            justify="center",
            width=28,
            height=4,
            relief="flat",
            highlightthickness=1,
            highlightbackground=colores["border"],
        )
        self._firma_preview_label.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.actualizar_preview_firma(self._firma_digital_ruta)

        # --- SIMAT ---
        tab_simat = self.pestanas.agregar(
            TextosConfiguracion.TAB_SIMAT, TextosConfiguracion.DESC_TAB_SIMAT
        )
        f_simat = crear_tarjeta_formulario(
            tab_simat, TextosConfiguracion.DESC_TAB_SIMAT, colores
        )
        self.cfg_simat_usuario = crear_campo_formulario(
            f_simat, TextosConfiguracion.USUARIO, colores,
            valor=datos.simat_usuario, fila=0, columna=0,
        )
        self.cfg_simat_contrasena = crear_campo_formulario(
            f_simat, TextosConfiguracion.CONTRASENA, colores,
            valor=datos.simat_contrasena, show="*", fila=0, columna=1,
        )

        # --- SGES ---
        tab_sges = self.pestanas.agregar(
            TextosConfiguracion.TAB_SGES, TextosConfiguracion.DESC_TAB_SGES
        )
        f_sges = crear_tarjeta_formulario(
            tab_sges, TextosConfiguracion.DESC_TAB_SGES, colores
        )
        self.cfg_sges_url = crear_campo_formulario(
            f_sges, TextosConfiguracion.PAGINA_WEB, colores,
            valor=datos.sges_url, fila=0, columna=0, ancho=60,
        )
        self.cfg_sges_usuario = crear_campo_formulario(
            f_sges, TextosConfiguracion.USUARIO, colores,
            valor=datos.sges_usuario, fila=1, columna=0,
        )
        self.cfg_sges_contrasena = crear_campo_formulario(
            f_sges, TextosConfiguracion.CONTRASENA, colores,
            valor=datos.sges_contrasena, show="*", fila=1, columna=1,
        )

        # --- Humano en línea ---
        tab_humano = self.pestanas.agregar(
            TextosConfiguracion.TAB_HUMANO, TextosConfiguracion.DESC_TAB_HUMANO
        )
        f_humano = crear_tarjeta_formulario(
            tab_humano, TextosConfiguracion.DESC_TAB_HUMANO, colores
        )
        self.cfg_humano_usuario = crear_campo_formulario(
            f_humano, TextosConfiguracion.DOCUMENTO_IDENTIDAD, colores,
            valor=datos.humano_usuario, fila=0, columna=0,
        )
        self.cfg_humano_contrasena = crear_campo_formulario(
            f_humano, TextosConfiguracion.CONTRASENA, colores,
            valor=datos.humano_contrasena, show="*", fila=0, columna=1,
        )

    # ------------------- Interfaz de la Vista hacia el Controlador ------------------- #

    def leer_datos(self) -> DatosConfiguracion:
        return DatosConfiguracion(
            nombre_institucion=self.cfg_nombre_institucion.get() or "",
            documento_identificacion=self.cfg_documento_institucion.get() or "",
            nombre_rector=self.cfg_nombre_rector.get() or "",
            firma_digital=self._firma_digital_ruta or "",
            simat_usuario=self.cfg_simat_usuario.get() or "",
            simat_contrasena=self.cfg_simat_contrasena.get() or "",
            sges_url=self.cfg_sges_url.get() or "",
            sges_usuario=self.cfg_sges_usuario.get() or "",
            sges_contrasena=self.cfg_sges_contrasena.get() or "",
            humano_usuario=self.cfg_humano_usuario.get() or "",
            humano_contrasena=self.cfg_humano_contrasena.get() or "",
        )

    def mostrar_pestana(self, nombre: str) -> None:
        self.pestanas.mostrar(nombre)

    def pestana_activa(self) -> str:
        return self.pestanas.actual

    def esta_viva(self) -> bool:
        try:
            return bool(self.btn_guardar.winfo_exists())
        except Exception:
            return False

    @staticmethod
    def _ruta_firma_visible(ruta: str) -> str:
        ruta = (ruta or "").strip()
        if not ruta:
            return ""
        p = Path(ruta)
        try:
            return str(p.relative_to(Path.cwd()))
        except Exception:
            return str(p)

    def establecer_ruta_firma(self, ruta_final: str, *, ruta_var_original: str | None = None) -> None:
        self._firma_digital_ruta = ruta_final
        texto_var = (
            self._ruta_firma_visible(ruta_var_original)
            if ruta_var_original is not None
            else self._ruta_firma_visible(ruta_final)
        )
        self.cfg_firma_digital_var.set(texto_var)
        self.actualizar_preview_firma(ruta_final)

    def actualizar_preview_firma(self, ruta: str) -> None:
        ruta = (ruta or "").strip()
        label = self._firma_preview_label
        if not ruta:
            self._firma_digital_preview = None
            label.configure(
                image="", text=TextosConfiguracion.PREVIEW_VACIO,
                compound="center", width=28, height=4,
            )
            return
        path = Path(ruta)
        if not path.exists():
            self._firma_digital_preview = None
            label.configure(
                image="", text=TextosConfiguracion.PREVIEW_NO_ENCONTRADA,
                compound="center", width=28, height=4,
            )
            return
        try:
            from PIL import Image, ImageTk

            with Image.open(path) as img:
                vista = img.copy()
            vista.thumbnail((220, 80))
            self._firma_digital_preview = ImageTk.PhotoImage(vista)
            label.configure(
                image=self._firma_digital_preview, text="",
                compound="center", width=220, height=80,
            )
        except Exception:
            self._firma_digital_preview = None
            label.configure(
                image="", text=TextosConfiguracion.PREVIEW_ERROR,
                compound="center", width=28, height=4,
            )

    @staticmethod
    def pendientes_multilinea(pendientes: list[tuple[str, str]]) -> str:
        agrupados: dict[str, list[str]] = {}
        for seccion, campo in pendientes:
            agrupados.setdefault(seccion, []).append(campo)
        return "\n".join(
            f"• {sec}: {', '.join(cams)}" for sec, cams in agrupados.items()
        )

    def actualizar_aviso(self, pendientes: list[tuple[str, str]]) -> None:
        label = self._config_aviso_label
        try:
            if not label.winfo_exists():
                return
        except Exception:
            return

        if pendientes:
            label.configure(
                text=(
                    TextosConfiguracion.AVISO_PREFIJO
                    + self.pendientes_multilinea(pendientes)
                )
            )
            if not self._config_aviso_visible:
                label.pack(
                    fill="x", pady=(0, 10), before=self._config_barra_pestana
                )
                self._config_aviso_visible = True
        else:
            label.pack_forget()
            self._config_aviso_visible = False

    def mostrar_mensaje(
        self, mensaje: str, tipo: str = "success", ms: int = MS_MENSAJE_TEMPORAL
    ) -> None:
        """Muestra un mensaje temporal (por defecto 5 s) sin pisar mensajes nuevos."""
        color = self.colores.get("success", "#166534")
        if tipo == "danger":
            color = self.colores.get("danger", "#dc2626")
        elif tipo == "warning":
            color = "#B45309"
        elif tipo == "muted":
            color = self.colores.get("muted", "#64748b")

        try:
            self.config_msg_var.set(mensaje)
            self.config_msg_label.configure(fg=color)
        except tk.TclError:
            return

        if self._config_msg_after_id:
            try:
                self._root_tk.after_cancel(self._config_msg_after_id)
            except Exception:
                pass

        def _limpiar() -> None:
            try:
                if self.config_msg_var.get() == mensaje:
                    self.config_msg_var.set("")
            except tk.TclError:
                pass

        self._config_msg_after_id = self._root_tk.after(ms, _limpiar)


class ConfiguracionControlador(ControladorMenuBase):
    """Controlador del menú Configuración."""

    key = TextosConfiguracion.KEY
    label = TextosConfiguracion.LABEL
    description = TextosConfiguracion.DESCRIPCION_MENU
    header = TextosConfiguracion.HEADER

    def __init__(
        self,
        *,
        modelo: ModeloConfiguracion,
        colores: dict[str, str],
        dialogos: Dialogos,
        on_estado_cambiado: Callable[[bool, list[tuple[str, str]]], None],
        establecer_estado: Callable[[str], None],
    ) -> None:
        super().__init__(colores)
        self.modelo = modelo
        self.dialogos = dialogos
        self._on_estado_cambiado = on_estado_cambiado
        self._establecer_estado = establecer_estado

    def renderizar(self, contenedor: tk.Frame) -> None:
        datos = self.modelo.cargar()
        self.vista = ConfiguracionVista(
            contenedor,
            self.colores,
            datos,
            on_guardar=self.guardar,
            on_seleccionar_firma=self.seleccionar_firma,
        )
        self.vista.actualizar_aviso(self.modelo.pendientes_seguros())

    def esta_renderizada(self) -> bool:
        return self.vista is not None and self.vista.esta_viva()

    def actualizar_aviso(self, pendientes: list[tuple[str, str]] | None = None) -> None:
        if self.vista is None or not self.vista.esta_viva():
            return
        if pendientes is None:
            pendientes = self.modelo.pendientes_seguros()
        self.vista.actualizar_aviso(pendientes)

    def mostrar_primer_pendiente(self, pendientes: list[tuple[str, str]]) -> None:
        if pendientes and self.vista is not None and self.vista.esta_viva():
            try:
                self.vista.mostrar_pestana(pendientes[0][0])
            except Exception:
                pass

    def mostrar_mensaje(
        self, mensaje: str, tipo: str = "success", ms: int = MS_MENSAJE_TEMPORAL
    ) -> None:
        if self.vista is not None and self.vista.esta_viva():
            self.vista.mostrar_mensaje(mensaje, tipo, ms=ms)

    def guardar(self) -> None:
        datos = self.vista.leer_datos()
        try:
            ruta_firma = self.modelo.guardar(datos)
        except Exception as error:
            registrar_error(error)
            self.mostrar_mensaje(
                TextosConfiguracion.GUARDAR_ERROR, "danger", ms=MS_MENSAJE_TEMPORAL
            )
            self.dialogos.error(
                TextosConfiguracion.GUARDAR_ERROR_TITULO, TextosConfiguracion.GUARDAR_ERROR
            )
            return

        self.vista.establecer_ruta_firma(ruta_firma)
        pendientes = self.modelo.pendientes_seguros()
        completa = not pendientes
        self.actualizar_aviso(pendientes)
        self._on_estado_cambiado(completa, pendientes)

        if not completa:
            self._establecer_estado(TextosConfiguracion.PARCIAL_STATUS)
            self.mostrar_mensaje(
                TextosConfiguracion.PARCIAL_MENSAJE, "warning", ms=MS_MENSAJE_TEMPORAL
            )
            self.dialogos.advertencia(
                TextosConfiguracion.PARCIAL_DIALOGO_TITULO,
                TextosConfiguracion.PARCIAL_DIALOGO_PREFIJO
                + self.vista.pendientes_multilinea(pendientes),
            )
            self.mostrar_primer_pendiente(pendientes)
            return

        self._establecer_estado(TextosConfiguracion.COMPLETA_STATUS)
        self.mostrar_mensaje(
            TextosConfiguracion.COMPLETA_MENSAJE, "success", ms=MS_MENSAJE_TEMPORAL
        )
        self.dialogos.info(
            TextosConfiguracion.COMPLETA_DIALOGO_TITULO,
            TextosConfiguracion.COMPLETA_DIALOGO_MENSAJE,
        )

    def seleccionar_firma(self) -> None:
        ruta = self.dialogos.elegir_imagen(
            TextosConfiguracion.DIALOGO_FIRMA_TITULO,
            TextosConfiguracion.DIALOGO_FIRMA_FILETYPES,
        )
        if not ruta or self.vista is None:
            return

        resultado = self.modelo.procesar_firma_seleccionada(ruta)
        if resultado.error:
            self.mostrar_mensaje(
                TextosConfiguracion.FIRMA_ERROR_PROCESO.format(error=resultado.error),
                "danger",
            )
        self.vista.establecer_ruta_firma(
            resultado.ruta, ruta_var_original=ruta
        )
        if resultado.accion != "original":
            mensaje = TextosConfiguracion.FIRMA_ACCIONES.get(
                resultado.accion, TextosConfiguracion.FIRMA_CARGADA_DEFAULT
            )
            self.mostrar_mensaje(mensaje, "success")
