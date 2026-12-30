"""Carga docentes desde SGES a la base de datos local y a un CSV."""

from __future__ import annotations

import csv
from pathlib import Path

from bs4 import BeautifulSoup
from selenium.common.exceptions import InvalidSessionIdException, TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from simat.personas import guardar_docentes
from simat.sesion import aceptar_alerta_si_existe, abrir_navegador, hacer_clic
from simat.texto import normalizar

TIMEOUT = 30
XPATH_BOTON_USUARIOS = '//*[@id="pannelDash"]/div/ul/font/li[1]/a'
RUTA_CSV_DOCENTES = Path("modelo") / "docentes.csv"

# La tabla de SGES lista todos los usuarios; su tercera columna es "Tipo de usuario".
# Solo sirve para filtrar: no se guarda en el CSV.
INDICE_TIPO_USUARIO = 2
TIPO_DOCENTE = "docente"


def _normalizar_texto(valor: str) -> str:
    return " ".join((valor or "").replace("\xa0", " ").split()).strip()


def _indices_id_nombre(encabezados: list[str]) -> tuple[int, int]:
    """Detecta índices de Id y Nombre dentro de una fila de encabezados."""
    idx_id: int | None = None
    idx_nombre: int | None = None

    for i, valor in enumerate(encabezados):
        nombre = _normalizar_texto(valor).lower()
        if not nombre:
            continue
        if idx_id is None and (
            nombre == "id"
            or nombre.startswith("id ")
            or nombre.startswith("id_")
            or nombre in {"codigo", "código", "cod", "nro", "no.", "no", "#", "número", "numero"}
            or "ident" in nombre
            or "cédula" in nombre
            or "cedula" in nombre
        ):
            idx_id = i
        if idx_nombre is None and ("nombre" in nombre or "docente" in nombre):
            idx_nombre = i

    if idx_id is None:
        idx_id = 0
    if idx_nombre is None:
        idx_nombre = 1 if len(encabezados) > 1 else 0
    if idx_id == idx_nombre and len(encabezados) > 1:
        idx_nombre = 0 if idx_id != 0 else 1
    return idx_id, idx_nombre


def _es_docente(valores: list[str]) -> bool:
    """True si el tipo de usuario es exactamente "Docente" (sin importar mayúsculas)."""
    return (
        len(valores) > INDICE_TIPO_USUARIO
        and normalizar(valores[INDICE_TIPO_USUARIO]) == TIPO_DOCENTE
    )


def _parece_fila_encabezado(valores: list[str]) -> bool:
    texto = " ".join(_normalizar_texto(v).lower() for v in valores)
    pistas = ("nombre", "docente", "id", "ident", "cedula", "cédula", "usuario", "correo")
    return any(pista in texto for pista in pistas)


def extraer_tabla_docentes(html: str) -> list[dict[str, str]]:
    """Extrae docentes de la tabla HTML de SGES.

    Busca el contenedor `div.art-postcontent` y toma la primera tabla.
    Retorna filas normalizadas con las columnas Id y Nombre, únicamente de los
    usuarios cuyo tipo es "Docente".
    """
    soup = BeautifulSoup(html or "", "html.parser")
    contenedor = soup.find("div", class_="art-postcontent")
    if contenedor is None:
        raise ValueError("No se encontró el contenedor de docentes en la página de SGES.")

    tabla = contenedor.find("table")
    if tabla is None:
        raise ValueError("No se encontró la tabla de docentes en la página de SGES.")

    filas = tabla.find_all("tr")
    registros: list[dict[str, str]] = []
    idx_id = 0
    idx_nombre = 1
    encabezado_detectado = False

    for fila in filas:
        celdas_th = fila.find_all("th")
        celdas_td = fila.find_all("td")
        celdas = celdas_th if celdas_th else celdas_td
        valores = [_normalizar_texto(celda.get_text(" ", strip=True)) for celda in celdas]
        if not any(valores):
            continue

        # Detectar encabezado para ubicar columnas Id/Nombre.
        # Una fila de tipo "Docente" son datos, aunque contenga esa palabra.
        if celdas_th or (
            not encabezado_detectado
            and not _es_docente(valores)
            and _parece_fila_encabezado(valores)
        ):
            idx_id, idx_nombre = _indices_id_nombre(valores)
            encabezado_detectado = True
            continue

        # Solo procesar filas de datos (td).
        if not celdas_td:
            continue

        valores_td = [_normalizar_texto(celda.get_text(" ", strip=True)) for celda in celdas_td]
        if not _es_docente(valores_td):
            continue

        id_valor = valores_td[idx_id] if idx_id < len(valores_td) else ""
        nombre_valor = valores_td[idx_nombre] if idx_nombre < len(valores_td) else ""

        # Si no se detectó nombre en la columna esperada, usar la celda con texto más representativa.
        if not nombre_valor:
            candidatos = [v for i, v in enumerate(valores_td) if i != idx_id and v]
            if candidatos:
                nombre_valor = max(candidatos, key=len)

        # Evitar guardar filas que en realidad son encabezados/separadores.
        if not id_valor and not nombre_valor:
            continue

        registros.append({"Id": id_valor, "Nombre": nombre_valor})

    return registros


def guardar_docentes_csv(registros: list[dict[str, str]], ruta: Path = RUTA_CSV_DOCENTES) -> Path:
    """Guarda los docentes en CSV (separador coma) con columnas Id,Nombre."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    encabezados = ["Id", "Nombre"]

    with ruta.open("w", newline="", encoding="utf-8-sig") as archivo:
        writer = csv.DictWriter(
            archivo,
            fieldnames=encabezados,
            delimiter=",",
            quoting=csv.QUOTE_MINIMAL,
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for registro in registros:
            writer.writerow(
                {
                    "Id": _normalizar_texto(registro.get("Id", "")),
                    "Nombre": _normalizar_texto(registro.get("Nombre", "")),
                }
            )
    return ruta


def cargar_docentes_sges(driver: WebDriver | None = None) -> Path:
    """Inicia sesión en SGES, extrae los docentes y los guarda en la base local y el CSV."""
    from sincronizar_matriculas_sges import obtener_credenciales_sges

    credenciales = obtener_credenciales_sges()
    driver_propio = driver is None
    if driver is None:
        driver = abrir_navegador()
    assert driver is not None

    try:
        print("Abriendo SGES para cargar docentes...")
        from simat.sesion import iniciar_sesion

        # iniciar_sesion usa atributos url/usuario/contrasena (igual que sincronizar_matriculas_sges.py).
        if not iniciar_sesion(driver, credenciales):
            raise RuntimeError("No se pudo iniciar sesión en SGES.")
        aceptar_alerta_si_existe(driver)

        boton_usuarios = WebDriverWait(driver, TIMEOUT).until(
            EC.element_to_be_clickable((By.XPATH, XPATH_BOTON_USUARIOS))
        )
        hacer_clic(driver, boton_usuarios)
        print("Sección de usuarios abierta.")

        WebDriverWait(driver, TIMEOUT).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div.art-postcontent table"))
        )
        aceptar_alerta_si_existe(driver)

        registros = extraer_tabla_docentes(driver.page_source)
        if not registros:
            # Se conserva la nómina anterior en lugar de reemplazarla por una vacía.
            raise ValueError("SGES no mostró usuarios de tipo Docente.")
        nuevos = guardar_docentes(registros)
        print(f"Docentes en SGES: {len(registros)}. Nuevos en la base local: {nuevos}.")
        try:
            guardar_docentes_csv(registros)
        except PermissionError:
            # Abierto en Excel o LibreOffice: los datos ya están en la base local.
            print(f"No se actualizó {RUTA_CSV_DOCENTES}: está abierto en otro programa.")
        return RUTA_CSV_DOCENTES
    finally:
        if driver_propio:
            try:
                driver.quit()
            except Exception:
                pass


class CargadorDocentesSGES:
    """Proceso ejecutable desde la UI para obtener docentes de SGES."""

    def ejecutar(self, esperar_enter: bool = False) -> None:
        try:
            ruta = cargar_docentes_sges()
            print(f"Proceso de carga de docentes finalizado. Archivo: {ruta}")
        except TimeoutException:
            print("No se pudo completar la carga de docentes: la página tardó demasiado en responder.")
            raise  # La interfaz debe avisar del fallo y no marcar el proceso como realizado.
        except (InvalidSessionIdException, WebDriverException) as exc:
            print(f"No se pudo completar la carga de docentes por un error del navegador: {exc}")
            raise
        except Exception as exc:
            print(f"No se pudo completar la carga de docentes: {exc}")
            raise
        finally:
            if esperar_enter:
                try:
                    input("Presiona Enter para salir...")
                except EOFError:
                    pass


if __name__ == "__main__":
    CargadorDocentesSGES().ejecutar()
