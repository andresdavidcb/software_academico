"""Utilidades para cargar y convertir imágenes (extracción de firma digital).

Este módulo centraliza la lectura de imágenes y su conversión a PNG para que
otras pantallas/procesos (firma digital, logos, etc.) reutilicen la misma lógica.

Pipeline de extracción de firma digital (en este orden estricto):

0. Si la imagen ya tiene fondo transparente real (>= 5 % de píxeles con alfa < 255),
   NO pasa por IA ni limpieza de papel: solo se recorta al contenido visible.
1. **Etapa 1 - Hoja de papel + IA (fondo externo)**: se ejecuta el algoritmo de
   remoción de fondo con IA (``u2net``) y se combina con la detección geométrica
   de la hoja para borrar TODO lo que esté fuera del papel (mesa, silla, objetos,
   sin importar su color). Cuando el papel llena el encuadre no se recortan bordes.
2. **Etapa 2 - Líneas de cuaderno**: detecta renglones por color (azules o grises)
   y por geometría (rectas finas, paralelas y más tenues que el lapicero, de
   cualquier color, incluida la línea de margen) y los elimina protegiendo los
   trazos de firma que los cruzan.
3. **Etapa 3 - Borrar el papel**: blancos y tonos similares al papel local con
   baja tolerancia y tinta oscura de lapicero (negro/azul) muy tolerada, con
   unmixing de color en bordes para no dejar halos. Se valida el porcentaje de
   transparencia resultante y la preservación de tinta (con reintentos y un
   respaldo protegido) y finalmente se recorta al contenido (PNG RGBA real).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Union

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

RutaLike = Union[str, Path]

# Umbral de transparencia histórico (porcentaje de píxeles con alfa < 255).
UMBRAL_TRANSPARENCIA_FONDO = 0.01

# Para omitir todo el pipeline en la selección de firma se exige fondo transparente
# real: un PNG exportado de una foto puede tener unas esquinas transparentes
# (0.02 %) y aun así ser una foto sobre papel.
UMBRAL_FONDO_TRANSPARENTE_REAL = 5.0

# Rango esperado de transparencia en una firma extraída (medido ya recortada):
# - por debajo del mínimo: quedó demasiado papel/reglas sin limpiar;
# - por encima del máximo: casi todo quedó transparente (se comió la firma).
TRANSPARENCIA_MIN_FIRMA = 40.0
TRANSPARENCIA_MAX_FIRMA = 99.6

# Lado máximo de trabajo para que fotos de celular (4000x3000) se procesen en
# pocos segundos sin congelar la interfaz. 1800 px sobra para la nitidez de firma.
MAX_LADO_PROCESO = 1800

# Tramo de la barra de progreso (desde, hasta) de cada fase de la extracción.
# Proporcionales a lo que tarda cada una; el tramo inicial (0-20) es la carga.
PROGRESO_IA = (20.0, 45.0)
PROGRESO_HOJA = (45.0, 78.0)
PROGRESO_RENGLONES = (78.0, 85.0)
PROGRESO_PAPEL = (85.0, 99.0)

# Modelo fijo de IA (integrado offline en la app).
MODELO_REMBG = "u2net"
_SESION_U2NET = None


# ---------------------------------------------------------------------------
# Carga, transparencia y recorte básicos
# ---------------------------------------------------------------------------


def _preparar_modelo_local() -> None:
    """Apunta U2NET_HOME a la carpeta que contiene u2net.onnx integrado.

    En la app compilada el modelo viaja dentro de `_internal/modelos_ia`, por lo
    que rembg lo encuentra sin internet y sin descargas en tiempo de ejecución.
    """
    candidatos: list[Path] = []
    base_empaquetado = getattr(sys, "_MEIPASS", None)
    if base_empaquetado:
        candidatos.append(Path(base_empaquetado) / "modelos_ia")
    if getattr(sys, "frozen", False):
        candidatos.append(Path(sys.executable).resolve().parent / "modelos_ia")

    for carpeta in candidatos:
        if (carpeta / f"{MODELO_REMBG}.onnx").is_file():
            os.environ["U2NET_HOME"] = str(carpeta)
            return


def _instalar_stubs_pymatting() -> None:
    """Evita importar numba/pymatting (60-100 s en frío) cuando no se usa alpha matting."""
    import types

    if "pymatting" in sys.modules:
        return

    def _no_disponible(*_args, **_kwargs):
        raise RuntimeError(
            "El modo alpha_matting/decontaminate no está habilitado en EduSync."
        )

    stubs = {}
    for nombre in (
        "pymatting",
        "pymatting.alpha",
        "pymatting.foreground",
        "pymatting.util",
    ):
        mod = types.ModuleType(nombre)
        mod.__path__ = []
        stubs[nombre] = mod

    mod_alpha = types.ModuleType("pymatting.alpha.estimate_alpha_cf")
    mod_alpha.estimate_alpha_cf = _no_disponible
    stubs["pymatting.alpha.estimate_alpha_cf"] = mod_alpha

    mod_fg = types.ModuleType("pymatting.foreground.estimate_foreground_ml")
    mod_fg.estimate_foreground_ml = _no_disponible
    stubs["pymatting.foreground.estimate_foreground_ml"] = mod_fg

    mod_util = types.ModuleType("pymatting.util.util")
    mod_util.stack_images = _no_disponible
    stubs["pymatting.util.util"] = mod_util

    sys.modules.update(stubs)


def _obtener_sesion_u2net():
    """Devuelve una sesión ONNX de u2net reutilizable (carga el modelo una vez)."""
    global _SESION_U2NET
    if _SESION_U2NET is None:
        from rembg import new_session  # type: ignore

        _SESION_U2NET = new_session(MODELO_REMBG)
    return _SESION_U2NET


def cargar_imagen(ruta: RutaLike) -> Image.Image:
    """Carga una imagen desde disco y devuelve una copia en memoria."""
    origen = Path(ruta)
    if not origen.exists():
        raise FileNotFoundError(f"No se encontró la imagen: {origen}")
    with Image.open(origen) as img:
        formato = img.format
        copia = img.copy()
        copia.format = formato
        return copia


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
    hist = alfa.histogram()
    total = sum(hist) or 1
    transparentes = sum(hist[:255])
    return (transparentes / total) * 100.0


def tiene_fondo_transparente(
    imagen: Image.Image,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> bool:
    """Indica si la imagen ya tiene fondo transparente/removido."""
    return porcentaje_pixeles_transparentes(imagen) >= float(umbral_porcentaje)


def recortar_a_contenido(imagen: Image.Image, margen: int = 2) -> Image.Image:
    """Recorta la imagen al área visible (contenido no transparente)."""
    img = imagen.convert("RGBA") if imagen.mode != "RGBA" else imagen.copy()
    alfa = img.getchannel("A")
    bbox = alfa.getbbox()
    if not bbox:
        return img

    izquierda, arriba, derecha, abajo = bbox
    izquierda = max(0, izquierda - margen)
    arriba = max(0, arriba - margen)
    derecha = min(img.width, derecha + margen)
    abajo = min(img.height, abajo + margen)
    return img.crop((izquierda, arriba, derecha, abajo))


# ---------------------------------------------------------------------------
# Operadores vectorizados sobre numpy (rápidos, sin bucles píxel a píxel)
# ---------------------------------------------------------------------------


def _limitar_dimension(imagen: Image.Image, max_lado: int = MAX_LADO_PROCESO) -> Image.Image:
    """Reduce imágenes enormes (fotos de celular) conservando proporción y nitidez."""
    ancho, alto = imagen.size
    mayor = max(ancho, alto)
    if mayor <= max_lado:
        return imagen
    escala = max_lado / float(mayor)
    nuevo_tam = (max(1, round(ancho * escala)), max(1, round(alto * escala)))
    return imagen.resize(nuevo_tam, Image.Resampling.LANCZOS)


def _media_caja(arr, ventana_y: int, ventana_x: int | None = None):
    """Media móvil exacta con ventana (ventana_y, ventana_x) usando imagen integral.

    Es O(N) independientemente del tamaño de la ventana y no produce halos en
    bloques cuadrados.
    """
    wx = max(1, int(ventana_x if ventana_x is not None else ventana_y))
    wy = max(1, int(ventana_y))
    alto, ancho = arr.shape[:2]
    ry0 = (wy - 1) // 2
    ry1 = wy - ry0
    rx0 = (wx - 1) // 2
    rx1 = wx - rx0

    if arr.ndim == 2:
        pad = np.pad(
            arr.astype(np.float64),
            ((ry0, ry1), (rx0, rx1)),
            mode="edge",
        )
    else:
        pad = np.pad(
            arr.astype(np.float64),
            ((ry0, ry1), (rx0, rx1), (0, 0)),
            mode="edge",
        )
    integral = np.zeros((pad.shape[0] + 1, pad.shape[1] + 1) + pad.shape[2:], dtype=np.float64)
    integral[1:, 1:] = np.cumsum(np.cumsum(pad, axis=0), axis=1)

    h, w = alto, ancho
    suma = (
        integral[wy : wy + h, wx : wx + w]
        - integral[0:h, wx : wx + w]
        - integral[wy : wy + h, 0:w]
        + integral[0:h, 0:w]
    )
    return suma / float(wy * wx)


def _desplazar(arr, dy: int, dx: int):
    """Desplaza una matriz 2D sin envoltura (rellena con ceros)."""
    alto, ancho = arr.shape
    out = np.zeros_like(arr)
    y0 = max(0, -dy)
    y1 = min(alto, alto - dy)
    x0 = max(0, -dx)
    x1 = min(ancho, ancho - dx)
    if y1 <= y0 or x1 <= x0:
        return out
    out[y0 + dy : y1 + dy, x0 + dx : x1 + dx] = arr[y0:y1, x0:x1]
    return out


# ---------------------------------------------------------------------------
# ETAPA 1: detección de hoja + IA -> eliminar TODO el fondo externo
# ---------------------------------------------------------------------------


def _otsu(lum, mask) -> float:
    """Umbral de Otsu calculado únicamente sobre los píxeles de ``mask``."""
    vals = lum[mask]
    if vals.size == 0:
        return 200.0
    hist, _ = np.histogram(vals, bins=256, range=(0, 256))
    hist = hist.astype(np.float64)
    p = hist / max(hist.sum(), 1.0)
    omega = np.cumsum(p)
    centros = np.arange(256, dtype=np.float64) + 0.5
    mu = np.cumsum(p * centros)
    sb2 = (mu[-1] * omega - mu) ** 2 / np.maximum(omega * (1.0 - omega), 1e-12)
    return float(centros[int(np.argmax(sb2[:-1]))])


def _limpiar_blob(mask, min_frac: float = 0.02, close_base: int = 13, open_base: int = 5, max_componentes: int = 2):
    """Conserva los componentes grandes de una máscara, cierra huecos y los rellena.

    Los kernels escalan con el tamaño de la imagen y se aplica padding de borde
    para no mermar hojas/objetos que tocan el marco de la foto.
    """
    alto, ancho = mask.shape
    lado_ref = float(min(alto, ancho))
    escala = min(1.0, lado_ref / 600.0)

    def k_odd(base: int) -> int:
        k = max(1, int(round(base * escala)))
        return k if k % 2 == 1 else k + 1

    cs = k_odd(close_base)
    os_ = k_odd(open_base)
    pad = max(cs, os_, 3) + 2
    m = np.pad(mask, pad, mode="edge")
    if cs > 1:
        m = ndi.binary_closing(m, structure=np.ones((cs, cs), dtype=bool))
    if os_ > 1:
        m = ndi.binary_opening(m, structure=np.ones((os_, os_), dtype=bool))
    m = m[pad:-pad, pad:-pad]

    etiquetas, n = ndi.label(m)
    if n == 0:
        return np.zeros_like(mask, dtype=bool)
    tamanos = np.bincount(etiquetas.ravel())
    tamanos[0] = 0
    total = float(mask.size)
    orden = np.argsort(tamanos)[::-1]
    keep = np.zeros_like(mask, dtype=bool)
    if tamanos[orden[0]] < total * min_frac:
        return keep
    area_max = tamanos[orden[0]]
    tomados = 0
    for idx in orden:
        if tamanos[idx] == 0 or tomados >= max_componentes:
            break
        if tamanos[idx] < max(area_max * 0.30, total * min_frac):
            break
        keep |= etiquetas == idx
        tomados += 1
    keep = ndi.binary_fill_holes(keep)
    return keep


def _extension_principal(mask) -> float:
    """Fracción del bounding box del mayor componente ocupada por el componente."""
    if not mask.any():
        return 0.0
    etiquetas, n = ndi.label(mask)
    if n == 0:
        return 0.0
    tamanos = np.bincount(etiquetas.ravel())
    tamanos[0] = 0
    idx = int(np.argmax(tamanos))
    ys, xs = np.where(etiquetas == idx)
    area_bbox = max(int((ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)), 1)
    return float(tamanos[idx]) / float(area_bbox)


def _hoja_alrededor_de_tinta(rgb, semilla):
    """Superficie continua de papel que rodea los trazos señalados por ``semilla``.

    Con poca luz la IA suele segmentar solo una parte de la firma, no la hoja. Aquí
    se crece desde esos trazos hasta encontrar un canto (salto brusco de luz o de
    color); una sombra gradual no detiene el crecimiento. Devuelve ``None`` si no
    hay una superficie que contenga casi toda la semilla.
    """
    alto, ancho = semilla.shape
    paso = max(1, int(round(max(alto, ancho) / 450.0)))
    h, w = alto // paso, ancho // paso
    if min(h, w) < 20:
        return None
    mini = rgb[: h * paso, : w * paso].reshape(h, paso, w, paso, 3).mean(axis=(1, 3))
    lum = mini @ np.array([0.299, 0.587, 0.114])
    # El cierre borra los trazos finos y deja solo el papel de fondo.
    canales = [ndi.grey_closing(lum, size=7)]
    for otro in (0, 1):
        canales.append(ndi.median_filter(mini[:, :, otro] - mini[:, :, 2], size=9))
    canto = np.zeros((h, w), dtype=bool)
    for canal in canales:
        canto |= ndi.gaussian_gradient_magnitude(canal, 1.2) > 4.0

    etiquetas, n = ndi.label(~canto)
    if n == 0:
        return None
    sem = semilla[: h * paso, : w * paso].reshape(h, paso, w, paso).any(axis=(1, 3))
    votos = np.bincount(etiquetas[ndi.binary_dilation(sem, iterations=2)], minlength=n + 1)
    votos[0] = 0
    region = etiquetas == int(np.argmax(votos))
    region = ndi.binary_fill_holes(ndi.binary_dilation(region, iterations=1))
    if (region & sem).sum() < 0.9 * sem.sum() or region.mean() < 0.02:
        return None
    grande = np.repeat(np.repeat(region, paso, axis=0), paso, axis=1)
    return np.pad(grande, ((0, alto - h * paso), (0, ancho - w * paso)), mode="edge")


def _etapa1_aislar_hoja(origen_rgba: Image.Image, ia_rgba: Image.Image):
    """Combina la máscara de IA con la máscara geométrica de papel.

    Devuelve ``(alpha1, M_hoja, info1)``:
    - ``alpha1``: alfa (0-255) tras remover el fondo externo.
    - ``M_hoja``: máscara booleana de la zona de papel/hoja donde aplican las
      etapas 2 y 3.
    - ``info1``: metadatos (``etapa1``, ``hoja_detectada``, métricas).
    """
    arr = np.array(origen_rgba.convert("RGBA"), dtype=np.float32)
    alto, ancho = arr.shape[:2]
    rgb = arr[:, :, :3]
    alpha_orig = arr[:, :, 3] / 255.0
    opaco = alpha_orig > 0.5

    ia = ia_rgba.convert("RGBA")
    if ia.size != (ancho, alto):
        ia = ia.resize((ancho, alto), Image.Resampling.LANCZOS)
    alpha_ia = np.array(ia.getchannel("A"), dtype=np.float32) / 255.0

    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    # A: máscara de la IA limpiada (componentes grandes, huecos rellenos).
    A_raw = (alpha_ia >= 0.45) & opaco
    A = _limpiar_blob(A_raw, min_frac=0.015, close_base=11, open_base=5, max_componentes=2)
    fA = float(A.mean())
    extA = _extension_principal(A) if fA > 0 else 0.0

    # Anillo inmediatamente afuera de A: indica si fuera de A hay papel del mismo
    # color (la IA recortó por dentro del papel) o mesa/silla/objetos distintos.
    if A.any():
        it_ring = max(3, int(round(min(alto, ancho) * 0.018)))
        ring = ndi.binary_dilation(A, iterations=it_ring) & (~A) & opaco
        if not ring.any():
            ring = ndi.binary_dilation(A, iterations=it_ring) & (~A)
        lum_in = float(np.median(lum[A]))
        sat_in = float(np.median(sat[A]))
        if ring.any():
            frac_ring_same = float(
                ((lum[ring] >= lum_in - 7.0) & (sat[ring] <= max(30.0, sat_in + 14.0))).mean()
            )
        else:
            frac_ring_same = 1.0
    else:
        frac_ring_same = 1.0

    # G: máscara geométrica de papel (tonos claros / baja saturación).
    t_o = _otsu(lum, opaco)
    l_p90 = float(np.percentile(lum[opaco], 90)) if opaco.any() else 255.0
    t_lum = max(120.0, min(t_o, l_p90 - 40.0))
    cand_g = (lum >= t_lum) & (sat <= 60.0) & opaco
    G = _limpiar_blob(cand_g, min_frac=0.04, close_base=17, open_base=7, max_componentes=2)
    fG = float(G.mean())

    lumG_in = lumG_out = 0.0
    if G.any():
        it_ring = max(3, int(round(min(alto, ancho) * 0.018)))
        ringG = ndi.binary_dilation(G, iterations=it_ring) & (~G) & opaco
        # Se compara a ambos lados del borde: el canto de la hoja es un salto brusco,
        # mientras que una sombra gradual sobre el papel apenas cambia ahí.
        borde_in = G & ndi.binary_dilation(~G, iterations=it_ring)
        lumG_in = float(np.median(lum[borde_in])) if borde_in.any() else float(np.median(lum[G]))
        lumG_out = float(np.median(lum[ringG])) if ringG.any() else 0.0

    info = {
        "ia_foreground_pct": round(float((alpha_ia >= 0.5).mean() * 100.0), 3),
        "fraccion_A_ia": round(fA, 4),
        "fraccion_G_geo": round(fG, 4),
        "frac_ring_mismo_papel": round(frac_ring_same, 3),
    }

    # Regla 1: IA encontró la hoja aislada (afuera hay fondo de otro color/textura).
    if fA >= 0.05 and extA >= 0.55 and frac_ring_same < 0.70:
        A_solida = ndi.binary_fill_holes(A)
        er = max(2, int(round(min(alto, ancho) * 0.0045)))
        cobertura_g = float((G & A_solida).sum()) / max(float(A_solida.sum()), 1.0)
        if cobertura_g >= 0.85:
            # La geometría confirma la hoja: su borde es más preciso que el de la IA,
            # que suele salirse unos píxeles e incluir una franja de mesa.
            G_dil = ndi.binary_erosion(G, iterations=er, border_value=1)
        elif G.any():
            # Geometría parcial (sombras fuertes): solo orienta, con holgura.
            pad_g = max(5, int(round(min(alto, ancho) * 0.010)))
            G_dil = ndi.binary_dilation(G, iterations=pad_g)
        else:
            G_dil = np.ones_like(A)
        M_hoja = ndi.binary_erosion(A_solida, iterations=er) & G_dil
        M_hoja = ndi.binary_fill_holes(M_hoja)
        info["etapa1"] = "ia_hoja"
        info["hoja_detectada"] = True
        alpha1 = np.where(M_hoja, alpha_orig, 0.0)
        return (alpha1 * 255.0), M_hoja, info

    # Regla 1b: la IA solo marcó trazos (no la hoja): buscar el papel que los rodea.
    trazos_ia = (alpha_ia >= 0.5) & opaco
    if 0.0002 <= float(trazos_ia.mean()) <= 0.06:
        hoja = _hoja_alrededor_de_tinta(rgb, trazos_ia)
        if hoja is not None:
            info["etapa1"] = "hoja_por_continuidad"
            info["hoja_detectada"] = True
            alpha1 = np.where(hoja, alpha_orig, 0.0)
            return (alpha1 * 255.0), hoja, info

    # Regla 2: papel geométrico delimitado sobre fondo más oscuro/colorido, y la IA
    # no segmentó la hoja completa (por ejemplo solo segmentó la firma o sombra).
    if 0.04 <= fG < 0.93 and (lumG_in - lumG_out >= 20.0):
        M_hoja = G
        info["etapa1"] = "ia_hoja_geometrica"
        info["hoja_detectada"] = True
        alpha1 = np.where(M_hoja, alpha_orig, 0.0)
        return (alpha1 * 255.0), M_hoja, info

    # Regla 3: el papel llena (casi) todo el encuadre: no hay fondo externo que cortar.
    if fG >= 0.93:
        M_hoja = np.ones((alto, ancho), dtype=bool)
        info["etapa1"] = "papel_llena_encuadre"
        info["hoja_detectada"] = True
        alpha1 = alpha_orig.copy()
        return (alpha1 * 255.0), M_hoja, info

    # Regla 4: sin hoja clara delimitable; usar el primer plano de la IA como ventana
    # para eliminar mesa/silla/objetos lejanos sin perder lo que segmentó la IA.
    if float((alpha_ia >= 0.2).mean()) >= 0.001:
        vent = ndi.binary_dilation(
            alpha_ia >= 0.20, iterations=max(4, int(round(min(alto, ancho) * 0.025)))
        )
        vent = ndi.binary_fill_holes(vent)
        M_hoja = vent
        alpha1 = np.where(vent, alpha_orig, alpha_ia)
        info["etapa1"] = "ia_ventana_foreground"
        info["hoja_detectada"] = False
        return (alpha1 * 255.0), M_hoja, info

    # Regla 5: último recurso (ni hoja ni IA detectaron nada).
    M_hoja = np.ones((alto, ancho), dtype=bool)
    info["etapa1"] = "sin_recorte_externo"
    info["hoja_detectada"] = False
    return (alpha_orig * 255.0), M_hoja, info


# ---------------------------------------------------------------------------
# Características de color adaptadas a sombras dentro de la hoja
# ---------------------------------------------------------------------------


def _caracteristicas_color(rgb_float, mascara_valida=None) -> dict:
    """Luminancia, saturación y estimación adaptativa del color local del papel.

    ``c_papel_local`` y ``l_papel_local`` se estiman con dos pasadas ponderadas
    dentro de ``mascara_valida`` (la hoja) para adaptarse a sombras y gradientes.
    """
    r = rgb_float[:, :, 0]
    g = rgb_float[:, :, 1]
    b = rgb_float[:, :, 2]
    maxc = np.maximum(np.maximum(r, g), b)
    minc = np.minimum(np.minimum(r, g), b)
    brillo = (r + g + b) / 3.0
    sat = maxc - minc
    lum = 0.299 * r + 0.587 * g + 0.114 * b

    if mascara_valida is None or not mascara_valida.any():
        mascara_valida = np.ones(lum.shape, dtype=bool)

    vals_h = lum[mascara_valida]
    l_ref = float(np.percentile(vals_h, 85)) if vals_h.size else 235.0

    lado_hoja = float(np.sqrt(max(float(mascara_valida.sum()), 1.0)))
    win = int(np.clip(round(lado_hoja * 0.14), 41, 151))
    if win % 2 == 0:
        win += 1

    w1 = ((lum >= l_ref - 65.0) & mascara_valida).astype(np.float64)
    sum_w1 = _media_caja(w1, win, win)
    l_loc1 = np.where(
        sum_w1 > 1e-4,
        _media_caja(lum * w1, win, win) / np.maximum(sum_w1, 1e-6),
        l_ref,
    )
    # Zonas en sombra profunda: casi no hay píxeles cercanos al blanco global, así
    # que el papel se estima con los tonos más claros del propio vecindario.
    sombra = (sum_w1 < 0.10 * _media_caja(mascara_valida.astype(np.float64), win, win)) & mascara_valida
    if sombra.any():
        paso = 8
        base = np.where(mascara_valida, lum, 0.0)[::paso, ::paso]
        claro = ndi.percentile_filter(base, 80, size=max(5, win // paso), mode="nearest")
        claro = np.repeat(np.repeat(claro, paso, axis=0), paso, axis=1)[: lum.shape[0], : lum.shape[1]]
        l_loc1 = np.where(sombra, np.minimum(claro, l_ref), l_loc1)

    w2 = ((lum >= l_loc1 - 50.0) & mascara_valida).astype(np.float64)
    sum_w2 = _media_caja(w2, win, win)
    l_papel_local = np.where(
        sum_w2 > 1e-4,
        _media_caja(lum * w2, win, win) / np.maximum(sum_w2, 1e-6),
        l_loc1,
    )
    c_papel_local = np.zeros_like(rgb_float)
    for c in range(3):
        num = _media_caja(rgb_float[:, :, c] * w2, win, win)
        c_papel_local[:, :, c] = np.where(
            sum_w2 > 1e-4, num / np.maximum(sum_w2, 1e-6), l_ref
        )

    delta_papel = l_papel_local - lum
    dist_papel = np.sqrt(((rgb_float - c_papel_local) ** 2).sum(axis=2))

    return {
        "r": r,
        "g": g,
        "b": b,
        "lum": lum,
        "brillo": brillo,
        "sat": sat,
        "l_ref": l_ref,
        "l_papel_local": l_papel_local,
        "c_papel_local": c_papel_local,
        "delta_papel": delta_papel,
        "dist_papel": dist_papel,
    }


def _mascaras_tinta(f) -> dict:
    """Clasifica tinta de lapicero frente a blancos/tonos similares del papel."""
    r, g, b = f["r"], f["g"], f["b"]
    lum, brillo, sat = f["lum"], f["brillo"], f["sat"]
    delta, dist_p = f["delta_papel"], f["dist_papel"]

    # Blancos y tonos similares al papel local: baja tolerancia.
    blanco_estricto = (
        ((delta <= 16) & (dist_p <= 32) & (lum >= 170)) | (lum >= 236)
    ) & (sat <= 48)
    fondo_claro = (delta <= 26) & (dist_p <= 38) & (brillo >= 175) & (sat <= 52)

    cp = f["c_papel_local"]
    exceso_b_g = (b - g) - (cp[:, :, 2] - cp[:, :, 1])

    # Tinta oscura / lapicero (muy tolerante con tonos oscuros de tinta).
    # En el rango medio (lum 88..150) se exige neutralidad respecto al papel para
    # no confundir renglones azules atenuados por sombra o JPEG con tinta negra.
    tinta_negra = (
        (lum <= 150) & (sat <= 36) & (exceso_b_g <= 12) & (delta >= 16)
    ) | ((lum <= 88) & (sat <= 95) & (delta >= 20))
    tinta_azul = (b - r >= 30) & (b - g >= 42) & (g <= 98) & (lum <= 105) & (delta >= 25)
    tinta_color = (sat >= 45) & (lum <= 118) & (delta >= 25) & (b - r < 15)
    tinta_fuerte = (tinta_negra | tinta_azul | tinta_color) & (~blanco_estricto)

    tinta_media = (
        ((delta >= 45) & (lum <= 188) & (sat <= 36) & (exceso_b_g <= 14))
        | ((b - r >= 22) & (b - g >= 35) & (g <= 108) & (lum <= 120) & (delta >= 26))
    ) & (~blanco_estricto)

    return {
        "blanco_estricto": blanco_estricto,
        "fondo_claro": fondo_claro,
        "tinta_fuerte": tinta_fuerte,
        "tinta_media": tinta_media,
    }


# ---------------------------------------------------------------------------
# ETAPA 2: detección y remoción de renglones de cuaderno
# ---------------------------------------------------------------------------


def _centros_de_hist(hist, c_min: float, umbral_pico: float) -> list[float]:
    """Agrupa picos contiguos de un histograma y devuelve sus centroides."""
    h_suave = np.convolve(hist, np.array([0.5, 1.0, 0.5]), mode="same")
    activos = h_suave >= umbral_pico
    if not activos.any():
        return []
    idx = np.where(activos)[0]
    cortes = np.where(np.diff(idx) > 1)[0] + 1
    centros: list[float] = []
    for gr in np.split(idx, cortes):
        if gr.size == 0:
            continue
        w = hist[gr]
        centros.append(float((gr * w).sum() / max(w.sum(), 1e-6)) + c_min + 0.5)
    return centros


def _recorre_la_hoja(cand, mascara, m: float, c: float) -> bool:
    """Indica si la recta aparece a lo largo de la hoja y no solo donde se escribió.

    Un renglón impreso cruza el papel de lado a lado; los trazos de una firma
    inclinada también se alinean, pero únicamente en una parte del ancho.
    """
    alto, ancho = cand.shape
    xs = np.arange(ancho)
    ys = np.round(m * xs + c).astype(int)
    dentro = (ys >= 0) & (ys < alto)
    xs, ys = xs[dentro], ys[dentro]
    en_hoja = mascara[ys, xs]
    xs, ys = xs[en_hoja], ys[en_hoja]
    if xs.size < 24:
        return False
    visto = np.zeros(xs.size, dtype=bool)
    for dy in range(-3, 4):
        visto |= cand[np.clip(ys + dy, 0, alto - 1), xs]
    tramos = [float(tramo.mean()) >= 0.35 for tramo in np.array_split(visto, 12)]
    return sum(tramos) >= 7


def _buscar_lineas_paralelas(
    cand,
    yy,
    xx,
    min_picos: int,
    factor_pico: float,
    mascara,
) -> list[tuple[float, float]]:
    """Estima pendiente y posiciones (interceptos) de líneas paralelas largas.

    Para cada pendiente candidata m, calcula el histograma de c = y - m*x de los
    píxeles candidatos. Cuando m coincide con la inclinación de los renglones,
    todas las reglas se concentran en picos altos del histograma.
    """
    alto, ancho = cand.shape
    if int(cand.sum()) < max(60, ancho * 0.12):
        return []

    paso = max(1, int(min(alto, ancho) // 450))
    sub = cand[::paso, ::paso]
    ys = yy[::paso, ::paso][sub]
    xs = xx[::paso, ::paso][sub]
    if ys.size < 20:
        return []

    def score_m(m: float) -> float:
        c = np.round(ys - m * xs).astype(np.int64)
        hist = np.bincount(c - c.min())
        if hist.size < 3:
            return float(hist.max()) if hist.size else 0.0
        return float((hist[:-2] + hist[1:-1] + hist[2:]).max())

    mejor_m, mejor_score = 0.0, -1.0
    for m in np.linspace(-0.22, 0.22, 45):
        s = score_m(float(m))
        if s > mejor_score:
            mejor_score, mejor_m = s, float(m)
    base_m = mejor_m
    for m in np.linspace(base_m - 0.012, base_m + 0.012, 13):
        s = score_m(float(m))
        if s > mejor_score:
            mejor_score, mejor_m = s, float(m)

    c = yy - mejor_m * xx
    c_min = float(c.min())
    bins = np.floor(c - c_min).astype(np.int64)
    hist = np.bincount(bins.ravel(), weights=cand.astype(np.float64).ravel())
    centros = _centros_de_hist(hist, c_min, max(30.0, ancho * factor_pico))
    centros = [ck for ck in centros if _recorre_la_hoja(cand, mascara, mejor_m, ck)]
    if len(centros) < min_picos:
        return []
    return [(ck, mejor_m) for ck in centros]


def _tramos_verticales(cand):
    """Centro, columna y grosor de cada tramo vertical contiguo de ``cand``."""
    pad = np.zeros((cand.shape[0] + 2, cand.shape[1]), dtype=np.int8)
    pad[1:-1] = cand
    cambio = np.diff(pad, axis=0).T  # por columnas, para emparejar inicio y fin
    xs, ini = np.nonzero(cambio == 1)
    _, fin = np.nonzero(cambio == -1)
    return (ini + fin - 1) / 2.0, xs, fin - ini


def _mejor_recta(px, py, pendientes) -> tuple[float, float, int]:
    """Recta ``y = m*x + c`` que reúne más tramos (transformada de Hough)."""
    mejor = (0.0, 0.0, -1)
    for m in pendientes:
        c = py - m * px
        c0 = float(c.min())
        hist = np.bincount(np.round(c - c0).astype(np.int64), minlength=3)
        suma = np.convolve(hist, np.ones(3), mode="same")
        k = int(np.argmax(suma))
        if suma[k] > mejor[2]:
            mejor = (float(m), k + c0, int(suma[k]))
    return mejor


def _rectas_finas(delta, mascara, ref_tinta: float, lado: int) -> list[dict]:
    """Busca rectas casi horizontales, finas y largas sin importar su color.

    Cada recta se ajusta con una parábola suave para seguir la perspectiva o una
    leve curvatura del papel. Solo se aceptan las que son más tenues que el trazo
    del lapicero; así un subrayado hecho a mano no se toma por renglón.
    """
    columnas = np.nonzero(mascara.any(axis=0))[0]
    if columnas.size < 40:
        return []
    extension = int(columnas[-1] - columnas[0] + 1)
    grosor_max = max(6, int(round(lado / 100.0)))
    minimo = max(40.0, extension * 0.22)

    cand = (delta >= max(14.0, ref_tinta * 0.16)) & mascara
    py, px, grosor = _tramos_verticales(cand)
    fino = grosor <= grosor_max
    py, px, grosor = py[fino], px[fino].astype(np.float64), grosor[fino]

    rectas: list[dict] = []
    fallos = 0
    pendientes = np.linspace(-0.35, 0.35, 141)
    while px.size >= minimo and len(rectas) < 60 and fallos < 6:
        m, c, votos = _mejor_recta(px, py, pendientes)
        if votos < minimo * 0.35:
            break
        x0 = float(px.mean())
        coef = np.array([0.0, m, c + m * x0])
        for tolerancia in (5.0, 3.5, 2.5):
            dentro = np.abs(py - np.polyval(coef, px - x0)) <= tolerancia
            if int(dentro.sum()) < 20:
                break
            nuevo = np.polyfit(px[dentro] - x0, py[dentro], 2)
            # Una curva pronunciada es un trazo a mano, no un renglón.
            if abs(nuevo[0]) * (extension / 2.0) ** 2 > max(6.0, extension * 0.02):
                nuevo = np.append(0.0, np.polyfit(px[dentro] - x0, py[dentro], 1))
            coef = nuevo
        dentro = np.abs(py - np.polyval(coef, px - x0)) <= 2.5
        n = int(np.unique(px[dentro]).size)
        aceptada = False
        if n >= minimo:
            xi, xf = np.percentile(px[dentro], (0.5, 99.5))
            fila = np.clip(np.round(py[dentro]).astype(int), 0, delta.shape[0] - 1)
            contraste = float(np.median(delta[fila, px[dentro].astype(int)]))
            densidad = n / max(xf - xi + 1.0, 1.0)
            # Debe recorrer la hoja, no solo la zona escrita.
            eje = np.arange(delta.shape[1])
            ruta = np.round(np.polyval(coef, eje - x0)).astype(int)
            en_hoja = (ruta >= 0) & (ruta < delta.shape[0])
            recorrido = int(mascara[ruta[en_hoja], eje[en_hoja]].sum())
            if (
                densidad >= 0.45
                and n >= recorrido * 0.45
                and contraste <= ref_tinta * 0.80
            ):
                aceptada = True
                rectas.append(
                    {
                        "coef": coef,
                        "x0": x0,
                        "xi": int(xi),
                        "xf": int(xf),
                        "n": n,
                        "m": float(np.polyval(np.polyder(coef), (xi + xf) / 2.0 - x0)),
                        "contraste": contraste,
                        "grosor": float(np.median(grosor[dentro])),
                    }
                )
                if len(rectas) == 1:
                    # Las demás deben ser (casi) paralelas a la primera.
                    pendientes = np.linspace(m - 0.06, m + 0.06, 25)
        if not aceptada:
            fallos += 1
            dentro |= np.abs(py - (m * px + c)) <= 2.0
        px, py, grosor = px[~dentro], py[~dentro], grosor[~dentro]
    return rectas


def _borrar_recta(delta, recta: dict, salida) -> None:
    """Marca en ``salida`` la recta, salvo las columnas donde la cruza el lapicero.

    El contraste del renglón se estima por tramos, porque cambia con la luz de la
    foto. Hay tinta si el punto es bastante más oscuro que el renglón en ese tramo o
    si la mancha que pasa por él es más gruesa. Cuando una letra solo se apoya en el
    renglón se borra la parte de renglón y se conserva la letra.
    """
    alto, ancho = delta.shape
    grosor, contraste = recta["grosor"], recta["contraste"]
    xs = np.arange(max(0, recta["xi"] - 6), min(ancho, recta["xf"] + 7))
    yc = np.round(np.polyval(recta["coef"], xs - recta["x0"])).astype(int)
    radio = int(np.ceil(grosor)) + 5
    offs = np.arange(-radio, radio + 1)
    filas = yc[None, :] + offs[:, None]
    valido = (filas >= 0) & (filas < alto)
    perfil = np.where(valido, delta[np.clip(filas, 0, alto - 1), xs[None, :]], 0.0)

    centro = perfil[radio - 1 : radio + 2].max(axis=0)
    ventana = max(31, int(xs.size * 0.15)) | 1
    # Los huecos (papel, margen ya borrado) no informan sobre la luz del renglón.
    muestra = np.where(centro >= contraste * 0.45, centro, contraste)
    local = ndi.percentile_filter(muestra, 35, size=ventana, mode="reflect")
    local = np.clip(local, contraste * 0.6, contraste * 1.2)

    oscuro = perfil >= local * 0.45
    oscuro[radio] |= centro >= local * 0.45
    arriba = np.cumprod(oscuro[: radio + 1][::-1], axis=0).sum(axis=0) - 1
    abajo = np.cumprod(oscuro[radio:], axis=0).sum(axis=0) - 1
    medio = grosor / 2.0
    mas_oscuro = perfil[radio - 2 : radio + 3].max(axis=0) > local * 1.30 + 5.0
    grueso = arriba + abajo + 1 > grosor + 3.0
    apoyo_arriba = grueso & (~mas_oscuro) & (abajo <= medio + 1.5)
    apoyo_abajo = grueso & (~mas_oscuro) & (arriba <= medio + 1.5)

    tinta = mas_oscuro | (grueso & ~apoyo_arriba & ~apoyo_abajo)
    tinta = ndi.binary_opening(tinta, structure=np.ones(3, dtype=bool))
    tinta = ndi.binary_dilation(tinta, iterations=1)

    # Del lado en que se apoya la letra el borrado es más corto para no morderla.
    lim_sup = np.where(apoyo_arriba, medio, medio + 2.5)
    lim_inf = np.where(apoyo_abajo, medio, medio + 2.5)
    dist = offs[:, None]
    quitar = valido & (dist >= -lim_sup) & (dist <= lim_inf) & (~tinta)[None, :]
    salida[filas[quitar], np.broadcast_to(xs, filas.shape)[quitar]] = True


def _detectar_rayado_geometrico(f, mascara_valida):
    """Renglones y margen de cualquier color, por geometría y contraste relativo.

    Complementa la detección por color: cubre rayados oscuros (casi negros en fotos
    con poca luz). Exige al menos dos rectas paralelas; una línea perpendicular
    única (margen) solo se acepta si ya hay renglones y recorre casi toda la hoja.
    """
    delta = f["delta_papel"]
    salida = np.zeros(delta.shape, dtype=bool)
    fuertes = delta[(delta >= 30.0) & mascara_valida]
    if fuertes.size < 60:
        return salida
    ref_tinta = float(np.percentile(fuertes, 90))
    lado = max(delta.shape)

    horizontales = _rectas_finas(delta, mascara_valida, ref_tinta, lado)
    verticales = _rectas_finas(delta.T, mascara_valida.T, ref_tinta, lado)

    def es_margen(recta: dict, mascara) -> bool:
        x_medio = (recta["xi"] + recta["xf"]) / 2.0
        fila = int(np.clip(round(np.polyval(recta["coef"], x_medio - recta["x0"])), 0, mascara.shape[0] - 1))
        return recta["n"] >= 0.65 * max(int(mascara[fila].sum()), 1)

    hay_h, hay_v = len(horizontales) >= 2, len(verticales) >= 2
    if hay_h and not (hay_v and len(verticales) > len(horizontales)):
        verticales = [r for r in verticales if es_margen(r, mascara_valida.T)]
    elif hay_v:
        horizontales = [r for r in horizontales if es_margen(r, mascara_valida)]
    else:
        return salida

    # Primero el margen; sin él, su cruce con cada renglón ya no parece un trazo.
    for recta in verticales:
        _borrar_recta(delta.T, recta, salida.T)
    sin_margen = np.where(salida, 0.0, delta)
    for recta in horizontales:
        _borrar_recta(sin_margen, recta, salida)
    return salida & mascara_valida


def _quitar_restos_de_borde(alfa, delta, mascara_hoja):
    """Quita motas junto al borde de la hoja (sombra del papel rasgado, otro texto).

    Solo descarta manchas pequeñas, pegadas al borde y lejos del cuerpo de la firma;
    las tildes y los puntos cercanos a la firma se conservan.
    """
    if mascara_hoja.all():
        return alfa
    etiquetas, n = ndi.label(alfa >= 0.12, structure=np.ones((3, 3), dtype=bool))
    if n < 2:
        return alfa
    ids = np.arange(1, n + 1)
    areas = np.bincount(etiquetas.ravel(), minlength=n + 1)[1:]
    contraste = ndi.maximum(delta, etiquetas, ids)
    distancia = ndi.distance_transform_edt(np.pad(mascara_hoja, 1))[1:-1, 1:-1]
    al_borde = ndi.minimum(distancia, etiquetas, ids)

    lado_hoja = float(np.sqrt(mascara_hoja.sum()))
    grande = areas >= max(20.0, areas.max() * 0.10)
    cuerpo = np.isin(etiquetas, ids[grande])
    lejania = ndi.minimum(ndi.distance_transform_edt(~cuerpo), etiquetas, ids)
    tenue = contraste < 0.70 * float(contraste[grande].max())
    cerca_borde = al_borde <= lado_hoja * 0.05
    quitar = (~grande) & cerca_borde & (
        (lejania > lado_hoja * 0.06) | (tenue & (lejania > lado_hoja * 0.015))
    )
    if quitar.any():
        alfa = alfa.copy()
        alfa[np.isin(etiquetas, ids[quitar])] = 0.0
    return alfa


def _conservar_grupo_firma(alfa, delta, trazos_ia=None):
    """Conserva solo los trazos que forman la firma y descarta motas y restos.

    Parte de los trazos más seguros (los que señaló la IA o, si no hay, los más
    grandes y contrastados) y suma las manchas vecinas de tinta parecida. Las motas
    del papel, los bordes de la hoja y los objetos lejanos quedan fuera; así el
    recorte final se ajusta a la firma.
    """
    etiquetas, n = ndi.label(alfa >= 0.12, structure=np.ones((3, 3), dtype=bool))
    if n < 2:
        return alfa
    ids = np.arange(1, n + 1)
    areas = np.bincount(etiquetas.ravel(), minlength=n + 1)[1:].astype(float)
    contraste = np.asarray(ndi.maximum(delta, etiquetas, ids))
    radio = np.asarray(ndi.maximum(ndi.distance_transform_edt(etiquetas > 0), etiquetas, ids))
    cajas = ndi.find_objects(etiquetas)
    largo = np.array([max(c[0].stop - c[0].start, c[1].stop - c[1].start) for c in cajas], dtype=float)

    segura = np.zeros(n, dtype=bool)
    if trazos_ia is not None and trazos_ia.any():
        dentro = np.asarray(ndi.mean(trazos_ia.astype(np.float32), etiquetas, ids))
        segura = (dentro >= 0.3) & (areas >= 30)
    if not segura.any():
        referencia = float(np.average(contraste, weights=areas))
        segura = (areas >= areas.max() * 0.10) & (contraste >= referencia * 0.6)
    if not segura.any():
        return alfa

    ref_contraste = float(np.average(contraste[segura], weights=areas[segura]))
    ref_radio = float(np.average(radio[segura], weights=areas[segura]))
    alcance = max(0.8 * float(np.average(largo[segura], weights=areas[segura])), 12.0 * ref_radio)
    contacto = 4.0 * ref_radio + 2.0

    # Una mota es corta; un trazo largo puede ser más tenue (menos presión al firmar).
    trazo_largo = largo >= np.maximum(alcance * 0.3, 10.0 * radio)
    parecida = (
        (contraste >= ref_contraste * np.where(trazo_largo, 0.40, 0.55))
        & (areas >= max(4.0, ref_radio**2))
        & (radio <= ref_radio * 3.0 + 1.0)
    )
    # Un trazo que se desvanece puede partirse en trocitos tenues pegados a la firma.
    tenue = (contraste >= ref_contraste * 0.25) & (radio <= ref_radio * 2.0 + 1.0)
    grupo = segura.copy()
    # Solo importan las candidatas: se trabaja en la caja que las contiene.
    utiles = [cajas[i] for i in np.nonzero(segura | parecida | tenue)[0]]
    zona = (
        slice(min(u[0].start for u in utiles), max(u[0].stop for u in utiles)),
        slice(min(u[1].start for u in utiles), max(u[1].stop for u in utiles)),
    )
    parte = etiquetas[zona]
    ys, xs = np.nonzero(parte)
    de = parte[ys, xs] - 1
    while True:
        distancia = ndi.distance_transform_edt(~np.append(False, grupo)[parte])
        cerca = np.full(n, np.inf)
        np.minimum.at(cerca, de, distancia[ys, xs])
        nuevas = ~grupo & ((parecida & (cerca <= alcance)) | (tenue & (cerca <= contacto)))
        if not nuevas.any():
            break
        grupo |= nuevas
    return np.where(np.append(False, grupo)[etiquetas], alfa, 0.0).astype(alfa.dtype)


def _detectar_lineas_cuaderno(f, tinta_fuerte, mascara_valida=None):
    """Detecta píxeles de renglones de cuaderno que deben eliminarse.

    - Candidatos relativos al color del papel local (funciona en papel blanco,
      crema, rosa o celeste sin marcar el papel como regla).
    - Protege tinta oscura/azul intensa y cruces con trazos arriba y abajo.
    - Los rayados oscuros se detectan aparte, por geometría y contraste.
    - Reglas grises solo con al menos 3 paralelas (una raya única de firma en
      papel blanco no se borra como si fuera cuaderno).
    """
    lum, brillo, sat = f["lum"], f["brillo"], f["sat"]
    b, r, g = f["b"], f["r"], f["g"]
    alto, ancho = lum.shape
    if mascara_valida is None:
        mascara_valida = np.ones((alto, ancho), dtype=bool)

    rayado = _detectar_rayado_geometrico(f, mascara_valida)

    excluir = (~tinta_fuerte) & mascara_valida
    cp = f["c_papel_local"]
    rb_papel = cp[:, :, 2] - cp[:, :, 0]
    gb_papel = cp[:, :, 2] - cp[:, :, 1]
    delta_p = f["delta_papel"]

    exceso_b_r = (b - r) - rb_papel
    exceso_b_g = (b - g) - gb_papel
    regla_azul = (
        (exceso_b_r >= 14) & (exceso_b_g >= 10) & (b - r >= 6)
        & (lum >= 88) & (lum <= 208) & (delta_p >= 12)
    ) & excluir
    regla_gris = (
        (sat <= 24) & (delta_p >= 28) & (delta_p <= 105)
        & (brillo >= 115) & (lum >= 112) & (lum <= 215)
        & (np.abs(exceso_b_r) <= 10)
    ) & excluir

    yy, xx = np.mgrid[0:alto, 0:ancho].astype(np.float32)
    lineas_azul = _buscar_lineas_paralelas(regla_azul, yy, xx, 2, 0.16, mascara_valida)
    if not lineas_azul:
        lineas_azul = _buscar_lineas_paralelas(regla_azul, yy, xx, 1, 0.35, mascara_valida)
    lineas_gris = _buscar_lineas_paralelas(regla_gris, yy, xx, 3, 0.14, mascara_valida)

    todas = lineas_azul + lineas_gris
    if not todas:
        return rayado

    pendiente = float(np.median([m for _, m in todas]))
    min_dist = np.full((alto, ancho), 1e9, dtype=np.float32)
    for ck, mk in todas:
        dist = np.abs(yy - (mk * xx + ck)) / np.sqrt(1.0 + mk * mk)
        np.minimum(min_dist, dist, out=min_dist)

    tinta_en_linea = (lum <= 85) | (
        (g <= 75) & (b - g >= 40) & (b - r >= 35) & (lum <= 105)
    )
    oscuro = ((lum <= 110) | ((sat <= 34) & (brillo <= 118))).astype(np.float32)
    cerca_tinta = _media_caja(oscuro, 3, 3) > 0.05

    norm = float(np.sqrt(1.0 + pendiente * pendiente))
    cruce = np.zeros((alto, ancho), dtype=bool)
    for k in (3.5, 6.0):
        dy = max(2, int(round(k / norm)))
        dx = int(round(-pendiente * k / norm))
        win = max(5, int(round(1.3 * k)) * 2 + 1)
        up_d = _media_caja(_desplazar(oscuro, -dy, -dx), 1, win)
        down_d = _media_caja(_desplazar(oscuro, dy, dx), 1, win)
        cruce |= (up_d >= 0.25) & (down_d >= 0.25)
    cruce = (_media_caja(cruce.astype(np.float32), 3, 3) > 0) & cerca_tinta
    protegido = tinta_en_linea | cruce

    banda_nucleo = min_dist <= 4.5
    banda_halo = min_dist <= 6.5
    color_regla_amplio = ((b - r >= 5) & (b - g >= 2) & (lum >= 96)) | (
        (sat <= 30) & (lum >= 108)
    )
    por_color = (banda_nucleo | (banda_halo & color_regla_amplio)) & (~protegido)
    return (por_color & mascara_valida) | rayado


# ---------------------------------------------------------------------------
# ETAPA 3: borrar el papel (dentro de la hoja, después de quitar líneas)
# ---------------------------------------------------------------------------


def _extraer_firma_determinista(
    imagen: Image.Image,
    *,
    umbral_delta: float = 20.0,
    f=None,
    m=None,
    lineas=None,
    alpha1=None,
    trazos_ia=None,
) -> Image.Image:
    """Extrae la firma sobre fondo transparente usando reglas deterministas.

    No invoca IA (sirve también como fallback puro). Si se pasan ``f``, ``m``,
    ``lineas`` y ``alpha1`` (etapas previas sobre la hoja aislada), los reutiliza.
    """
    rgba = imagen.convert("RGBA")
    arr = np.array(rgba, dtype=np.float32)
    rgb = arr[:, :, :3]
    alpha_orig = arr[:, :, 3] / 255.0

    if alpha1 is None:
        alpha1_f = alpha_orig
        mascara_valida = alpha_orig > 0.01
    else:
        alpha1_f = np.asarray(alpha1, dtype=np.float32) / 255.0
        mascara_valida = alpha1_f > 0.04
    if not mascara_valida.any():
        mascara_valida = np.ones(alpha_orig.shape, dtype=bool)

    if f is None:
        f = _caracteristicas_color(rgb, mascara_valida)
    if m is None:
        m = _mascaras_tinta(f)
    if lineas is None:
        lineas = _detectar_lineas_cuaderno(f, m["tinta_fuerte"], mascara_valida)

    delta = f["delta_papel"]
    tinta_fuerte = m["tinta_fuerte"]
    tinta_media = m["tinta_media"]
    blanco_estricto = m["blanco_estricto"]
    fondo_claro = m["fondo_claro"]

    alfa = np.clip((delta - umbral_delta) / 70.0, 0.0, 1.0)
    alfa[tinta_fuerte] = np.maximum(alfa[tinta_fuerte], 0.94)
    alfa[tinta_media] = np.maximum(alfa[tinta_media], 0.62)
    alfa[blanco_estricto & (~tinta_fuerte)] = 0.0
    alfa[fondo_claro & (~tinta_fuerte) & (delta < umbral_delta + 8.0)] = 0.0

    # Etapa 2: líneas de cuaderno identificadas (ya respetan cruces de firma).
    alfa[lineas] = 0.0

    # Respetar la remoción del fondo externo de la etapa 1.
    dentro = alpha1_f > 0.02
    alfa = alfa * alpha1_f

    # Quitar polvo aislado sin borrar puntos o tildes pequeñas.
    dens = _media_caja((alfa >= 0.25).astype(np.float32), 7, 7)
    alfa[dens < 0.05] = 0.0
    alfa[alfa < 0.12] = 0.0
    alfa[~dentro] = 0.0
    alfa = _quitar_restos_de_borde(alfa, delta, dentro)
    alfa = _conservar_grupo_firma(alfa, delta, trazos_ia)

    # Unmixing de color con el papel local (sin halos blancos/grises).
    rgb_salida = rgb.copy()
    parcial = (alfa > 0.12) & (alfa < 0.97)
    if bool(parcial.any()):
        a = alfa[parcial][:, None]
        cp = f["c_papel_local"][parcial]
        rec = (rgb[parcial] - (1.0 - a) * cp) / a
        rgb_salida[parcial] = np.clip(rec, 0.0, 255.0)

    rgba_salida = np.dstack(
        (np.clip(rgb_salida, 0, 255).astype(np.uint8), np.round(alfa * 255.0).astype(np.uint8))
    )
    return Image.fromarray(rgba_salida, mode="RGBA")


# ---------------------------------------------------------------------------
# Validación por transparencia y preservación de tinta
# ---------------------------------------------------------------------------


def _evaluar_candidato(
    imagen_original: Image.Image,
    candidato: Image.Image,
    mascara_hoja=None,
    lineas=None,
) -> tuple[bool, dict]:
    """Valida transparencia (sobre el resultado recortado) y tinta conservada."""
    canal_a = candidato.getchannel("A")
    alfa_full = np.array(canal_a, dtype=np.uint8)
    bbox = canal_a.getbbox()

    izq = arr_y = 0
    der, abj = candidato.width, candidato.height
    if bbox is not None:
        izq, arr_y = max(0, bbox[0] - 2), max(0, bbox[1] - 2)
        der = min(candidato.width, bbox[2] + 2)
        abj = min(candidato.height, bbox[3] + 2)
        alfa = alfa_full[arr_y:abj, izq:der]
        recorte = candidato.crop((izq, arr_y, der, abj))
        transparencia = porcentaje_pixeles_transparentes(recorte)
    else:
        alfa = alfa_full
        transparencia = 0.0

    visibles_fuertes = int((alfa >= 100).sum())

    rgb = np.array(imagen_original.convert("RGB"), dtype=np.float32)
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    sat = rgb.max(axis=2) - rgb.min(axis=2)
    nucleo = (lum <= 100) & ((sat <= 60) | (rgb[:, :, 2] - rgb[:, :, 0] >= 25))
    # La preservación solo exige tinta DENTRO de la hoja (fuera está la mesa,
    # objetos oscuros, etc. que precisamente se quieren eliminar).
    if mascara_hoja is not None:
        nucleo = nucleo & mascara_hoja
    # Un renglón oscuro eliminado a propósito no cuenta como tinta perdida.
    if lineas is not None:
        nucleo = nucleo & (~lineas)
    if bbox is not None:
        nucleo = nucleo[arr_y:abj, izq:der]

    total_nucleo = int(nucleo.sum())
    if total_nucleo >= 20:
        tasa_preservacion = float((nucleo & (alfa >= 150)).sum()) / float(total_nucleo)
    else:
        tasa_preservacion = 1.0

    motivo = "ok"
    valido = True
    if bbox is None or visibles_fuertes < 15:
        valido = False
        motivo = "sin_contenido"
    elif transparencia > TRANSPARENCIA_MAX_FIRMA:
        valido = False
        motivo = "demasiado_transparente"
    elif transparencia < TRANSPARENCIA_MIN_FIRMA:
        valido = False
        motivo = "poco_transparente"
    elif tasa_preservacion < 0.80:
        valido = False
        motivo = "perdio_tinta"

    detalle = {
        "valido": valido,
        "motivo": motivo,
        "transparencia_resultado_pct": round(transparencia, 4),
        "preservacion_tinta": round(tasa_preservacion, 4),
        "pixeles_visibles": visibles_fuertes,
    }
    return valido, detalle


def extraer_firma_digital(
    imagen: Image.Image,
    *,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
    al_avanzar: Callable[[float, float], None] | None = None,
) -> tuple[Image.Image, dict[str, object]]:
    """Extrae la firma de una imagen y devuelve ``(png_rgba, metadata)``.

    Orden estricto del pipeline:
    1. Fondo transparente real: solo recorta (sin IA).
    2. Etapa 1: detección de hoja + IA para borrar todo el fondo externo
       (mesa, silla, objetos) sin importar el color.
    3. Etapa 2: borrar líneas de cuaderno protegiendo la firma que las cruza.
    4. Etapa 3: borrar el papel con baja tolerancia a blancos y alta tolerancia a
       tinta oscura; validar transparencia y tinta preservada (con reintentos y
       respaldo protegido); recortar al contenido.

    ``al_avanzar(desde, hasta)`` se llama al empezar cada fase con el tramo de
    porcentaje que le corresponde, para mostrar el progreso en la interfaz.
    """
    avisar = al_avanzar if al_avanzar is not None else (lambda desde, hasta: None)
    avisar(*PROGRESO_IA)
    origen_full = imagen.convert("RGBA")
    formato_origen = (imagen.format or "").upper()
    tam_orig = origen_full.size
    transparencia_entrada = porcentaje_pixeles_transparentes(origen_full)

    origen = _limitar_dimension(origen_full, MAX_LADO_PROCESO)
    umbral_real = max(float(umbral_porcentaje), UMBRAL_FONDO_TRANSPARENTE_REAL)
    if transparencia_entrada >= umbral_real and origen.getchannel("A").getbbox() is not None:
        resultado = recortar_a_contenido(origen)
        return resultado, {
            "formato_origen": formato_origen,
            "tamano_original": tam_orig,
            "tamano_resultado": resultado.size,
            "transparencia_pct": round(transparencia_entrada, 4),
            "ya_transparente": True,
            "accion": "recortada",
            "metodo": "transparencia_existente",
            "transparencia_resultado_pct": round(porcentaje_pixeles_transparentes(resultado), 4),
            "preservacion_tinta": 1.0,
            "hoja_detectada": False,
            "etapa1": "sin_ia_ya_transparente",
            "lineas_cuaderno_detectadas": False,
        }

    # ---------------- ETAPA 1: hoja de papel + IA -> fondo externo fuera -------
    try:
        ia = quitar_fondo_con_ia(origen)
        if not isinstance(ia, Image.Image):
            ia = origen.copy()
        ia = ia.convert("RGBA")
    except Exception:
        ia = origen.copy()

    avisar(*PROGRESO_HOJA)
    alpha1, M_hoja, info1 = _etapa1_aislar_hoja(origen, ia)

    # Cuando la IA marcó solo tinta (no la hoja), sus trazos guían qué es la firma.
    trazos_ia = np.array(ia.getchannel("A")) >= 128
    if not 0.0002 <= float(trazos_ia.mean()) <= 0.06:
        trazos_ia = None

    rgb = np.array(origen.convert("RGB"), dtype=np.float32)
    f = _caracteristicas_color(rgb, M_hoja)
    m = _mascaras_tinta(f)

    # ---------------- ETAPA 2: líneas de cuaderno ------------------------------
    avisar(*PROGRESO_RENGLONES)
    lineas = _detectar_lineas_cuaderno(f, m["tinta_fuerte"], M_hoja)

    # ---------------- ETAPA 3: borrar el papel ---------------------------------
    avisar(*PROGRESO_PAPEL)
    det1 = _extraer_firma_determinista(
        origen, umbral_delta=20.0, f=f, m=m, lineas=lineas, alpha1=alpha1, trazos_ia=trazos_ia
    )
    ok1, ev1 = _evaluar_candidato(origen, det1, M_hoja, lineas)

    meta_base: dict[str, object] = {
        "formato_origen": formato_origen,
        "tamano_original": tam_orig,
        "transparencia_pct": round(transparencia_entrada, 4),
        "ya_transparente": False,
        "accion": "fondo_removido",
        "lineas_cuaderno_detectadas": bool(lineas.any()),
        "hoja_detectada": info1["hoja_detectada"],
        "etapa1": info1["etapa1"],
        "ia_foreground_pct": info1["ia_foreground_pct"],
    }

    if ok1:
        resultado = recortar_a_contenido(det1)
        meta_base.update(
            {
                "tamano_resultado": resultado.size,
                "metodo": "determinista",
                "transparencia_resultado_pct": round(
                    porcentaje_pixeles_transparentes(resultado), 4
                ),
                "preservacion_tinta": ev1["preservacion_tinta"],
            }
        )
        return resultado, meta_base

    det2 = _extraer_firma_determinista(
        origen, umbral_delta=11.0, f=f, m=m, lineas=lineas, alpha1=alpha1, trazos_ia=trazos_ia
    )
    ok2, ev2 = _evaluar_candidato(origen, det2, M_hoja, lineas)
    if ok2:
        resultado = recortar_a_contenido(det2)
        meta_base.update(
            {
                "tamano_resultado": resultado.size,
                "metodo": "determinista_tenue",
                "transparencia_resultado_pct": round(
                    porcentaje_pixeles_transparentes(resultado), 4
                ),
                "preservacion_tinta": ev2["preservacion_tinta"],
                "motivo_determinista_previo": ev1["motivo"],
            }
        )
        return resultado, meta_base

    # Respaldo IA protegida:
    # - Si la etapa 1 aisló una hoja (hoja_detectada=True), fuera de la hoja ya
    #   manda alfa 0 (jamás se reinserta mesa/silla detectada por IA ni papel).
    #   Dentro manda la limpieza de papel/líneas (det2) + tinta oscura protegida.
    # - Si etapa 1 solo tuvo ventana de IA, fuera de ella se conserva lo segmentado.
    a_ia = np.array(ia.getchannel("A"), dtype=np.float32)
    rgb_ia_full = np.array(ia, dtype=np.uint8)[:, :, :3].copy()

    alpha_out = np.array(det2.getchannel("A"), dtype=np.float32)
    rgb_out = np.array(det2, dtype=np.uint8)[:, :, :3].copy()

    if not info1["hoja_detectada"]:
        tomar_ia_fuera = (~M_hoja) & (a_ia > alpha_out) & (~lineas)
        rgb_out[tomar_ia_fuera] = rgb_ia_full[tomar_ia_fuera]
        alpha_out = np.where(~M_hoja, np.maximum(alpha_out, a_ia), alpha_out)
        a1_f = alpha1.astype(np.float32) / 255.0
        alpha_out = np.minimum(alpha_out, np.where(M_hoja, 255.0, a1_f * 255.0))

    # Proteger tinta oscura original dentro de la zona permitida que no sea línea.
    prot = m["tinta_fuerte"] & (~lineas) & (alpha1 > 30)
    rgb_orig_u8 = np.array(origen.convert("RGB"), dtype=np.uint8)
    falt = prot & (alpha_out < 240)
    rgb_out[falt] = rgb_orig_u8[falt]
    alpha_out[prot] = np.maximum(alpha_out[prot], 245.0)

    # Si el determinista quedó sin contenido, rescatar primer plano de IA dentro
    # de la zona permitida (alpha1 > 30) que no sea papel blanco ni línea.
    if ev2["motivo"] == "sin_contenido" or ev2["pixeles_visibles"] < 15:
        lum_ia = (
            0.299 * rgb_ia_full[:, :, 0]
            + 0.587 * rgb_ia_full[:, :, 1]
            + 0.114 * rgb_ia_full[:, :, 2]
        )
        papel_claro_en_ia = m["blanco_estricto"] & (lum_ia >= 170.0)
        zona_ok = (alpha1 > 30) & (~lineas) & (~papel_claro_en_ia)
        tomar_ia = (a_ia >= 90.0) & zona_ok & (a_ia > alpha_out)
        rgb_out[tomar_ia] = rgb_ia_full[tomar_ia]
        alpha_out = np.where(tomar_ia, a_ia, alpha_out)

    alpha_out = 255.0 * _conservar_grupo_firma(alpha_out / 255.0, f["delta_papel"], trazos_ia)

    combinado = Image.fromarray(
        np.dstack((rgb_out, np.clip(alpha_out, 0, 255).astype(np.uint8))), mode="RGBA"
    )
    resultado = recortar_a_contenido(combinado)
    _, ev_final = _evaluar_candidato(origen, combinado, M_hoja, lineas)
    meta_base.update(
        {
            "tamano_resultado": resultado.size,
            "metodo": "ia_protegida",
            "motivo_determinista": ev1["motivo"],
            "transparencia_resultado_pct": round(
                porcentaje_pixeles_transparentes(resultado), 4
            ),
            "preservacion_tinta": ev_final["preservacion_tinta"],
        }
    )
    return resultado, meta_base


def _quitar_fondo_claro_local(imagen: Image.Image) -> Image.Image:
    """Compatibilidad: limpieza local determinista de papel sin IA."""
    return _extraer_firma_determinista(imagen)


# ---------------------------------------------------------------------------
# IA rembg (local o en subprocess) y funciones públicas de conversión
# ---------------------------------------------------------------------------


def _comandos_python_rembg() -> list[list[str]]:
    """Comandos candidatos para ejecutar rembg en un Python externo (opción 2)."""
    candidatos: list[list[str]] = []

    configurado = (os.environ.get("EDUSYNC_REMBG_PYTHON") or "").strip()
    if configurado:
        candidatos.append([configurado])

    if os.name == "nt":
        for version in ("3.13", "3.12", "3.11"):
            candidatos.append(["py", f"-{version}"])
        candidatos.append(["py", "-3"])

    for nombre in ("python3.13", "python3.12", "python3.11", "python3", "python"):
        ruta = shutil.which(nombre)
        if ruta:
            candidatos.append([ruta])

    actual = str(Path(sys.executable).resolve())
    unicos: list[list[str]] = []
    vistos: set[tuple[str, ...]] = set()
    for cmd in candidatos:
        clave = tuple(cmd)
        if clave in vistos:
            continue
        vistos.add(clave)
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
import sys, types
from pathlib import Path
from PIL import Image

if "pymatting" not in sys.modules:
    def _nd(*a, **k):
        raise RuntimeError("alpha_matting deshabilitado")
    _mods = {}
    for _n in ("pymatting", "pymatting.alpha", "pymatting.foreground", "pymatting.util"):
        _m = types.ModuleType(_n)
        _m.__path__ = []
        _mods[_n] = _m
    _a = types.ModuleType("pymatting.alpha.estimate_alpha_cf")
    _a.estimate_alpha_cf = _nd
    _mods[_a.__name__] = _a
    _f = types.ModuleType("pymatting.foreground.estimate_foreground_ml")
    _f.estimate_foreground_ml = _nd
    _mods[_f.__name__] = _f
    _u = types.ModuleType("pymatting.util.util")
    _u.stack_images = _nd
    _mods[_u.__name__] = _u
    sys.modules.update(_mods)

from rembg import remove, new_session

entrada = Path(sys.argv[1])
salida = Path(sys.argv[2])
session = new_session("u2net")
with Image.open(entrada) as img:
    resultado = remove(img.convert('RGBA'), session=session)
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

    # Fallback determinista local (sin IA) si ningún Python pudo correr rembg.
    try:
        return _extraer_firma_determinista(imagen)
    except Exception as exc:
        errores.append(f"fallback_local: {exc}")

    raise RuntimeError(
        "No se pudo quitar el fondo con IA. Instala rembg[cpu] en Python 3.12/3.13 "
        "y configura EDUSYNC_REMBG_PYTHON, o usa un Python compatible. "
        + (" | ".join(errores[-3:]) if errores else "")
    )


def quitar_fondo_con_ia(imagen: Image.Image) -> Image.Image:
    """Quita el fondo con IA (`u2net` vía `rembg`).

    Estrategia:
    1. Intentar `rembg` en el Python actual (offline con el modelo integrado).
    2. Si falla, ejecutar rembg en otro intérprete compatible vía subprocess.
    3. Si no hay IA disponible, fallback determinista local.
    """
    try:
        _preparar_modelo_local()
        _instalar_stubs_pymatting()
        from rembg import remove  # type: ignore

        session = _obtener_sesion_u2net()
        resultado = remove(imagen, session=session)
        if isinstance(resultado, Image.Image):
            return resultado
        if isinstance(resultado, (bytes, bytearray)):
            from io import BytesIO

            with Image.open(BytesIO(resultado)) as img:
                return img.copy()
        return Image.fromarray(resultado)  # type: ignore[arg-type]
    except BaseException:
        return _quitar_fondo_con_ia_subprocess(imagen)


def quitar_fondo_si_es_necesario(
    imagen: Image.Image,
    *,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> Image.Image:
    """Quita el fondo solo cuando la imagen no tiene transparencia."""
    if tiene_fondo_transparente(imagen, umbral_porcentaje=umbral_porcentaje):
        return imagen
    resultado, _ = extraer_firma_digital(imagen, umbral_porcentaje=umbral_porcentaje)
    return resultado


def preparar_imagen_png(
    ruta: RutaLike,
    *,
    quitar_fondo: bool = False,
    recortar: bool = True,
    umbral_porcentaje: float = UMBRAL_TRANSPARENCIA_FONDO,
) -> Image.Image:
    """Carga una imagen y la deja lista como PNG (RGBA)."""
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
    al_avanzar: Callable[[float, float], None] | None = None,
) -> tuple[Path, dict[str, object]]:
    """Procesa una imagen al seleccionarla en la UI para extraer la firma digital.

    Reglas:
    - PNG/imagen con fondo transparente real: solo recorta (sin IA).
    - JPG/JPEG o imagen opaca: primero hoja + IA (elimina mesa/silla/objetos de
      cualquier color), luego líneas de cuaderno y por último el papel; valida
      transparencia y preservación de tinta, y recorta al contenido.

    Devuelve (ruta_destino, metadata).
    """
    origen = Path(ruta)
    imagen = cargar_imagen(origen)
    formato = (imagen.format or origen.suffix.replace(".", "")).upper()

    resultado, info = extraer_firma_digital(
        imagen, umbral_porcentaje=umbral_porcentaje, al_avanzar=al_avanzar
    )
    info["formato_origen"] = formato
    if resultado.mode != "RGBA":
        resultado = resultado.convert("RGBA")

    ruta_destino = guardar_imagen_png(resultado, destino)
    return ruta_destino, info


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
