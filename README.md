# simat

Automatización con Selenium del portal SIMAT. El script inicia sesión con
las credenciales de `.env`, entra a **Matrícula → Registrar Reprobados**,
selecciona la institución y busca en el portal el documento de cada
estudiante marcado como **Reprobado** en el consolidado de Excel.

Si la búsqueda devuelve resultados, marca la casilla **Reprobar**
(localizada como `#mainDiv input[type="checkbox"]`) y presiona el botón
**Guardar** (`#mainDiv ... form/table[1] ... input[2]`); si la tabla está
vacía, ignora al estudiante.

Cada estudiante guardado se agrega a
`consolidados/Estudiantes_Reprobados_Coincidencias.csv`. En cada ejecución
se leen las identificaciones ya registradas en ese CSV y se excluyen, de
modo que solo se procesan los reprobados nuevos del consolidado.

## Requisitos

- Python 3.13+
- Google Chrome instalado (Selenium Manager descarga el driver)

## Instalación

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## Configuración

Los datos se diligencian en la sección Configuración de la aplicación. Para el
inicio de sesión y los usuarios, consulta `docs/supabase_login_setup.md`.

Opcionalmente, en desarrollo, un archivo `.env` en la raíz (no se versiona):

```dotenv
SIMAT_USUARIO=...
SIMAT_CONTRASENA=...
```

## Datos de entrada

El script lee `consolidados/Estudiantes_Consolidado_Final.xlsx`, toma las
filas cuya columna **Situación Académica** sea `Reprobado` y usa el valor
de la columna **Identificación** para buscarlas en el portal.

### Catálogo de sedes

Mientras no exista la base de datos, `consolidados/sedes.csv` servirá como
tabla de referencia. Debe tener al menos una columna de código y otra de
nombre:

```csv
codigo,nombre
PRE,Preescolar
ALM,Almacén
```

El lector `simat.sedes` acepta mayúsculas y tildes en los encabezados,
separador `,` o `;`, y variantes como `ID`/`Code` para el código y
`Nombre Sede`/`Sede` para el nombre. `buscar_sede()` compara sin
distinguir mayúsculas ni tildes. El archivo aún no existe en el
repositorio; se agregará cuando se hagan las pruebas.

## Arquitectura

El código común a todos los procesos vive en el paquete `simat`:

- `simat.sesion`: carga de credenciales, apertura de Chrome, login,
  helpers de clic/escritura, esperas de carga y de DOM estable, manejo de
  alertas y búsqueda/selección de la institución.
- `simat.proceso.ProcesoSimat`: clase base con el ciclo de vida común
  (`preparar` → credenciales → abrir navegador → login → `procesar` →
  cerrar). Cada proceso solo implementa su trabajo específico.
- `simat.texto.normalizar`: comparación de textos sin mayúsculas ni tildes.
- `simat.consolidado` y `simat.reportes`: lectura del Excel y del CSV.
- `simat.sedes`: lectura del catálogo `consolidados/sedes.csv` (tabla de
  referencia provisional antes de la base de datos).

Los procesos concretos heredan de `ProcesoSimat`:

| Archivo | Clase | Estado |
| --- | --- | --- |
| `reportar_reprobados.py` | `ReportadorReprobados` | Completo |
| `matriculas_masivas.py` | `MatriculadorMasivo` | Navega a Promoción y matrícula oficial, busca y selecciona la institución; formulario pendiente |

Para agregar un proceso nuevo basta con crear una subclase de
`ProcesoSimat` e implementar `procesar(driver)` (y `preparar()` si hay que
leer datos antes de abrir el navegador).

## Uso

Desde la raíz del proyecto:

```powershell
python main.py
```

`main.py` abre la interfaz gráfica. También se puede abrir directamente
con `python interfaz.py`.

### Interfaz gráfica

Ventana de 640x480 con los botones **Reportar reprobados** (pide
confirmación antes de ejecutar el proceso) y **Matrículas masivas** (abre
la sesión, navega a **Matrícula → Promoción y matrícula oficial** y
ejecuta `MatriculadorMasivo`; el formulario de matrícula está pendiente de
implementar). Ambos se ejecutan en segundo plano y bloquean los botones
mientras trabajan.

### Ejecución por consola

Si prefieres ejecutar el proceso sin interfaz:

```powershell
python reportar_reprobados.py
```

El navegador queda abierto hasta que presiones Enter en la consola.

Para probar la sesión compartida y la navegación de matrículas masivas:

```powershell
python matriculas_masivas.py
```

`login_simat.py` se conserva solo por compatibilidad y ejecuta el mismo
reporte de reprobados.

## Reiniciar la aplicación para probar

Con EduSync cerrado, este script la deja como si se abriera por primera vez:

```bash
python scripts/reiniciar_app.py
python scripts/reiniciar_app.py --restaurar
```

El primero guarda los datos actuales en `modelo/.respaldos/` y el segundo los
recupera. Con `--exe` se aplica a `dist/EduSync` en lugar del proyecto.

## Pruebas

```powershell
pytest
```
