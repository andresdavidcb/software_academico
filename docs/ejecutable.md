# Ejecutable de EduSync (Windows)

## Ubicación
Ejecuta `dist\EduSync\EduSync.exe` conservando intacta la carpeta `_internal\` junto al ejecutable.

## Configuración
Coloca tu archivo `.env` en la misma carpeta que `EduSync.exe` (también se busca en el directorio actual si se lanza desde otro lugar). Consulta `.env.example` para las variables.

## WebDriver / Chrome
- Selenium 4.55+ utiliza *Selenium Manager* para localizar/descargar el `chromedriver` compatible con tu Chrome instalado. La primera vez requiere conexión a internet.
- El ejecutable incluye `selenium-manager.exe` y todos los módulos de `selenium.webdriver.chrome.*` necesarios.
- Si Chrome no está instalado o Selenium Manager no puede descargar el driver, se registra el detalle técnico en `edusync_errores.log` (junto a `EduSync.exe`) y la interfaz muestra: `Ops, algo salió mal, intento de nuevo más tarde!`.

## Reconstruir el ejecutable
```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm EduSync.spec
```
