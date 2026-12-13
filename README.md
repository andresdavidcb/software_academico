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

Crea un archivo `.env` en la raíz del proyecto (no se versiona):

```dotenv
SIMAT_URL=https://...
SIMAT_USUARIO=...
SIMAT_CONTRASENA=...
```

## Datos de entrada

El script lee `consolidados/Estudiantes_Consolidado_Final.xlsx`, toma las
filas cuya columna **Situación Académica** sea `Reprobado` y usa el valor
de la columna **Identificación** para buscarlas en el portal.

## Uso

Desde la raíz del proyecto:

```powershell
python main.py
```

`main.py` abre la interfaz gráfica. También se puede abrir directamente
con `python interfaz.py`.

### Interfaz gráfica

Ventana de 640x480 con los botones **Reportar reprobados** (pide
confirmación antes de ejecutar el proceso) y **Matrículas masivas**
(pendiente de implementar).

### Ejecución por consola

Si prefieres ejecutar el proceso sin interfaz:

```powershell
python reportar_reprobados.py
```

El navegador queda abierto hasta que presiones Enter en la consola.

## Pruebas

```powershell
pytest
```
