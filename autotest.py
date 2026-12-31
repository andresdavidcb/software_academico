"""Autopruebas del ejecutable de EduSync, sin abrir la interfaz.

Uso: ``EduSync.exe --check-deps [salida.json]`` (también ``--check-ia`` y
``--check-login``). Ver ``docs/compilar_ejecutable.md``.
"""

from __future__ import annotations

from pathlib import Path


def _autotest_ia(ruta_salida: Path) -> int:
    """Autoprueba interna del modelo IA empaquetado, sin abrir la interfaz.

    Genera una imagen sintética, quita el fondo con IA y guarda el PNG junto a
    un JSON con el resultado. Devuelve código 0 si el recorte IA funcionó.
    """
    import json
    import traceback

    from PIL import Image, ImageDraw

    try:
        from simat.imagenes import quitar_fondo_con_ia

        imagen = Image.new("RGB", (200, 120), (255, 255, 255))
        draw = ImageDraw.Draw(imagen)
        draw.ellipse((60, 25, 140, 95), fill=(20, 20, 20))
        resultado = quitar_fondo_con_ia(imagen).convert("RGBA")
        ruta_salida.parent.mkdir(parents=True, exist_ok=True)
        resultado.save(ruta_salida, format="PNG")
        info = {
            "ok": False,
            "size": list(resultado.size),
            "alpha_extrema": list(resultado.getchannel("A").getextrema()),
        }
        codigo = 0 if info["alpha_extrema"][0] == 0 else 2
        info["ok"] = codigo == 0
    except Exception:
        info = {"ok": False, "error": traceback.format_exc()}
        codigo = 1

    ruta_salida.with_suffix(".json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return codigo


def _autotest_dependencias(ruta_salida: Path) -> int:
    """Verifica dentro del .exe las dependencias de WebDriver y módulos clave.

    No abre el navegador ni hace peticiones de red: solo importa los módulos que
    Selenium carga dinámicamente y comprueba que `selenium-manager.exe` exista
    y pueda ejecutarse.
    """
    import importlib
    import json
    import subprocess
    import time
    import traceback

    from simat.imagenes import _instalar_stubs_pymatting, _preparar_modelo_local

    # EduSync excluye pymatting/numba (no usa alpha_matting): los stubs deben
    # instalarse antes de importar rembg, igual que en simat.imagenes.
    _preparar_modelo_local()
    _instalar_stubs_pymatting()

    modulos = [
        # Proyecto, interfaz MVC y procesos (usan selenium, bs4, openpyxl, etc.)
        "interfaz",
        "textos",
        "componentes",
        "menu_base",
        "modelo_procesos",
        "menu_principal",
        "menu_finalizacion",
        "menu_inicio",
        "menu_docentes",
        "menu_configuracion",
        "menu_perfil",
        "menu_usuarios",
        "vista_login",
        "cargar_docentes",
        "consolidados_sges",
        "evaluacion_docente",
        "generar_reporte_simat",
        "matriculas_masivas",
        "reportar_reprobados",
        "sincronizar_matriculas_sges",
        "simat.sesion",
        "simat.sesion_guardada",
        "simat.auth",
        "simat.supabase_publico",
        "simat.configuracion",
        "simat.estado",
        "simat.evaluaciones",
        "simat.personas",
        # WebDriver / Selenium y carga dinámica
        "selenium",
        "selenium.webdriver",
        "selenium.webdriver.chrome.options",
        "selenium.webdriver.chrome.service",
        "selenium.webdriver.chrome.webdriver",
        "selenium.webdriver.chrome.remote_connection",
        "selenium.webdriver.chromium.options",
        "selenium.webdriver.chromium.service",
        "selenium.webdriver.chromium.webdriver",
        "selenium.webdriver.common.driver_finder",
        "selenium.webdriver.common.selenium_manager",
        "selenium.webdriver.common.service",
        "selenium.webdriver.common.keys",
        "selenium.webdriver.common.action_chains",
        "selenium.webdriver.common.proxy",
        "selenium.webdriver.common.devtools.v157",
        "selenium.webdriver.common.devtools.v158",
        "selenium.webdriver.common.devtools.v159",
        "selenium.webdriver.common.devtools.latest",
        "selenium.webdriver.common.bidi.cdp",
        "selenium.webdriver.common.bidi.session",
        "selenium.webdriver.common.bidi.browsing_context",
        "selenium.webdriver.common.bidi.network",
        "selenium.webdriver.common.bidi.input",
        "selenium.webdriver.remote.websocket_connection",
        "selenium.webdriver.remote.script",
        "selenium.webdriver.support.ui",
        "selenium.webdriver.support.expected_conditions",
        "trio",
        "trio_websocket",
        "websocket",
        "wsproto",
        # Otras librerías de los procesos
        "bs4",
        "soupsieve",
        "openpyxl",
        "dotenv",
        "urllib3",
        "certifi",
        "PIL.Image",
        "PIL.ImageTk",
        "rembg",
        "onnxruntime",
    ]
    errores: list[str] = []
    tiempos: dict[str, float] = {}
    t0 = time.monotonic()
    for nombre in modulos:
        try:
            importlib.import_module(nombre)
        except Exception as error:
            errores.append(f"{nombre}: {error!r}")
    tiempos["importar_modulos_s"] = round(time.monotonic() - t0, 2)

    info: dict[str, object] = {"modulos_verificados": len(modulos)}
    try:
        from selenium import __version__ as selenium_version, webdriver
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.common.selenium_manager import SeleniumManager

        # Atributos lazy de selenium.webdriver (usan import_module internamente)
        for attr in (
            "Chrome", "ChromeOptions", "ChromeService",
            "ActionChains", "Keys", "Proxy",
        ):
            getattr(webdriver, attr)

        # Crear objetos de configuración sin lanzar el navegador.
        webdriver.ChromeOptions()
        Service()

        # Localizar y ejecutar el binario selenium-manager incluido en el paquete.
        binario = Path(SeleniumManager._get_binary()).resolve()
        info["selenium_version"] = selenium_version
        info["selenium_manager_binario"] = str(binario)
        info["selenium_manager_existe"] = binario.is_file()
        if not binario.is_file():
            errores.append(f"No existe el binario selenium-manager: {binario}")
        else:
            ts = time.monotonic()
            proc = subprocess.run(
                [str(binario), "--version"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            tiempos["selenium_manager_version_s"] = round(time.monotonic() - ts, 2)
            info["selenium_manager_returncode"] = proc.returncode
            info["selenium_manager_version"] = (proc.stdout or "").strip()
            if proc.returncode != 0:
                errores.append(
                    f"selenium-manager salió con {proc.returncode}: {proc.stderr}"
                )

        # Carga dinámica de CDP para la versión soportada por Selenium.
        from selenium.webdriver.common.bidi.cdp import import_devtools
        import_devtools(159)
        info["cdp_devtools_cargado"] = True
    except Exception:
        info["error_general"] = traceback.format_exc()
        errores.append(traceback.format_exc(limit=3))

    info["errores"] = errores
    info["tiempos"] = tiempos
    info["ok"] = not errores
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    ruta_salida.write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0 if info["ok"] else 1


def _autotest_login(ruta_salida: Path) -> int:
    """Comprueba que el .exe llega al servidor de acceso (requiere internet).

    Usa un usuario inexistente: lo correcto es que el servidor lo rechace.
    """
    import json

    from simat.auth import AuthError, autenticar_usuario

    try:
        autenticar_usuario("autotest-inexistente", "autotest")
        mensaje = "El servidor aceptó un usuario inexistente"
    except AuthError as error:
        mensaje = str(error)
    ok = mensaje == "Usuario o contraseña incorrectos."
    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    ruta_salida.write_text(
        json.dumps({"ok": ok, "respuesta": mensaje}, ensure_ascii=False), encoding="utf-8"
    )
    return 0 if ok else 1


# Opción de la línea de comandos: (autoprueba, archivo de salida por defecto).
AUTOTESTS = {
    "--check-login": (_autotest_login, "autotest_login.json"),
    "--check-deps": (_autotest_dependencias, "autotest_deps.json"),
    "--check-ia": (_autotest_ia, "autotest_ia.png"),
}


def ejecutar_autotest(argumentos: list[str]) -> int | None:
    """Ejecuta la autoprueba pedida y devuelve su código, o ``None`` si no hay ninguna."""
    for opcion, (autotest, salida) in AUTOTESTS.items():
        if opcion in argumentos:
            siguiente = argumentos[argumentos.index(opcion) + 1 :]
            return autotest(Path(siguiente[0] if siguiente else salida))
    return None
