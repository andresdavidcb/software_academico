"""Menú Configuración: Modelo, Vista y Controlador (patrón MVC).

Agrupa los datos institucionales, las credenciales de SIMAT/SGES/Humano en línea
y la firma digital con IA. El bloqueo de los demás menús se consulta desde aquí a
través de ``ModeloConfiguracion.pendientes_seguros()``.
"""

from __future__ import annotations

import threading
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk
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
    ConfiguracionInstitucion,
    CredencialesPortal,
    evaluar_pendientes_configuracion,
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

# Nombre fijo de la firma ya procesada dentro de la carpeta ``modelo/``.
ARCHIVO_FIRMA = "firma_digital.png"

# Intervalo de refresco de la barra de progreso (milisegundos).
MS_ANIMACION = 100
# Tramo de la barra mientras se cargan la imagen y las librerías de IA.
PROGRESO_CARGA = (0.0, 20.0)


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

    def __init__(self, fabrica_hilo: Callable[..., Any] | None = None) -> None:
        self._fabrica_hilo = fabrica_hilo if fabrica_hilo is not None else threading.Thread

    def pendientes_seguros(self) -> list[tuple[str, str]]:
        try:
            return obtener_pendientes_configuracion()
        except Exception:
            return [TextosMenuPrincipal.PENDIENTE_LECTURA_FALLIDA]

    def esta_completa_seguro(self) -> bool:
        return not self.pendientes_seguros()

    @staticmethod
    def pendientes_formulario(datos: DatosConfiguracion) -> list[tuple[str, str]]:
        """Campos sin diligenciar en pantalla, con las mismas reglas que lo guardado."""
        ruta = datos.firma_digital.strip()
        firma_existe = bool(ruta) and (
            Path(ruta).is_file() or (ruta_carpeta_modelo() / Path(ruta).name).is_file()
        )
        return evaluar_pendientes_configuracion(
            ConfiguracionInstitucion(
                datos.nombre_institucion,
                datos.documento_identificacion,
                datos.nombre_rector,
                datos.firma_digital,
            ),
            {
                "SIMAT": CredencialesPortal(
                    "SIMAT", "", datos.simat_usuario, datos.simat_contrasena
                ),
                "SGES": CredencialesPortal(
                    "SGES", datos.sges_url, datos.sges_usuario, datos.sges_contrasena
                ),
                "HUMANO": CredencialesPortal(
                    "HUMANO", "", datos.humano_usuario, datos.humano_contrasena
                ),
            },
            firma_existe=firma_existe,
        )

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
            firma_digital=(config.firma_digital if config else "") or self._firma_en_modelo(),
            simat_usuario=(cred_simat.usuario if cred_simat else "") or "",
            simat_contrasena=(cred_simat.contrasena if cred_simat else "") or "",
            sges_url=((cred_sges.url if cred_sges else "") or "").strip(),
            sges_usuario=(cred_sges.usuario if cred_sges else "") or "",
            sges_contrasena=(cred_sges.contrasena if cred_sges else "") or "",
            humano_usuario=(cred_humano.usuario if cred_humano else "") or "",
            humano_contrasena=(cred_humano.contrasena if cred_humano else "") or "",
        )

    @staticmethod
    def _firma_en_modelo() -> str:
        """Firma ya procesada aunque la aplicación se cerrara antes de Guardar."""
        ruta = ruta_carpeta_modelo() / ARCHIVO_FIRMA
        return str(ruta) if ruta.is_file() else ""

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
        destino = ruta_carpeta_modelo() / ARCHIVO_FIRMA
        try:
            if origen.resolve() == destino.resolve():
                return str(destino)
        except Exception:
            pass

        from simat.imagenes import convertir_imagen_a_png

        convertir_imagen_a_png(origen, destino, quitar_fondo=False, recortar=True)
        return str(destino)

    @staticmethod
    def procesar_firma_seleccionada(
        ruta: str, al_avanzar: Callable[[float, float], None] | None = None
    ) -> ResultadoFirma:
        """Quita fondo, recorta y guarda la firma en ``modelo/`` al elegir la imagen."""
        try:
            from simat.imagenes import procesar_imagen_seleccionada

            tmp_dir = ruta_carpeta_modelo() / ".tmp"
            destino_tmp = tmp_dir / "firma_digital_seleccionada.png"
            procesada, info = procesar_imagen_seleccionada(
                ruta, destino_tmp, al_avanzar=al_avanzar
            )
            # Se reemplaza de una vez: si algo falla, la firma anterior sigue intacta.
            destino = Path(procesada).replace(ruta_carpeta_modelo() / ARCHIVO_FIRMA)
            return ResultadoFirma(
                ruta=str(destino),
                accion=str(info.get("accion") or "procesada"),
            )
        except Exception as error:
            # Si falla el procesamiento IA conservamos la original para no bloquear.
            return ResultadoFirma(ruta=ruta, accion="original", error=str(error))

    def procesar_firma_async(
        self,
        ruta: str,
        *,
        programar_ui: Callable[[Callable[[], None]], None],
        al_avanzar: Callable[[float, float], None],
        al_terminar: Callable[[ResultadoFirma], None],
    ) -> None:
        """Procesa la firma en un hilo para que la ventana siga respondiendo.

        Los callbacks se agendan en el hilo principal mediante ``programar_ui``.
        """

        def _avisar(desde: float, hasta: float) -> None:
            programar_ui(lambda: al_avanzar(desde, hasta))

        def _trabajo() -> None:
            _avisar(*PROGRESO_CARGA)
            resultado = self.procesar_firma_seleccionada(ruta, _avisar)
            programar_ui(lambda: al_terminar(resultado))

        self._fabrica_hilo(target=_trabajo, daemon=True).start()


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
        on_cambio: Callable[[], None],
    ) -> None:
        self.colores = colores
        self._root_tk = contenedor.winfo_toplevel()
        self._on_cambio = on_cambio
        self._lista = False
        # Guardar no se incluye: estar desactivado no significa "proceso en ejecución".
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
            disabledforeground="#475569",
            relief="flat",
            bd=0,
            padx=16,
            pady=10,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self.btn_guardar.pack(side="left")
        self.btn_guardar_config = self.btn_guardar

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

        self.pestanas = BarraPestanas(contenido, colores, al_mostrar=self._notificar_cambio)
        self._crear_pestanas(datos, on_seleccionar_firma)
        self.mostrar_pestana(TextosConfiguracion.TAB_INSTITUCION)
        self._observar_campos()
        self._lista = True

    def _observar_campos(self) -> None:
        """Avisa al controlador cada vez que cambia el texto de un campo."""
        self._variables: list[tk.StringVar] = []
        for campo in (
            self.cfg_nombre_institucion,
            self.cfg_documento_institucion,
            self.cfg_nombre_rector,
            self.cfg_simat_usuario,
            self.cfg_simat_contrasena,
            self.cfg_sges_url,
            self.cfg_sges_usuario,
            self.cfg_sges_contrasena,
            self.cfg_humano_usuario,
            self.cfg_humano_contrasena,
        ):
            variable = tk.StringVar(value=campo.get())
            campo.configure(textvariable=variable)
            variable.trace_add("write", lambda *_: self._notificar_cambio())
            self._variables.append(variable)

    def _notificar_cambio(self) -> None:
        if self._lista:
            self._on_cambio()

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
        # La fila crece con la firma: el campo debe seguir pegado a su etiqueta.
        self.cfg_nombre_rector.grid_configure(sticky="new")

        # Firma digital (sin mostrar el nombre/ruta del archivo en pantalla)
        # Título y botón en la misma línea: así la imagen cabe en ventanas pequeñas.
        cabecera_firma = tk.Frame(f_inst, bg=colores["card_soft"])
        cabecera_firma.grid(row=2, column=1, sticky="w", padx=(0, 16), pady=(0, 4))
        tk.Label(
            cabecera_firma,
            text=TextosConfiguracion.FIRMA_DIGITAL,
            bg=colores["card_soft"],
            fg=colores["text"],
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(0, 12))
        marco_firma = tk.Frame(f_inst, bg=colores["card_soft"])
        marco_firma.grid(row=3, column=1, sticky="nw", padx=(0, 16), pady=(0, 10))
        self._firma_digital_ruta = datos.firma_digital or ""
        self._firma_digital_preview = None
        self.cfg_firma_digital_var = tk.StringVar(
            value=self._ruta_firma_visible(self._firma_digital_ruta)
        )
        self.btn_seleccionar_firma = tk.Button(
            cabecera_firma,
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
            pady=4,
            cursor="hand2",
        )
        self.btn_seleccionar_firma.pack(side="left")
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
        self._firma_preview_label.grid(row=0, column=0, sticky="w")
        self.actualizar_preview_firma(self._firma_digital_ruta)

        # Barra de progreso: ocupa el lugar de la vista previa mientras se procesa.
        self._marco_progreso = tk.Frame(
            marco_firma,
            bg=colores["white"],
            highlightthickness=1,
            highlightbackground=colores["border"],
            padx=12,
        )
        self._marco_progreso.grid(row=0, column=0, sticky="nsew")
        self._marco_progreso.grid_propagate(False)
        self._marco_progreso.pack_propagate(False)
        self._progreso_var = tk.StringVar(value="")
        self._progreso_valor = 0.0
        self._progreso_tope = 0.0
        self._progreso_after_id: str | None = None
        tk.Label(
            self._marco_progreso,
            textvariable=self._progreso_var,
            bg=colores["white"],
            fg=colores["text"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(14, 6))
        self._barra_progreso = ttk.Progressbar(
            self._marco_progreso, mode="determinate", maximum=100
        )
        self._barra_progreso.pack(fill="x")
        self._marco_progreso.grid_remove()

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

    def bloquear_pestanas(self, nombres: set[str]) -> None:
        for nombre in TextosConfiguracion.TABS:
            self.pestanas.bloquear(nombre, nombre in nombres)

    def habilitar_guardar(self, habilitado: bool) -> None:
        self.btn_guardar.configure(
            state=tk.NORMAL if habilitado else tk.DISABLED,
            bg=self.colores["primary"] if habilitado else "#CBD5E1",
            cursor="hand2" if habilitado else "arrow",
        )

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

    # ------------------- Progreso del procesado de la firma ------------------- #

    def iniciar_progreso_firma(self) -> None:
        """Muestra la barra sobre la vista previa y evita acciones simultáneas."""
        self._progreso_valor = 0.0
        self._progreso_tope = 0.0
        self.btn_seleccionar_firma.configure(state=tk.DISABLED)
        self.habilitar_guardar(False)
        self._marco_progreso.grid()
        self._pintar_progreso()
        self._animar_progreso()

    def avanzar_progreso_firma(self, desde: float, hasta: float) -> None:
        """Sitúa la barra en ``desde``; se acercará a ``hasta`` mientras dure la fase."""
        self._progreso_valor = max(self._progreso_valor, float(desde))
        self._progreso_tope = float(hasta)
        self._pintar_progreso()

    def terminar_progreso_firma(self) -> None:
        if self._progreso_after_id:
            self._root_tk.after_cancel(self._progreso_after_id)
            self._progreso_after_id = None
        self._marco_progreso.grid_remove()
        self.btn_seleccionar_firma.configure(state=tk.NORMAL)

    def _pintar_progreso(self) -> None:
        self._barra_progreso.configure(value=self._progreso_valor)
        self._progreso_var.set(
            TextosConfiguracion.FIRMA_PROGRESO.format(porcentaje=int(self._progreso_valor))
        )

    def _animar_progreso(self) -> None:
        """Avanza poco a poco dentro de la fase para que se note que sigue trabajando."""
        if not self.esta_viva():
            return
        falta = max(0.0, self._progreso_tope - self._progreso_valor)
        self._progreso_valor += falta * 0.06
        self._pintar_progreso()
        self._progreso_after_id = self._root_tk.after(MS_ANIMACION, self._animar_progreso)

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
        programar_ui: Callable[[Callable[[], None]], None],
    ) -> None:
        super().__init__(colores)
        self.modelo = modelo
        self.dialogos = dialogos
        self._on_estado_cambiado = on_estado_cambiado
        self._establecer_estado = establecer_estado
        self._programar_ui = programar_ui
        self.procesando_firma = False
        self._pestanas_guardadas: set[str] = set()

    def renderizar(self, contenedor: tk.Frame) -> None:
        datos = self.modelo.cargar()
        self.vista = ConfiguracionVista(
            contenedor,
            self.colores,
            datos,
            on_guardar=self.guardar,
            on_seleccionar_firma=self.seleccionar_firma,
            on_cambio=self.revisar_formulario,
        )
        pendientes = self.modelo.pendientes_seguros()
        self._aplicar_bloqueos(pendientes)
        if pendientes:
            self.mostrar_aviso_bloqueo()

    def _aplicar_bloqueos(self, pendientes: list[tuple[str, str]]) -> None:
        """Sin datos institucionales guardados no se pasa a las demás pestañas."""
        secciones = {seccion for seccion, _ in pendientes}
        self._pestanas_guardadas = set(TextosConfiguracion.TABS) - secciones
        institucion = TextosConfiguracion.TAB_INSTITUCION
        self.vista.bloquear_pestanas(
            set(TextosConfiguracion.TABS) - {institucion}
            if institucion in secciones else set()
        )
        self.revisar_formulario()

    def revisar_formulario(self) -> None:
        """Activa Guardar solo si no hay campos vacíos en la pestaña abierta.

        También cuentan las pestañas ya guardadas, para no borrar datos que estaban
        completos; las que aún no se han diligenciado se guardan más adelante.
        """
        if self.procesando_firma:
            return
        vacias = {
            seccion
            for seccion, _ in self.modelo.pendientes_formulario(self.vista.leer_datos())
        }
        revisar = {self.vista.pestana_activa()} | self._pestanas_guardadas
        self.vista.habilitar_guardar(not vacias & revisar)

    def esta_renderizada(self) -> bool:
        return self.vista is not None and self.vista.esta_viva()

    def mostrar_aviso_bloqueo(self) -> None:
        """Aviso breve de datos pendientes; desaparece solo a los 5 segundos."""
        self.mostrar_mensaje(
            TextosMenuPrincipal.AVISO_BLOQUEADO, "warning", ms=MS_MENSAJE_TEMPORAL
        )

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
        self._aplicar_bloqueos(pendientes)
        self._on_estado_cambiado(completa, pendientes)

        if not completa:
            self._establecer_estado(TextosConfiguracion.PARCIAL_STATUS)
            self.mostrar_mensaje(
                TextosConfiguracion.PARCIAL_MENSAJE.format(seccion=pendientes[0][0]),
                "success",
                ms=MS_MENSAJE_TEMPORAL,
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
        if not ruta or self.vista is None or self.procesando_firma:
            return

        self.procesando_firma = True
        self._establecer_estado(TextosConfiguracion.FIRMA_PROCESANDO_STATUS)
        self.vista.iniciar_progreso_firma()
        self.modelo.procesar_firma_async(
            ruta,
            programar_ui=self._programar_ui,
            al_avanzar=self.vista.avanzar_progreso_firma,
            al_terminar=lambda resultado: self._firma_procesada(ruta, resultado),
        )

    def _firma_procesada(self, ruta: str, resultado: ResultadoFirma) -> None:
        self.procesando_firma = False
        self.vista.terminar_progreso_firma()
        self._establecer_estado(TextosConfiguracion.FIRMA_TERMINADA_STATUS)
        if resultado.error:
            self.mostrar_mensaje(
                TextosConfiguracion.FIRMA_ERROR_PROCESO.format(error=resultado.error),
                "danger",
            )
        self.vista.establecer_ruta_firma(
            resultado.ruta, ruta_var_original=ruta
        )
        self.revisar_formulario()
        if resultado.accion != "original":
            mensaje = TextosConfiguracion.FIRMA_ACCIONES.get(
                resultado.accion, TextosConfiguracion.FIRMA_CARGADA_DEFAULT
            )
            self.mostrar_mensaje(mensaje, "success")
