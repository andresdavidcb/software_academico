# -*- mode: python ; coding: utf-8 -*-

import os

from PyInstaller.utils.hooks import collect_submodules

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

# Selenium 4.55 carga la mayoría de sus componentes con importlib.import_module
# en tiempo de ejecución (webdriver/__init__.py, chrome/__init__.py, bidi/cdp.py).
# PyInstaller no los detecta estáticamente: se incluyen TODOS sus submódulos.
# Además, selenium/webdriver/common/devtools no tiene __init__.py (es namespace
# package), por lo que hay que recolectar explícitamente cada versión CDP.
DEVTOOLS_VERSIONES = ('v157', 'v158', 'v159', 'latest')
SELENIUM_SUBMODULOS = (
    collect_submodules('selenium')
    + ['selenium.webdriver.common.devtools']
    + [f'selenium.webdriver.common.devtools.{v}' for v in DEVTOOLS_VERSIONES]
    + [
        sub
        for v in DEVTOOLS_VERSIONES
        for sub in collect_submodules(f'selenium.webdriver.common.devtools.{v}')
    ]
)

HIDDEN_IMPORTS = list(dict.fromkeys([
    'simat',
    'simat.auth',
    'simat.supabase_publico',
    'simat.configuracion',
    'simat.entorno',
    'simat.estado',
    'simat.evaluaciones',
    'simat.personas',
    'simat.sesion',
    'simat.sesion_guardada',
    'simat.proceso',
    'simat.texto',
    'simat.imagenes',
    'autotest',
    'interfaz',
    'textos',
    'componentes',
    'menu_base',
    'modelo_procesos',
    'menu_principal',
    'menu_finalizacion',
    'menu_inicio',
    'menu_docentes',
    'menu_configuracion',
    'menu_perfil',
    'menu_usuarios',
    'vista_login',
    'cargar_docentes',
    'consolidados_sges',
    'evaluacion_docente',
    'generar_reporte_simat',
    'matriculas_masivas',
    'reportar_reprobados',
    'sincronizar_matriculas_sges',
    'bs4',
    'soupsieve',
    # Quita-fondo con IA integrado (u2net + onnxruntime).
    # No incluimos pymatting/numba: imagenes.py evita su carga porque solo
    # se usan con alpha_matting=True (que EduSync no activa) y compilaban
    # numba en frío durante ~1-2 minutos en la primera firma.
    'rembg',
    'rembg.session_factory',
    'rembg.sessions',
    *collect_submodules('rembg.sessions'),
    'onnxruntime',
    'onnxruntime.capi._pybind_state',
    'scipy',
    'scipy.ndimage',
    'scipy.special',
    'fastjsonschema',
    # WebDriver / Selenium y librerías que importa de forma dinámica.
    *SELENIUM_SUBMODULOS,
    'trio',
    'trio_websocket',
    'websocket',
    'wsproto',
    'h11',
    'urllib3',
    'certifi',
    # Archivos Excel y variables de entorno.
    'openpyxl',
    'dotenv',
    'PIL',
    'PIL.Image',
    'PIL.ImageTk',
]))


a = Analysis(
    ['main.py'],
    pathex=['src'],
    binaries=[],
    datas=[(MODELO_ONNX, 'modelos_ia')],
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Excluimos numba/pymatting/llvmlite (se sustituyen por stubs ligeros en
    # simat.imagenes al no usarse alpha_matting) para ahorrar ~150 MB y 2 min de arranque IA.
    # psycopg solo lo usa scripts/administrar_supabase.py: el cliente no toca la BD.
    excludes=['pymatting', 'numba', 'llvmlite', 'psycopg', 'psycopg_binary'],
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
