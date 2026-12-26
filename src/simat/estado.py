from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from simat.entorno import cargar_env


def _base_datos_dir() -> Path:
    # Preferir APPDATA en Windows; fallback a carpeta junto al exe/proyecto.
    appdata = os.getenv("APPDATA")
    if appdata:
        return Path(appdata) / "EduSync"
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def ruta_estado_procesos() -> Path:
    cargar_env()
    override = (os.getenv("EDUSYNC_STATE_DIR") or "").strip()
    base = Path(override) if override else _base_datos_dir()
    return base / "estado_procesos.json"


def _clave_usuario(usuario: str) -> str:
    return (usuario or "").strip().lower() or "__anon__"


def _cargar_todo() -> dict[str, Any]:
    ruta = ruta_estado_procesos()
    try:
        if ruta.is_file():
            data = json.loads(ruta.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"version": 1, "usuarios": {}}


def _guardar_todo(data: dict[str, Any]) -> None:
    ruta = ruta_estado_procesos()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ruta)


def obtener_estado_procesos(usuario: str) -> dict[str, dict[str, Any]]:
    data = _cargar_todo()
    usuarios = data.get("usuarios")
    if not isinstance(usuarios, dict):
        return {}
    info = usuarios.get(_clave_usuario(usuario))
    if not isinstance(info, dict):
        return {}
    procesos = info.get("procesos")
    if not isinstance(procesos, dict):
        return {}
    # copia superficial segura
    resultado: dict[str, dict[str, Any]] = {}
    for k, v in procesos.items():
        if isinstance(k, str) and isinstance(v, dict):
            resultado[k] = dict(v)
    return resultado


def marcar_proceso_completado(usuario: str, proceso_id: str) -> dict[str, Any]:
    data = _cargar_todo()
    usuarios = data.setdefault("usuarios", {})
    if not isinstance(usuarios, dict):
        usuarios = {}
        data["usuarios"] = usuarios
    clave = _clave_usuario(usuario)
    info = usuarios.setdefault(clave, {"procesos": {}})
    if not isinstance(info, dict):
        info = {"procesos": {}}
        usuarios[clave] = info
    procesos = info.setdefault("procesos", {})
    if not isinstance(procesos, dict):
        procesos = {}
        info["procesos"] = procesos

    registro = procesos.get(proceso_id)
    if not isinstance(registro, dict):
        registro = {}
    registro["completado"] = True
    registro["ultima_ejecucion"] = datetime.now().isoformat(timespec="seconds")
    registro["usuario"] = (usuario or "").strip()
    procesos[proceso_id] = registro
    _guardar_todo(data)
    return dict(registro)


def proceso_completado(usuario: str, proceso_id: str) -> dict[str, Any] | None:
    procesos = obtener_estado_procesos(usuario)
    registro = procesos.get(proceso_id)
    if isinstance(registro, dict) and registro.get("completado"):
        return registro
    return None


def formatear_fecha_estado(valor: str | None) -> str:
    if not valor:
        return ""
    try:
        dt = datetime.fromisoformat(str(valor))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(valor)
