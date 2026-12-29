from PIL import Image

from simat.imagenes import (
    convertir_imagen_a_png,
    preparar_imagen_png,
    procesar_imagen_seleccionada,
    porcentaje_pixeles_transparentes,
    recortar_a_contenido,
    tiene_fondo_transparente,
)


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
    # Firma con fondo transparente y trazos negros.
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

    # Si intenta usar IA, debe fallar la prueba: no deber?a llamarse.
    import simat.imagenes as mod

    def _no_debe_llamarse(_img):
        raise AssertionError("No se deb?a quitar fondo a un PNG ya transparente")

    monkeypatch.setattr(mod, "quitar_fondo_con_ia", _no_debe_llamarse)

    ruta, info = procesar_imagen_seleccionada(origen, destino)

    assert ruta == destino
    assert info["accion"] == "recortada"
    assert info["ya_transparente"] is True
    with Image.open(destino) as guardada:
        assert guardada.size == (14, 5)  # 10x1 de contenido + margen 2


def test_procesar_imagen_seleccionada_jpg_quita_fondo(tmp_path, monkeypatch):
    origen = tmp_path / "firma.jpg"
    destino = tmp_path / "out" / "firma.png"
    Image.new("RGB", (30, 10), (255, 255, 255)).save(origen, format="JPEG")

    import simat.imagenes as mod

    def _fake_remove(img):
        # Simula resultado de IA: fondo transparente y firma visible.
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
        assert guardada.size == (9, 5)  # 5x1 + margen 2


def test_quitar_fondo_con_ia_usa_subprocess_si_falla_local(monkeypatch):
    """Opci?n 2: si rembg local no est? disponible, usa un Python externo."""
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
