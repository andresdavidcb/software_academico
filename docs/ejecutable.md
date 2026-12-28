# Ejecutable de EduSync (Windows)

## Ubicación
Ejecuta `dist\EduSync\EduSync.exe` conservando intacta la carpeta `_internal\` junto al ejecutable.

## Configuración
Para **desarrollo local**, EduSync busca `.env` junto a `EduSync.exe` o en el directorio desde el que se lanza. Consulta `.env.example` para las variables.

> **Seguridad al distribuir a clientes:** no entregues `.env` con `SUPABASE_DB_URL` junto al ejecutable. Esa cadena contiene la contraseña del superusuario `postgres` de la base de datos y cualquiera con acceso a la carpeta puede abrirla con un Bloc de notas y tomar control total de Supabase. Meter el `.env` dentro del `.exe` tampoco lo protege (PyInstaller es extraíble). La guía para eliminar por completo `.env` y los secretos de la versión distribuida está en [`migracion_auth_supabase_segura.md`](./migracion_auth_supabase_segura.md).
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
