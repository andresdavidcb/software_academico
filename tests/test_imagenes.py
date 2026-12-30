import time

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from simat.imagenes import (
    cargar_imagen,
    convertir_imagen_a_png,
    extraer_firma_digital,
    preparar_imagen_png,
    procesar_imagen_seleccionada,
    porcentaje_pixeles_transparentes,
    recortar_a_contenido,
    tiene_fondo_transparente,
)


_IA_LOCAL_CACHE: bool | None = None


def _ia_local_disponible(mod) -> bool:
    """Indica si `u2net` (onnxruntime) corre en este intérprete sin subprocess."""
    global _IA_LOCAL_CACHE
    if _IA_LOCAL_CACHE is None:
        try:
            mod._obtener_sesion_u2net()
            _IA_LOCAL_CACHE = True
        except BaseException:
            _IA_LOCAL_CACHE = False
    return _IA_LOCAL_CACHE


@pytest.fixture(autouse=True)
def _ia_rapida_sin_onnx_local(monkeypatch):
    """En entornos sin onnxruntime (ej. Python 3.15) evita subprocess de ~5 s/imagen.

    Donde sí hay IA local (`.venv313` / ejecutable compilado) se ejecuta la IA
    real `u2net` en la etapa 1 (y de paso queda precargada para medir tiempos).
    """
    import simat.imagenes as mod

    if _ia_local_disponible(mod):
        yield
        return

    def _ia_simulada_local(imagen):
        return imagen.convert("RGBA")

    monkeypatch.setattr(mod, "quitar_fondo_con_ia", _ia_simulada_local)
    yield


def _prohibir_ia(mod, monkeypatch):
    def _fallo(_img):
        raise AssertionError("La extracción debió resolverse sin IA")

    monkeypatch.setattr(mod, "quitar_fondo_con_ia", _fallo)


# ---------------------------------------------------------------------------
# Pruebas originales (comportamiento base conservado)
# ---------------------------------------------------------------------------


def test_porcentaje_pixeles_transparentes():
    con_alpha = Image.new("RGBA", (10, 10), (255, 255, 255, 0))
    sin_alpha = Image.new("RGB", (10, 10), (255, 255, 255))

    assert porcentaje_pixeles_transparentes(con_alpha) == 100.0
    assert porcentaje_pixeles_transparentes(sin_alpha) == 0.0


def test_tiene_fondo_transparente_detecta_alpha():
    con_alpha = Image.new("RGBA", (10, 10), (255, 255, 255, 0))
    sin_alpha = Image.new("RGB", (10, 10), (255, 255, 255))

    assert tiene_fondo_transparente(con_alpha) is True
    assert tiene_fondo_transparente(sin_alpha) is False


def test_recortar_a_contenido_ajusta_al_area_visible():
    img = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
    for x in range(5, 15):
        img.putpixel((x, 4), (10, 10, 10, 255))

    recortada = recortar_a_contenido(img, margen=0)

    assert recortada.size == (10, 1)


def test_preparar_imagen_png_no_modifica_firma_transparente(tmp_path):
    origen = tmp_path / "firma.png"
    img = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
    for x in range(5, 15):
        img.putpixel((x, 5), (10, 10, 10, 255))
    img.save(origen)

    resultado = preparar_imagen_png(origen, quitar_fondo=True, recortar=False)

    assert resultado.mode == "RGBA"
    assert resultado.tobytes() == img.tobytes()


def test_procesar_imagen_seleccionada_png_transparente_solo_recorta(tmp_path, monkeypatch):
    origen = tmp_path / "firma.png"
    destino = tmp_path / "out" / "firma.png"
    img = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
    for x in range(5, 15):
        img.putpixel((x, 4), (10, 10, 10, 255))
    img.save(origen)

    import simat.imagenes as mod

    _prohibir_ia(mod, monkeypatch)

    ruta, info = procesar_imagen_seleccionada(origen, destino)

    assert ruta == destino
    assert info["accion"] == "recortada"
    assert info["ya_transparente"] is True
    assert info["transparencia_pct"] >= 5.0
    with Image.open(destino) as guardada:
        assert guardada.size == (14, 5)


def test_procesar_imagen_seleccionada_jpg_quita_fondo(tmp_path, monkeypatch):
    """Imagen sin tinta detectable cae al respaldo de IA (comportamiento previo)."""
    origen = tmp_path / "firma.jpg"
    destino = tmp_path / "out" / "firma.png"
    Image.new("RGB", (30, 10), (255, 255, 255)).save(origen, format="JPEG")

    import simat.imagenes as mod

    def _fake_remove(img):
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        for x in range(3, 8):
            out.putpixel((x, 2), (0, 0, 0, 255))
        return out

    monkeypatch.setattr(mod, "quitar_fondo_con_ia", _fake_remove)

    ruta, info = procesar_imagen_seleccionada(origen, destino)

    assert ruta == destino
    assert info["accion"] == "fondo_removido"
    assert info["ya_transparente"] is False
    with Image.open(destino) as guardada:
        assert guardada.format == "PNG"
        assert guardada.mode == "RGBA"
        assert guardada.size == (9, 5)


def test_quitar_fondo_con_ia_usa_subprocess_si_falla_local(monkeypatch):
    """Opción 2: si rembg local no está disponible, usa un Python externo."""
    import simat.imagenes as mod

    imagen = Image.new("RGB", (10, 10), (255, 255, 255))
    esperado = Image.new("RGBA", (10, 10), (0, 0, 0, 0))

    real_import = __import__

    def _fake_import(name, *args, **kwargs):
        if name == "rembg":
            raise ModuleNotFoundError("rembg no disponible en este Python")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", _fake_import)
    monkeypatch.setattr(mod, "_quitar_fondo_con_ia_subprocess", lambda img: esperado.copy())

    resultado = mod.quitar_fondo_con_ia(imagen)

    assert resultado.tobytes() == esperado.tobytes()


def test_convertir_imagen_a_png_convierte_jpg(tmp_path):
    origen = tmp_path / "firma.jpg"
    destino = tmp_path / "salida" / "firma.png"
    Image.new("RGB", (30, 10), (255, 255, 255)).save(origen, format="JPEG")

    ruta = convertir_imagen_a_png(origen, destino, quitar_fondo=False)

    assert ruta == destino
    assert destino.exists()
    with Image.open(destino) as guardada:
        assert guardada.format == "PNG"
        assert guardada.mode == "RGBA"


# ---------------------------------------------------------------------------
# Requisitos de extracción de firma digital (3 etapas)
# ---------------------------------------------------------------------------


def test_jpeg_blanco_no_remueve_partes_de_la_firma(tmp_path, monkeypatch):
    """Caso 1: JPEG sobre fondo blanco no debe comerse trazos claros o delgados."""
    origen = tmp_path / "firma_blanca.jpg"
    destino = tmp_path / "out" / "firma.png"

    img = Image.new("RGB", (600, 240), (255, 255, 255))
    d = ImageDraw.Draw(img)
    # Tres franjas de trazos simulando presión fuerte, media y ligera.
    d.line([(80, 50), (140, 42), (200, 54), (260, 46)], fill=(18, 18, 22), width=5)
    d.line([(80, 120), (140, 112), (200, 124), (260, 116)], fill=(85, 85, 90), width=3)
    d.line([(80, 190), (140, 182), (200, 194), (260, 186)], fill=(125, 125, 130), width=2)
    img.save(origen, format="JPEG", quality=95)

    _, info = procesar_imagen_seleccionada(origen, destino)

    assert info["accion"] == "fondo_removido"
    assert info["metodo"].startswith("determinista")
    assert info["transparencia_pct"] == 0.0

    with Image.open(destino) as guardada:
        assert guardada.mode == "RGBA"
        transparencia = porcentaje_pixeles_transparentes(guardada)
        # La mayor parte del fondo quedó transparente, pero NO todo (hay firma).
        assert 65.0 < transparencia < 99.6

        alfa = guardada.getchannel("A")
        w, h = guardada.size
        # Esquinas transparentes (sin halo de fondo blanco).
        assert alfa.getpixel((0, 0)) == 0
        assert alfa.getpixel((w - 1, h - 1)) == 0

        # Cada una de las 3 franjas de tinta conserva píxeles visibles.
        tercio = h // 3
        for idx in range(3):
            y0 = idx * tercio
            y1 = h if idx == 2 else (idx + 1) * tercio
            recorte = np.array(alfa.crop((0, y0, w, y1)))
            pixeles_fuertes = int((recorte >= 110).sum())
            assert pixeles_fuertes > 50, f"Se perdió la franja de tinta {idx}"


def test_transparencia_se_detecta_en_entrada_y_resultado(tmp_path):
    origen = tmp_path / "firma.jpg"
    img = Image.new("RGB", (400, 200), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.line([(40, 150), (120, 40), (200, 160), (300, 50), (350, 140)], fill=(15, 15, 15), width=6)
    img.save(origen, format="JPEG", quality=95)

    resultado, info = extraer_firma_digital(cargar_imagen(origen))

    assert info["transparencia_pct"] == 0.0
    assert "transparencia_resultado_pct" in info
    assert porcentaje_pixeles_transparentes(resultado) > 60.0


def test_cuaderno_renglones_removidos_sin_afectar_firma_encima(tmp_path):
    """Caso 2 y 3: remueve renglones de cuaderno, pero conserva firma que los cruza."""
    for angulo in (0, 3):
        origen = tmp_path / f"cuaderno_{angulo}.jpg"
        destino = tmp_path / "out" / f"firma_{angulo}.png"

        img = Image.new("RGB", (700, 380), (251, 251, 249))
        d = ImageDraw.Draw(img)
        # Renglones azulados de cuaderno.
        for y in range(35, 370, 34):
            d.line([(0, y), (699, y)], fill=(95, 145, 218), width=2)

        # Firma con curvas y trazos que cruzan varios renglones.
        d.line(
            [(60, 260), (120, 110), (180, 290), (250, 80), (320, 275), (390, 120), (470, 250), (600, 180)],
            fill=(20, 30, 110),
            width=5,
        )
        d.arc((90, 110, 230, 300), 20, 320, fill=(18, 18, 24), width=4)
        d.line([(150, 310), (560, 300)], fill=(25, 25, 35), width=3)

        if angulo:
            img = img.rotate(angulo, resample=Image.Resampling.BICUBIC, fillcolor=(251, 251, 249))

        img.save(origen, format="JPEG", quality=90)

        _, info = procesar_imagen_seleccionada(origen, destino)
        assert info["metodo"].startswith("determinista")
        assert info["lineas_cuaderno_detectadas"] is True

        with Image.open(destino) as guardada:
            rgba = guardada.convert("RGBA")
            arr = np.array(rgba)
            r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
            lum = 0.299 * r + 0.587 * g + 0.114 * b

            visibles = a >= 120
            n_vis = int(visibles.sum())
            assert n_vis > 800, f"No quedó firma suficiente (angulo={angulo}, n={n_vis})"

            # Píxeles de renglón celeste (luminancia alta y tono celeste).
            es_renglon_celeste = (b >= 175) & ((b.astype(int) - r.astype(int)) > 55) & (lum > 125)
            renglones_visibles = int((visibles & es_renglon_celeste).sum())
            assert renglones_visibles <= n_vis * 0.05, (
                f"Quedaron demasiados renglones visibles: {renglones_visibles}/{n_vis}"
            )

            # La gran mayoría de lo visible es tinta oscura.
            oscuros = int((visibles & (lum < 115)).sum())
            assert oscuros >= n_vis * 0.80

            # La firma ocupa varias alturas (no quedó solo una raya horizontal).
            alto = rgba.size[1]
            bandas_con_tinta = 0
            for k in range(4):
                sub = visibles[k * alto // 4 : (k + 1) * alto // 4]
                if int(sub.sum()) > 25:
                    bandas_con_tinta += 1
            assert bandas_con_tinta >= 3, "La firma quedó incompleta entre renglones"


def test_tonos_oscuros_del_cuaderno_no_se_confunden_con_tinta(tmp_path):
    """Tonos oscuros de reglas del cuaderno (azul medio y guía gris) también salen."""
    origen = tmp_path / "reglas_osc.jpg"
    destino = tmp_path / "out" / "firma.png"

    img = Image.new("RGB", (600, 300), (248, 248, 246))
    d = ImageDraw.Draw(img)
    for y in range(30, 290, 36):
        # Regla azul más intensa/oscura que la celeste común.
        d.line([(0, y), (599, y)], fill=(78, 122, 198), width=2)
        # Guía gris entre reglas.
        if y + 18 < 290:
            d.line([(0, y + 18), (599, y + 18)], fill=(160, 160, 160), width=1)

    # Firma negra encima.
    d.line([(70, 220), (140, 70), (210, 230), (290, 90), (370, 210), (510, 150)], fill=(22, 22, 28), width=5)
    img.save(origen, format="JPEG", quality=92)

    _, info = procesar_imagen_seleccionada(origen, destino)

    assert info["metodo"].startswith("determinista")
    with Image.open(destino) as guardada:
        arr = np.array(guardada.convert("RGBA"))
        r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
        visibles = a >= 110
        assert int(visibles.sum()) > 500

        # No deben quedar azules de regla ni grises de guía.
        azules_regla = visibles & ((b.astype(int) - r.astype(int)) > 45) & (b > 150)
        grises_guia = visibles & (r > 135) & (g > 135) & (b > 135)
        assert int(azules_regla.sum()) <= int(visibles.sum()) * 0.05
        assert int(grises_guia.sum()) <= int(visibles.sum()) * 0.05
        assert porcentaje_pixeles_transparentes(guardada) > 65.0


def test_papel_crema_con_gradiente_y_tonos_similares_se_vuelven_transparentes(tmp_path):
    """Blancos y tonos similares (papel crema con sombra leve) con baja tolerancia."""
    origen = tmp_path / "crema.jpg"
    destino = tmp_path / "out" / "firma.png"

    w, h = 500, 220
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for x in range(w):
        # De (243,240,232) a la izquierda a (226,223,214) a la derecha.
        t = x / float(w - 1)
        arr[:, x, 0] = int(243 - 17 * t)
        arr[:, x, 1] = int(240 - 17 * t)
        arr[:, x, 2] = int(232 - 18 * t)

    img = Image.fromarray(arr, mode="RGB")
    d = ImageDraw.Draw(img)
    d.line([(50, 150), (120, 60), (190, 160), (260, 70), (340, 150), (440, 110)], fill=(28, 28, 34), width=5)
    img.save(origen, format="JPEG", quality=93)

    _, info = procesar_imagen_seleccionada(origen, destino)

    with Image.open(destino) as guardada:
        assert info["metodo"].startswith("determinista")
        assert porcentaje_pixeles_transparentes(guardada) > 80.0
        a = guardada.getchannel("A")
        assert a.getpixel((0, 0)) == 0
        assert a.getpixel((guardada.size[0] - 1, guardada.size[1] - 1)) == 0
        assert int((np.array(a) >= 150).sum()) > 300


def test_png_con_transparencia_minima_no_se_confunde_con_fondo_quitado(tmp_path):
    """Un PNG 99.9% opaco con 2 esquinas transparentes NO tiene el fondo quitado."""
    origen = tmp_path / "casi_opaco.png"
    destino = tmp_path / "out" / "firma.png"

    img = Image.new("RGBA", (300, 150), (255, 255, 255, 255))
    for x in range(6):
        img.putpixel((x, 0), (255, 255, 255, 0))  # 6/45000 = 0.013% (> 0.01%, < 5%)
    d = ImageDraw.Draw(img)
    d.line([(30, 110), (90, 30), (150, 120), (220, 40), (270, 100)], fill=(20, 20, 25, 255), width=5)
    img.save(origen)

    _, info = procesar_imagen_seleccionada(origen, destino)

    assert info["ya_transparente"] is False
    assert info["accion"] == "fondo_removido"
    with Image.open(destino) as guardada:
        assert porcentaje_pixeles_transparentes(guardada) > 70.0


def test_foto_grande_se_procesa_rapido_y_recorta_a_la_firma(tmp_path):
    origen = tmp_path / "grande.jpg"
    destino = tmp_path / "out" / "firma.png"

    img = Image.new("RGB", (2600, 1700), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.line([(400, 1200), (700, 450), (1100, 1250), (1500, 500), (2100, 1100)], fill=(20, 20, 20), width=14)
    img.save(origen, format="JPEG", quality=92)

    t0 = time.monotonic()
    _, info = procesar_imagen_seleccionada(origen, destino)
    duracion = time.monotonic() - t0

    assert duracion < 4.0, f"Procesamiento demasiado lento: {duracion:.2f}s"
    with Image.open(destino) as guardada:
        assert guardada.size[0] < 2300
        assert guardada.size[1] < 1100
        assert porcentaje_pixeles_transparentes(guardada) > 70.0


# ---------------------------------------------------------------------------
# Etapa 1: detección de hoja + IA (fondo externo de cualquier color)
# ---------------------------------------------------------------------------


def _escena_hoja_en_mesa_con_objetos():
    """Hoja inclinada sobre mesa oscura con silla, taza negra y celular alrededor."""
    W, H = 1000, 760
    mesa = Image.new("RGB", (W, H), (96, 60, 34))
    dm = ImageDraw.Draw(mesa)
    for y in range(0, H, 22):
        dm.line([(0, y), (W, y + 4)], fill=(78, 46, 25), width=4)

    # Silla azul oscura detrás de la hoja (arriba a la derecha).
    dm.ellipse((700, -40, 1080, 220), fill=(32, 58, 110))
    # Taza negra a la izquierda y celular negro abajo (fuera de la hoja).
    dm.ellipse((20, 260, 115, 365), fill=(18, 18, 22))
    dm.rectangle((40, 285, 105, 355), fill=(14, 14, 18))
    dm.rectangle((760, 640, 920, 745), fill=(20, 22, 28))

    poly = [(150, 90), (855, 115), (825, 650), (130, 625)]
    papel = Image.new("RGB", (W, H), (248, 248, 245))
    dp = ImageDraw.Draw(papel)
    for y in range(140, 640, 38):
        dp.line([(135, y), (850, y + 8)], fill=(100, 148, 218), width=2)
    dp.line([(210, 470), (300, 230), (390, 510), (490, 220), (600, 480), (730, 330)], fill=(20, 26, 105), width=6)
    dp.arc((250, 210, 470, 520), 25, 315, fill=(18, 18, 24), width=5)
    dp.line([(200, 545), (740, 535)], fill=(22, 22, 30), width=4)

    mask_hoja = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask_hoja).polygon(poly, fill=255)
    escena = Image.composite(papel, mesa, mask_hoja)
    return escena, np.array(mask_hoja) > 0


def _verificar_solo_firma_sobre_transparente(resultado: Image.Image, mask_hoja: np.ndarray):
    """Comprueba que solo hay tinta dentro de la hoja (ni mesa, ni taza, ni silla)."""
    from scipy import ndimage as ndi

    assert resultado.mode == "RGBA"
    bbox = resultado.getchannel("A").getbbox()
    assert bbox is not None

    # Reubicar el recorte en el marco original para comparar con la máscara real.
    lienzo = Image.new("RGBA", (mask_hoja.shape[1], mask_hoja.shape[0]), (0, 0, 0, 0))
    lienzo.paste(resultado, (bbox[0] - 2 if bbox[0] >= 2 else 0, 0))  # solo para ancho
    # Mejor: usar directamente extraer/recorte con coordenadas conocidas abajo.
    return lienzo


def test_etapa1_hoja_mesa_y_objetos_con_mascara_ia(monkeypatch):
    """Etapa 1 borra mesa, silla, taza y celular (aunque la IA incluya flecos de mesa)."""
    import simat.imagenes as mod
    from scipy import ndimage as ndi

    escena, mask_hoja = _escena_hoja_en_mesa_con_objetos()
    # Máscara de IA simulada: cubre la hoja pero se sale ~6 px hacia la mesa/silla
    # (borde blando típico de u2net) y no toca la taza ni el celular.
    mask_ia = ndi.binary_dilation(mask_hoja, iterations=6)
    ia_rgba = escena.convert("RGBA")
    ia_rgba.putalpha(Image.fromarray((mask_ia * 255).astype(np.uint8)))

    llamadas = {"n": 0}

    def _fake_ia(imagen):
        llamadas["n"] += 1
        out = ia_rgba.copy()
        return out.resize(imagen.size, Image.Resampling.BILINEAR)

    monkeypatch.setattr(mod, "quitar_fondo_con_ia", _fake_ia)

    resultado, info = mod.extraer_firma_digital(escena)

    assert llamadas["n"] == 1, "La IA debió ejecutarse primero en la etapa 1"
    assert info["accion"] == "fondo_removido"
    assert info["ya_transparente"] is False
    assert info["hoja_detectada"] is True
    assert info["etapa1"] in ("ia_hoja", "ia_hoja_geometrica")

    # Reubicar el resultado recortado en su posición original del lienzo.
    # La firma original ocupa x en [200..740], y en [210..548]; como se recorta
    # al contenido, basta comprobar que ningún píxel visible es fondo externo
    # ni papel/renglón, y que los colores visibles son tinta oscura de la firma.
    # int: en uint8 la resta r - b desborda y los azules parecerían madera.
    arr = np.array(resultado).astype(int)
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    vis = a >= 110
    n_vis = int(vis.sum())
    assert n_vis > 1500, f"Firma insuficiente tras borrar fondo externo: {n_vis}"

    lum = 0.299 * r + 0.587 * g + 0.114 * b
    # Ningún píxel de madera/mantel claro/silla clara/papel blanco debe sobrevivir.
    papel_o_claro = (lum >= 150) & (a >= 110)
    madera_marron = (r > 80) & (r - b > 35) & (g > 40)
    assert int(papel_o_claro.sum()) <= n_vis * 0.01
    assert int(madera_marron.sum()) == 0

    # Los objetos negros externos (taza/celular) no están junto a la firma: como
    # el resultado está recortado a la firma, su ancho no debe abarcar la mesa.
    assert resultado.size[0] < 650
    assert resultado.size[1] < 450
    assert porcentaje_pixeles_transparentes(resultado) > 60.0


def test_etapa1_con_ia_real_u2net_elimina_fondo_externo():
    """Extremo a extremo con u2net real (cuando hay onnxruntime local)."""
    import simat.imagenes as mod
    from scipy import ndimage as ndi

    if not _ia_local_disponible(mod):
        pytest.skip("Sin onnxruntime local en este intérprete")

    escena, mask_hoja = _escena_hoja_en_mesa_con_objetos()
    resultado, info = mod.extraer_firma_digital(escena)

    assert info["hoja_detectada"] is True
    assert info["accion"] == "fondo_removido"

    # int: en uint8 la resta r - b desborda y los azules parecerían madera.
    arr = np.array(resultado).astype(int)
    r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
    vis = a >= 110
    n_vis = int(vis.sum())
    assert n_vis > 1500

    # Nada de madera marrón, silla azul clara ni papel fuera de la hoja.
    madera_marron = (r > 80) & (r - b > 35) & (g > 40)
    assert int(madera_marron.sum()) == 0
    # Tamaño acotado a la firma: ni la taza de la izquierda ni el celular entran.
    assert resultado.size[0] < 680
    assert resultado.size[1] < 460

    # La tinta oscura de la firma se conserva en abundancia.
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    assert int((vis & (lum < 115)).sum()) >= n_vis * 0.80
    assert porcentaje_pixeles_transparentes(resultado) > 60.0
    assert 40.0 <= info["transparencia_resultado_pct"] <= 99.6


def test_raya_horizontal_unica_de_firma_no_se_borra_como_renglon():
    """Una sola raya gris horizontal de la firma sobre papel blanco se conserva."""
    img = Image.new("RGB", (640, 320), (252, 252, 250))
    d = ImageDraw.Draw(img)
    # Raya gris media única (no hay cuaderno).
    d.line([(40, 255), (600, 255)], fill=(140, 140, 145), width=2)
    d.line([(70, 210), (150, 70), (230, 220), (320, 60), (410, 205), (540, 130)], fill=(22, 24, 32), width=5)

    resultado, info = extraer_firma_digital(img)

    assert info["lineas_cuaderno_detectadas"] is False
    arr = np.array(resultado)
    a = arr[:, :, 3]
    vis = a >= 110
    assert int(vis.sum()) > 500

    # Comprobar que sobreviven píxeles de la raya horizontal inferior.
    # La firma recortada conserva su parte baja con muchos píxeles visibles.
    h = resultado.size[1]
    banda_baja = vis[int(h * 0.82):]
    assert int(banda_baja.sum()) > 300


# ---------------------------------------------------------------------------
# Etapa 2: rayado oscuro detectado por geometría (no por color)
# ---------------------------------------------------------------------------


def _hoja_rayada(*, regla=(82, 106, 134), angulo=0.0, cuadricula=False, sombra=0.0, rayas=True, subrayados=0):
    """Firma sobre papel rayado. Devuelve la foto y la máscara real de la firma."""
    W, H = 1100, 620
    papel = (222, 230, 238)
    firma = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(firma)
    d.line([(200, 400), (290, 170), (380, 420), (470, 190), (560, 410), (700, 260), (840, 380)], fill=255, width=9)
    d.arc((230, 200, 450, 430), 20, 320, fill=255, width=8)
    d.ellipse((600, 165, 612, 177), fill=255)  # punto suelto, como el de una i
    for k in range(subrayados):
        d.line([(190, 470 + k * 26), (860, 462 + k * 26)], fill=255, width=8)

    hoja = Image.new("RGB", (W, H), papel)
    r = ImageDraw.Draw(hoja)
    if rayas:
        for y in range(60, H, 62):
            r.line([(0, y), (W, y)], fill=regla, width=4)
        for x in range(110, W, 62) if cuadricula else (110,):
            r.line([(x, 0), (x, H)], fill=regla, width=4)
    hoja = hoja.rotate(angulo, resample=Image.Resampling.BICUBIC, fillcolor=papel)

    foto = Image.composite(Image.new("RGB", (W, H), (14, 28, 60)), hoja, firma)
    foto = foto.filter(ImageFilter.GaussianBlur(1.2))
    luz = 1.0 - sombra * np.linspace(0.0, 1.0, W)[None, :, None]
    ruido = np.random.default_rng(1).normal(0, 3, (H, W, 1))
    arr = np.clip(np.array(foto).astype(float) * luz + ruido, 0, 255).astype(np.uint8)
    return Image.fromarray(arr), np.array(firma) > 127


@pytest.mark.parametrize(
    "opciones",
    [
        {},
        {"angulo": 5},
        {"angulo": -9},
        {"cuadricula": True, "angulo": 2},
        {"regla": (190, 95, 100)},
        {"sombra": 0.45, "angulo": 3},
        {"subrayados": 1, "angulo": 2},
        {"rayas": False, "subrayados": 2},
    ],
    ids=["oscuro", "inclinado", "inclinado_inverso", "cuadricula", "rojo", "sombra", "subrayado", "liso_subrayado"],
)
def test_rayado_oscuro_se_borra_y_la_firma_se_conserva(opciones, monkeypatch):
    """Renglones casi tan oscuros como la tinta salen; trazos y subrayados quedan."""
    import simat.imagenes as mod
    from scipy import ndimage as ndi

    foto, firma = _hoja_rayada(**opciones)
    monkeypatch.setattr(mod, "quitar_fondo_con_ia", lambda imagen: imagen.copy())
    # Sin recorte final, para comparar en las mismas coordenadas que la foto.
    monkeypatch.setattr(mod, "recortar_a_contenido", lambda imagen, margen=2: imagen)

    resultado, _ = mod.extraer_firma_digital(foto)
    visible = np.array(resultado)[:, :, 3] >= 60

    nucleo = ndi.binary_erosion(firma, iterations=2)
    cerca = ndi.binary_dilation(firma, iterations=5)
    assert (visible & nucleo).sum() >= 0.98 * nucleo.sum(), "Se perdió parte de la firma"
    assert (visible & ~cerca).sum() <= 0.005 * firma.sum(), "Quedaron renglones visibles"


# ---------------------------------------------------------------------------
# Fotos con poca luz: firma completa y recorte ajustado
# ---------------------------------------------------------------------------


def _foto_firma_fina(caso: str):
    """Firma fina de dos palabras. Devuelve la foto y la máscara real de la firma."""
    W, H = 900, 1200
    firma = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(firma)
    # Primera palabra (izquierda) y segunda (derecha), subiendo como al firmar.
    d.line([(150, 860), (190, 740), (225, 850)], fill=255, width=4)
    d.line([(160, 815), (260, 785)], fill=255, width=4)
    d.line([(265, 840), (285, 790), (300, 835), (320, 780)], fill=255, width=4)
    d.arc((380, 690, 480, 830), 40, 320, fill=255, width=4)
    d.line([(470, 790), (500, 750), (520, 785), (560, 640), (575, 760), (640, 730)], fill=255, width=4)

    rng = np.random.default_rng(3)
    papel = np.full((H, W, 3), (196.0, 196.0, 190.0))
    if caso == "sombra":
        yy, xx = np.mgrid[0:H, 0:W]
        luz = 1.0 - 0.65 * np.clip(np.hypot((xx - 300) / 900, (yy - 850) / 1200), 0, 1)
        papel *= luz[:, :, None]
    elif caso == "motas":
        papel[:] = (156, 146, 128)
        for y, x in zip(rng.integers(5, H - 5, 150), rng.integers(5, W - 5, 150)):
            papel[y : y + 3, x : x + 3] -= 42
    elif caso == "tarjeta":
        # Tarjeta clara sobre un piso casi igual de claro, con un objeto y juntas.
        fondo = np.full((H, W, 3), (214.0, 216.0, 214.0))
        fondo[:420, 300:] = (96, 56, 28)
        fondo[:, 40:46] = (150, 150, 148)
        fondo[1080:, 200:330] = (120, 118, 110)
        fondo[560:1000, 90:760] = (182, 182, 196)
        fondo[558:561, 90:760] = fondo[1000:1003, 90:760] = (120, 120, 126)
        papel = fondo
    papel += rng.normal(0, 2.0, (H, W, 1))
    base = Image.fromarray(np.clip(papel, 0, 255).astype(np.uint8))
    tinta = Image.new("RGB", (W, H), (52, 44, 120))
    foto = Image.composite(tinta, base, firma).filter(ImageFilter.GaussianBlur(0.8))
    return foto, np.array(firma) > 127


@pytest.mark.parametrize("caso", ["sombra", "motas", "tarjeta"])
def test_foto_dificil_conserva_firma_completa_y_recorte_ajustado(caso, monkeypatch):
    """Ni firma cortada (IA parcial) ni lienzo enorme por motas o restos del fondo."""
    import simat.imagenes as mod
    from scipy import ndimage as ndi

    foto, firma = _foto_firma_fina(caso)

    def _ia_parcial(imagen):
        # Como u2net con poca luz: solo reconoce la segunda palabra.
        alfa = ndi.binary_dilation(firma, iterations=2)
        alfa[:, :380] = False
        salida = imagen.convert("RGBA")
        salida.putalpha(Image.fromarray((alfa * 255).astype(np.uint8)))
        return salida

    monkeypatch.setattr(mod, "quitar_fondo_con_ia", _ia_parcial)
    completo = {}
    recortar = mod.recortar_a_contenido

    def _recortar(imagen, margen=2):
        completo["imagen"] = imagen
        return recortar(imagen, margen)

    monkeypatch.setattr(mod, "recortar_a_contenido", _recortar)
    resultado, _ = mod.extraer_firma_digital(foto)

    visible = np.array(completo["imagen"])[:, :, 3] >= 60
    nucleo = ndi.binary_erosion(firma, iterations=1)
    assert (visible & nucleo).sum() >= 0.97 * nucleo.sum(), "La firma quedó cortada"

    ys, xs = np.nonzero(firma)
    assert resultado.width <= xs.max() - xs.min() + 25, "El lienzo es más ancho que la firma"
    assert resultado.height <= ys.max() - ys.min() + 25, "El lienzo es más alto que la firma"
