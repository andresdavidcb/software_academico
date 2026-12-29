# -*- mode: python ; coding: utf-8 -*-

import os

# Directorio raíz del proyecto (donde está EduSync.spec).
ROOT = os.path.abspath(globals().get("SPECPATH", os.getcwd()))

# Modelo u2net integrado para que el quita-fondo IA funcione sin internet
# desde el primer clic, sin Python externo ni descargas en la PC del usuario.
# Preparar antes con: python scripts/preparar_modelo_ia.py
MODELO_ONNX = os.path.join(
    ROOT, "build_assets", "models", "u2net", "u2net.onnx"
)
if not os.path.isfile(MODELO_ONNX):
    raise SystemExit(
        f"No se encontró el modelo IA en {MODELO_ONNX}. "
        "Ejecuta: python scripts/preparar_modelo_ia.py"
    )


a = Analysis(
    ['main.py'],
    pathex=['src'],
    binaries=[],
    datas=[(MODELO_ONNX, 'modelos_ia')],
    hiddenimports=[
        'simat',
        'simat.auth',
        'simat.configuracion',
        'simat.estado',
        'simat.sesion',
        'simat.proceso',
        'simat.texto',
        'simat.imagenes',
        'cargar_docentes',
        'bs4',
        'soupsieve',
        # Quita-fondo con IA integrado (u2net + onnxruntime).
        # No incluimos pymatting/numba: imagenes.py evita su carga porque solo
        # se usan con alpha_matting=True (que EduSync no activa) y compilaban
        # numba en frío durante ~1-2 minutos en la primera firma.
        'rembg',
        'rembg.session_factory',
        'rembg.sessions',
        'onnxruntime',
        'onnxruntime.capi._pybind_state',
        'scipy',
        'scipy.ndimage',
        'scipy.special',
        'fastjsonschema',
        # Selenium 4.55+ carga estos módulos de forma dinámica (lazy imports)
        # y PyInstaller no los detecta automáticamente.
        'selenium.webdriver.chrome.options',
        'selenium.webdriver.chrome.service',
        'selenium.webdriver.chrome.webdriver',
        'selenium.webdriver.chromium.options',
        'selenium.webdriver.chromium.service',
        'selenium.webdriver.chromium.webdriver',
        'selenium.webdriver.common.selenium_manager',
        'selenium.webdriver.common.service',
        'psycopg',
        'psycopg.pq',
        'openpyxl',
        'PIL',
        'PIL.Image',
        'PIL.ImageTk',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Excluimos numba/pymatting/llvmlite (se sustituyen por stubs ligeros en
    # simat.imagenes al no usarse alpha_matting) para ahorrar ~150 MB y 2 min de arranque IA.
    excludes=['pymatting', 'numba', 'llvmlite'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='EduSync',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    # Sin UPX: evita falsos positivos de antivirus y corrupción de DLLs de onnxruntime.
    upx=False,
    upx_exclude=[],
    name='EduSync',
)
