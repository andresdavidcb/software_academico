# Cómo compilar y distribuir EduSync (con IA de firmas integrada)

## Para usuarios finales (sin git ni Python)

**No hace falta `git clone` ni instalar Python ni descargar modelos.**

El programa compilado es autocontenido e incluye el quita-fondo con IA
(`u2net` + `onnxruntime`) dentro de la carpeta `_internal/modelos_ia`.

1. Recibe el archivo `EduSync.zip` (o la carpeta `dist/EduSync` completa).
2. Extrae el ZIP donde quieras (por ejemplo, en `C:\EduSync` o Escritorio).
3. Entra en la carpeta extraída `EduSync` y ejecuta **`EduSync.exe`**.
   - No ejecutes `EduSync.exe` aislado sin el resto de la carpeta: necesita
     `_internal` para abrir y para el modelo de IA.
4. La primera vez que quites el fondo de una firma puede tardar unos segundos
   mientras el motor de IA se inicializa en memoria; las siguientes son rápidas.
5. **Google Chrome debe estar instalado** en la PC del usuario para los procesos
   que abren SIMAT o SGES. El ejecutable ya incluye Selenium y el gestor de
   controladores (`selenium-manager.exe`) para localizar/descargar ChromeDriver,
   pero el navegador Chrome lo instala el usuario (o la institución).
6. No hace falta ningún archivo `.env`. Las credenciales de los
   portales se guardan en Configuración dentro del programa (cifradas con DPAPI).

## Para desarrolladores que compilan desde `git clone`

Solo en este caso se usa `git` para obtener el **código fuente** (puedes clonarlo
en cualquier carpeta, no requiere una ruta específica):

```bat
git clone https://github.com/andresdavidcb/software_academico.git
cd software_academico
```

### Requisito: Python 3.13 (64 bits)

La compilación debe hacerse con **Python 3.13**, no con 3.15:
`onnxruntime` todavía no publica ruedas (`wheels`) para Python 3.15.

```bat
py -3.13 -m venv .venv313
.venv313\Scripts\python.exe -m pip install --upgrade pip
.venv313\Scripts\python.exe -m pip install "beautifulsoup4>=4.12" "openpyxl>=3.1" "Pillow>=10.0" "psycopg[binary]>=3.2" "python-dotenv>=1.0" "selenium>=4.30" "rembg[cpu]>=2.0.50" pyinstaller pytest
.venv313\Scripts\python.exe -m pip install --no-deps -e .
```

> Nota: `pyproject.toml` usa `rembg[cpu]`, que instala `onnxruntime`. Instalar
> `rembg` sin `[cpu]` deja al paquete sin motor ONNX.

### 1. Descargar y verificar el modelo `u2net` (una sola vez por clon)

`u2net.onnx` pesa ~176 MB y **no se sube a git** (`build_assets/` está en
`.gitignore`). Descárgalo con el script incluido, que verifica su MD5 oficial:

```bat
.venv313\Scripts\python.exe scripts/preparar_modelo_ia.py
```

### 2. Generar el ejecutable

Abre `scripts/generar_exe.py`, ajusta las dos variables del comienzo y ejecútalo
(sirve el botón Run de PyCharm):

| Variable | `True` | `False` |
| --- | --- | --- |
| `BACKUP` | Guarda la versión actual en `dist\anterior\<fecha>` | La reemplaza sin copia |
| `TESTS` | Prueba el código antes de compilar y el `.exe` después | No realiza pruebas |

Para cambiarlas en una sola ejecución, sin editar el archivo:

```bat
python scripts/generar_exe.py --backup false --tests false
```

El resultado queda en `dist\EduSync` y `dist\EduSync.zip` (limpio, para clientes). La
versión actual no se toca hasta que la nueva está lista, y sus datos locales se conservan.
Con cualquier combinación se comprueba que no viajen `.env`, bases de datos ni firmas.

> La primera vez que se abre un `.exe` recién generado o descomprimido puede pasar cerca
> de un minuto sin que aparezca la ventana: el antivirus revisa los programas nuevos sin
> firma digital. Las siguientes veces abre en segundos. Con `TESTS = True` esa espera
> ocurre durante las autopruebas; en el equipo de cada cliente ocurrirá una vez.

Los pasos 3 y 4 describen lo mismo a mano, por si hace falta revisar algo.

#### Compilar a mano

> Este comando borra `dist\EduSync`, incluidos los datos guardados en su carpeta `modelo`.

```bat
.venv313\Scripts\python.exe -m PyInstaller --noconfirm --clean EduSync.spec
```

Resultado: carpeta `dist\EduSync` con `EduSync.exe`.

> Nota sobre WebDriver/Selenium: Selenium carga muchos módulos con
> `importlib.import_module` (Chrome, `Keys`, `ActionChains`, BiDi/CDP, `devtools`).
> `EduSync.spec` ya incluye `collect_submodules` para todo `selenium` y sus
> carpetas `devtools` (`v157`, `v158`, `v159`, `latest`), además de `trio`,
> `trio-websocket`, `websocket-client` y `wsproto`, y el hook oficial copia
> `selenium-manager.exe` en `_internal/selenium/webdriver/common/windows/`.

### 3. Verificar compilación

Autoprueba de WebDriver y dependencias (no abre Chrome ni usa red):

```bat
dist\EduSync\EduSync.exe --check-deps build_assets\autotest\deps.json
type build_assets\autotest\deps.json
```

Debe mostrar `"ok": true`, `"selenium_manager_existe": true` y `"errores": []`.

Autoprueba del modelo IA integrado (funciona sin red y no abre ventanas):

```bat
dist\EduSync\EduSync.exe --check-ia build_assets\autotest\salida.png
type build_assets\autotest\salida.json
```

Debe mostrar `"ok": true` y `"alpha_extrema": [0, 255]` (o similar con mínimo 0).

Autoprueba de conexión con el servidor de acceso (necesita internet, no `.env`):

```bat
dist\EduSync\EduSync.exe --check-login build_assets\autotest\login.json
type build_assets\autotest\login.json
```

Debe mostrar `"ok": true`. Luego ejecuta la interfaz normal:

```bat
dist\EduSync\EduSync.exe
```

### 4. Empaquetar para entregar

Comprime **toda la carpeta `dist\EduSync`** en un ZIP (por ejemplo
`EduSync.zip`). No incluyas archivos `.env`, `modelo/edusync.db` ni contraseñas.
