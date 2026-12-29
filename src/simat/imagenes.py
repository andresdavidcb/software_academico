"""Utilidades para cargar y convertir imágenes.

Este módulo centraliza la lectura de imágenes y su conversión a PNG para que
otras pantallas/procesos (firma digital, logos, etc.) reutilicen la misma lógica.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Union

from PIL import Image

RutaLike = Union[str, Path]

# Umbral de transparencia para considerar que una imagen "ya tiene fondo removido".
# (porcentaje de píxeles con alfa < 255)
UMBRAL_TRANSPARENCIA_FONDO = 0.01


def cargar_imagen(ruta: RutaLike) -> Image.Image:
    """Carga una imagen desde disco y devuelve una copia en memoria."""
    origen = Path(ruta)
    if not origen.exists():
        raise FileNotFoundError(f"No se encontró la imagen: {origen}")
    with Image.open(origen) as img:
        return img.copy()


def porcentaje_pixeles_transparentes(imagen: Image.Image) -> float:
    """Retorna el porcentaje (0-100) de píxeles con transparencia (alfa < 255)."""
    img = imagen
    if img.mode == "P":
        info = img.info or {}
        if "transparency" not in info:
            return 0.0
        img = img.convert("RGBA")

    if img.mode not in ("RGBA", "LA"):
        return 0.0

    alfa = img.getchannel("A")
    # Histograma de 256 niveles: 0..254 son transparentes/parciales.
    hist = alfa.histogram()
    total = sum(hist) or 1
    transparentes = sum(hist[:255])
    return (transparentes / total) * 100.0


def tiene_fondo_transparente(
    imagen: Image.Image,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> bool:
    """Indica si la imagen ya tiene fondo transparente/removido.

    Regla:
    - JPG/JPEG no traen canal alfa útil: se consideran sin transparencia.
    - PNG (u otros con alfa): se evalúa el porcentaje de píxeles transparentes.
      Si supera el umbral, se considera que ya tiene fondo removido.
    """
    return porcentaje_pixeles_transparentes(imagen) >= float(umbral_porcentaje)


def _quitar_fondo_claro_local(imagen: Image.Image) -> Image.Image:
    """Fallback sin IA: elimina fondo claro/blanco por umbral.

    Se usa cuando rembg no está disponible en el Python actual ni en un Python
    externo. Funciona bien para firmas oscuras sobre fondo claro (JPG escaneado).
    """
    img = imagen.convert("RGBA")
    pixeles = img.load()
    ancho, alto = img.size
    for y in range(alto):
        for x in range(ancho):
            r, g, b, a = pixeles[x, y]
            brillo = (r + g + b) / 3
            saturacion = max(r, g, b) - min(r, g, b)
            # Fondo blanco/gris claro -> transparente.
            if brillo >= 245 and saturacion <= 25:
                pixeles[x, y] = (r, g, b, 0)
            # Bordes claros -> semitransparentes para suavizar.
            elif brillo >= 230 and saturacion <= 35:
                alfa = int(max(0, min(255, (245 - brillo) * 12)))
                pixeles[x, y] = (r, g, b, min(a, alfa))
    return img


def recortar_a_contenido(imagen: Image.Image, margen: int = 2) -> Image.Image:
    """Recorta la imagen al área visible (contenido no transparente).

    Si la imagen no tiene transparencia o no se detecta caja visible, se retorna
    una copia sin cambios (aparte de asegurar RGBA cuando aplique).
    """
    img = imagen.convert("RGBA") if imagen.mode != "RGBA" else imagen.copy()
    alfa = img.getchannel("A")
    bbox = alfa.getbbox()  # área no totalmente transparente
    if not bbox:
        return img

    izquierda, arriba, derecha, abajo = bbox
    izquierda = max(0, izquierda - margen)
    arriba = max(0, arriba - margen)
    derecha = min(img.width, derecha + margen)
    abajo = min(img.height, abajo + margen)
    return img.crop((izquierda, arriba, derecha, abajo))


def _comandos_python_rembg() -> list[list[str]]:
    """Comandos candidatos para ejecutar rembg en un Python externo (opción 2)."""
    candidatos: list[list[str]] = []

    # Permite forzar un intérprete específico con rembg instalado.
    configurado = (os.environ.get("EDUSYNC_REMBG_PYTHON") or "").strip()
    if configurado:
        candidatos.append([configurado])

    if os.name == "nt":
        # Windows: launcher oficial.
        for version in ("3.13", "3.12", "3.11"):
            candidatos.append(["py", f"-{version}"])
        candidatos.append(["py", "-3"])

    for nombre in ("python3.13", "python3.12", "python3.11", "python3", "python"):
        ruta = shutil.which(nombre)
        if ruta:
            candidatos.append([ruta])

    # Evitar usar el mismo intérprete que ya falló localmente.
    actual = str(Path(sys.executable).resolve())
    unicos: list[list[str]] = []
    vistos: set[tuple[str, ...]] = set()
    for cmd in candidatos:
        clave = tuple(cmd)
        if clave in vistos:
            continue
        vistos.add(clave)
        # Si el comando es una ruta directa al mismo ejecutable, omitir.
        if len(cmd) == 1:
            try:
                if str(Path(cmd[0]).resolve()) == actual:
                    continue
            except Exception:
                pass
        unicos.append(cmd)
    return unicos


def _quitar_fondo_con_ia_subprocess(imagen: Image.Image) -> Image.Image:
    """Quita fondo usando rembg en otro intérprete Python (puente opción 2)."""
    errores: list[str] = []
    with tempfile.TemporaryDirectory(prefix="edusync_rembg_") as tmp:
        tmp_dir = Path(tmp)
        entrada = tmp_dir / "entrada.png"
        salida = tmp_dir / "salida.png"
        script = tmp_dir / "run_rembg.py"
        imagen.convert("RGBA").save(entrada, format="PNG")
        script.write_text(
            """
from pathlib import Path
import sys
from PIL import Image
from rembg import remove

entrada = Path(sys.argv[1])
salida = Path(sys.argv[2])
with Image.open(entrada) as img:
    resultado = remove(img.convert('RGBA'))
if isinstance(resultado, Image.Image):
    resultado.save(salida, format='PNG')
else:
    salida.write_bytes(resultado)
""".strip(),
            encoding="utf-8",
        )

        for cmd in _comandos_python_rembg():
            try:
                proc = subprocess.run(
                    [*cmd, str(script), str(entrada), str(salida)],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )
            except Exception as exc:
                errores.append(f"{' '.join(cmd)}: {exc}")
                continue

            if proc.returncode == 0 and salida.exists():
                with Image.open(salida) as img:
                    return img.copy()

            detalle = (proc.stderr or proc.stdout or "").strip()
            detalle = detalle.splitlines()[-1] if detalle else f"código {proc.returncode}"
            errores.append(f"{' '.join(cmd)}: {detalle}")

    # Fallback local (sin IA) si no hay Python externo con rembg disponible.
    # Evita bloquear la carga de JPG/firma por falta de backend.
    try:
        return _quitar_fondo_claro_local(imagen)
    except Exception as exc:
        errores.append(f"fallback_local: {exc}")

    raise RuntimeError(
        "No se pudo quitar el fondo con IA. Instala rembg[cpu] en Python 3.12/3.13 "
        "y configura EDUSYNC_REMBG_PYTHON, o usa un Python compatible. "
        + (" | ".join(errores[-3:]) if errores else "")
    )


def quitar_fondo_con_ia(imagen: Image.Image) -> Image.Image:
    """Quita el fondo con IA usando `rembg`.

    Se usa cuando la imagen no tiene fondo transparente (típicamente JPG/JPEG,
    o PNG sin transparencia real).

    Estrategia (opción 2):
    1. Intentar `rembg` en el Python actual.
    2. Si falla (ej. Python 3.15 sin onnxruntime), ejecutar rembg en otro
       intérprete compatible vía subprocess.
    """
    try:
        from rembg import remove  # type: ignore

        resultado = remove(imagen)
        # rembg puede devolver PIL.Image o bytes según versión/entrada.
        if isinstance(resultado, Image.Image):
            return resultado
        if isinstance(resultado, (bytes, bytearray)):
            from io import BytesIO

            with Image.open(BytesIO(resultado)) as img:
                return img.copy()
        # Fallback defensivo.
        return Image.fromarray(resultado)  # type: ignore[arg-type]
    except BaseException:
        # Opción 2: puente a un Python externo con rembg+onnxruntime funcional.
        # rembg puede llamar sys.exit() cuando no hay backend onnxruntime.
        return _quitar_fondo_con_ia_subprocess(imagen)


def quitar_fondo_si_es_necesario(
    imagen: Image.Image,
    *,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> Image.Image:
    """Quita el fondo con IA solo cuando la imagen no tiene transparencia.

    Si ya trae fondo transparente/removido, se devuelve tal cual.
    """
    if tiene_fondo_transparente(imagen, umbral_porcentaje=umbral_porcentaje):
        return imagen
    return quitar_fondo_con_ia(imagen)


def preparar_imagen_png(
    ruta: RutaLike,
    *,
    quitar_fondo: bool = False,
    recortar: bool = True,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> Image.Image:
    """Carga una imagen y la deja lista como PNG (RGBA).

    - Convierte a PNG/RGBA.
    - Si `quitar_fondo` es True, aplica eliminación de fondo por IA solo cuando
      la imagen no tenga transparencia previa.
    - Si `recortar` es True, recorta al área visible de la firma.
    """
    imagen = cargar_imagen(ruta)

    if quitar_fondo:
        imagen = quitar_fondo_si_es_necesario(imagen, umbral_porcentaje=umbral_porcentaje)

    if imagen.mode != "RGBA":
        imagen = imagen.convert("RGBA")

    if recortar:
        imagen = recortar_a_contenido(imagen)

    return imagen


def procesar_imagen_seleccionada(
    ruta: RutaLike,
    destino: RutaLike,
    *,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> tuple[Path, dict[str, object]]:
    """Procesa una imagen al seleccionarla en la UI.

    Reglas:
    - JPG/JPEG (o imagen sin transparencia): quita fondo con IA y recorta.
    - PNG con transparencia real (fondo ya removido): NO altera el contenido,
      solo recorta al ancho/alto donde está la firma.

    Devuelve (ruta_destino, metadata).
    """
    origen = Path(ruta)
    imagen = cargar_imagen(origen)
    formato = (imagen.format or origen.suffix.replace(".", "")).upper()
    transparencia_pct = porcentaje_pixeles_transparentes(imagen)
    ya_transparente = transparencia_pct >= float(umbral_porcentaje)

    if ya_transparente:
        # No alterar imagen: solo recortar al contenido visible.
        resultado = recortar_a_contenido(imagen.convert("RGBA"))
        accion = "recortada"
    else:
        # Siempre remover fondo cuando no hay transparencia (incluye JPG/JPEG).
        resultado = quitar_fondo_con_ia(imagen)
        if resultado.mode != "RGBA":
            resultado = resultado.convert("RGBA")
        resultado = recortar_a_contenido(resultado)
        accion = "fondo_removido"

    ruta_destino = guardar_imagen_png(resultado, destino)
    return ruta_destino, {
        "formato_origen": formato,
        "transparencia_pct": round(transparencia_pct, 4),
        "ya_transparente": ya_transparente,
        "accion": accion,
    }


def guardar_imagen_png(imagen: Image.Image, destino: RutaLike) -> Path:
    """Guarda una imagen como PNG en la ruta indicada."""
    ruta_destino = Path(destino)
    ruta_destino.parent.mkdir(parents=True, exist_ok=True)
    img = imagen
    if img.mode not in ("RGB", "RGBA", "L", "LA"):
        img = img.convert("RGBA")
    img.save(ruta_destino, format="PNG")
    return ruta_destino


def convertir_imagen_a_png(
    origen: RutaLike,
    destino: RutaLike,
    *,
    quitar_fondo: bool = False,
    recortar: bool = True,
) -> Path:
    """Carga una imagen, opcionalmente quita fondo, y la guarda como PNG."""
    imagen = preparar_imagen_png(origen, quitar_fondo=quitar_fondo, recortar=recortar)
    return guardar_imagen_png(imagen, destino)
