"""Capa de Modelo: autenticación, sesión y ejecución de procesos de EduSync.

No importa Tkinter ni construye widgets. Encapsula el acceso a ``simat.auth`` y
``simat.estado`` y ejecuta los procesos en hilos de segundo plano, notificando al
controlador mediante callbacks que se programan en el hilo principal de la UI.
"""

from __future__ import annotations

import sys
import threading
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from simat import sesion_guardada
from simat.auth import (
    AccesoDenegadoError,
    AuthError,
    SesionServidor,
    UsuarioApp,
    autenticar_usuario,
    consultar_acceso,
    usuario_de_sesion,
)
from simat.estado import (
    formatear_fecha_estado,
    marcar_proceso_completado,
    obtener_estado_procesos,
)
from simat.proceso import ProcesoError


def registrar_error(error: BaseException) -> None:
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


class CuentaInhabilitadaError(RuntimeError):
    """El usuario existe pero su estado en la BD no es activo."""


@dataclass(frozen=True)
class UsuarioSesion:
    """Datos del usuario autenticado en la sesión actual."""

    nombre: str
    rol: str = ""
    servidor: SesionServidor | None = field(default=None, repr=False, compare=False)

    @property
    def es_superadmin(self) -> bool:
        return self.rol == "superadmin"


class ModeloAutenticacion:
    """Valida credenciales contra la BD central (Supabase) y estado activo."""

    def autenticar(self, usuario: str, contrasena: str) -> UsuarioSesion:
        usuario_db = autenticar_usuario((usuario or "").strip(), contrasena or "")
        if str(usuario_db.estado).strip().lower() not in {"active", "activo"}:
            raise CuentaInhabilitadaError(usuario_db.username)
        if isinstance(usuario_db.sesion, SesionServidor):
            self._recordar(sesion_guardada.guardar, *usuario_db.sesion.tokens)
            self._mantener_guardada(usuario_db.sesion)
        return self._sesion_de(usuario_db)

    def hay_sesion_guardada(self) -> bool:
        try:
            return sesion_guardada.obtener() is not None
        except Exception as error:
            registrar_error(error)
            return False

    def restaurar(self) -> UsuarioSesion | None:
        """Entra con la sesión guardada, si el servidor confirma que sigue vigente.

        Si la cuenta ya no tiene acceso, la olvida. Si solo falló la conexión, la conserva.
        """
        tokens = sesion_guardada.obtener()
        if tokens is None:
            return None
        servidor = SesionServidor(*tokens)
        self._mantener_guardada(servidor)
        try:
            return self._sesion_de(usuario_de_sesion(servidor))
        except AccesoDenegadoError:
            self.olvidar()
            raise

    def olvidar(self) -> None:
        """Borra la sesión guardada: la próxima vez se pedirá la contraseña."""
        self._recordar(sesion_guardada.borrar)

    @staticmethod
    def _sesion_de(usuario: UsuarioApp) -> UsuarioSesion:
        return UsuarioSesion(
            nombre=usuario.username, rol=usuario.rol or "", servidor=usuario.sesion
        )

    def _mantener_guardada(self, servidor: SesionServidor) -> None:
        servidor.al_renovar = lambda *tokens: self._recordar(
            sesion_guardada.actualizar, *tokens
        )

    @staticmethod
    def _recordar(accion: Callable[..., None], *datos: str) -> None:
        # No poder recordar la sesión no debe impedir el uso de la aplicación.
        try:
            accion(*datos)
        except Exception as error:
            registrar_error(error)


class ModeloProcesos:
    """Mantiene los estados de procesos por usuario y los ejecuta en hilos.

    El diccionario ``self.estados`` se muta siempre en el sitio (``clear``/``update``
    o asignación por clave) para que quienes lo referencien vean los cambios en vivo.
    """

    def __init__(self, fabrica_hilo: Callable[..., Any] | None = None) -> None:
        self.estados: dict[str, dict[str, Any]] = {}
        # Sesión con la que se comprueba la cuenta antes de cada proceso.
        self.sesion: SesionServidor | None = None
        self._fabrica_hilo = fabrica_hilo if fabrica_hilo is not None else threading.Thread

    def cargar_estados(self, usuario: str) -> None:
        self.estados.clear()
        try:
            self.estados.update(obtener_estado_procesos(usuario))
        except Exception:
            # Igual que antes: si no se puede leer estado previo, se inicia vacío.
            self.estados.clear()

    def limpiar_estados(self) -> None:
        self.estados.clear()

    def estado(self, proceso_id: str) -> tuple[bool, str]:
        """Devuelve ``(completado, ultima_ejecucion_formateada)`` de un proceso."""
        info = self.estados.get(proceso_id) or {}
        completado = bool(info.get("completado"))
        fecha = formatear_fecha_estado(str(info.get("ultima_ejecucion") or ""))
        return completado, fecha

    def ya_realizado(self, proceso_id: str) -> bool:
        return self.estado(proceso_id)[0]

    def marcar_completado(self, usuario: str, proceso_id: str) -> None:
        try:
            registro = marcar_proceso_completado(usuario, proceso_id)
            self.estados[proceso_id] = registro
        except Exception as error:
            registrar_error(error)

    def ejecutar_async(
        self,
        proceso: object,
        *,
        proceso_id: str | None,
        programar_ui: Callable[[Callable[[], None]], None],
        al_exito: Callable[[str | None], None],
        al_error: Callable[..., None],
        al_finalizar: Callable[[], None],
        al_sin_acceso: Callable[[AuthError], None],
    ) -> None:
        """Lanza ``proceso.ejecutar(esperar_enter=False)`` en un hilo daemon.

        Antes comprueba en el servidor que la cuenta siga vigente. Si no lo está, o no
        se puede comprobar, el proceso no se ejecuta y se llama a ``al_sin_acceso``.

        ``programar_ui`` recibe un callback y lo agenda en el hilo principal de la
        interfaz (por ejemplo ``lambda cb: ventana.after(0, cb)``).
        """

        sesion = self.sesion

        def _trabajo() -> None:
            try:
                if sesion is None:
                    raise AccesoDenegadoError("Inicia sesión para ejecutar procesos.")
                consultar_acceso(sesion)
            except AuthError as error:
                rechazo = error
                programar_ui(al_finalizar)
                programar_ui(lambda: al_sin_acceso(rechazo))
                return
            except Exception as error:
                registrar_error(error)
                programar_ui(al_error)
                programar_ui(al_finalizar)
                return
            try:
                proceso.ejecutar(esperar_enter=False)  # type: ignore[attr-defined]
            except ProcesoError as error:
                registrar_error(error)
                motivo = str(error)
                programar_ui(lambda: al_error(motivo))
            except (Exception, SystemExit) as error:
                registrar_error(error)
                programar_ui(al_error)
            else:
                programar_ui(lambda: al_exito(proceso_id))
            finally:
                programar_ui(al_finalizar)

        self._fabrica_hilo(target=_trabajo, daemon=True).start()


__all__ = [
    "AccesoDenegadoError",
    "AuthError",
    "CuentaInhabilitadaError",
    "ModeloAutenticacion",
    "ModeloProcesos",
    "UsuarioSesion",
    "registrar_error",
]
