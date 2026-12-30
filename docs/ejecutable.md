# Ejecutable de EduSync (Windows)

## Ubicación
Ejecuta `dist\EduSync\EduSync.exe` conservando intacta la carpeta `_internal\` junto al ejecutable.

## Configuración
El ejecutable **no necesita `.env`**: el inicio de sesión usa Supabase Auth y la dirección de SIMAT viene incluida.

> **Seguridad:** no entregues nunca un `.env` con `SUPABASE_DB_URL`. Contiene la contraseña de administrador de la base de datos y solo lo usa `scripts/administrar_supabase.py` en el equipo de desarrollo.
>
> Las credenciales de portales (SGES, SIMAT) y los datos institucionales ya se guardan en la base de datos local `modelo/edusync.db` (contraseñas protegidas con DPAPI de Windows), configurables desde la pestaña **Configuración** de la app.

## WebDriver / Chrome
- Selenium 4.55+ utiliza *Selenium Manager* para localizar/descargar el `chromedriver` compatible con tu Chrome instalado. La primera vez requiere conexión a internet.
- El ejecutable incluye `selenium-manager.exe` y todos los módulos de `selenium.webdriver.chrome.*` necesarios.
- Si Chrome no está instalado o Selenium Manager no puede descargar el driver, se registra el detalle técnico en `edusync_errores.log` (junto a `EduSync.exe`) y la interfaz muestra: `Ops, algo salió mal, intento de nuevo más tarde!`.

## Reconstruir el ejecutable
```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm EduSync.spec
```
