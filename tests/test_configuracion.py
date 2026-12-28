import os

from simat import configuracion


def _usar_tmp(monkeypatch, tmp_path):
    monkeypatch.setenv("EDUSYNC_MODELO_DIR", str(tmp_path / "modelo"))
    monkeypatch.setattr(configuracion, "cargar_env", lambda: None)


def test_dpapi_roundtrip():
    protegido = configuracion._proteger_dpapi("secreto-123")
    assert protegido != "secreto-123"
    assert configuracion._desproteger_dpapi(protegido) == "secreto-123"
    assert configuracion._proteger_dpapi("") == ""
    assert configuracion._desproteger_dpapi("") == ""


def test_guardar_y_leer_configuracion_institucion(monkeypatch, tmp_path):
    _usar_tmp(monkeypatch, tmp_path)

    config = configuracion.obtener_configuracion()
    assert config.nombre == ""
    assert config.documento_identificacion == ""

    configuracion.guardar_configuracion(
        nombre_institucion="  IED Divino Niño  ",
        documento_identificacion=" 12345 ",
        nombre_rector=" Rector Prueba ",
        firma_digital=" firma.png ",
    )
    guardada = configuracion.obtener_configuracion()
    assert guardada.nombre == "IED Divino Niño"
    assert guardada.documento_identificacion == "12345"
    assert guardada.nombre_rector == "Rector Prueba"
    assert guardada.firma_digital == "firma.png"


def test_guardar_y_leer_credenciales_portal_con_dpapi(monkeypatch, tmp_path):
    _usar_tmp(monkeypatch, tmp_path)

    vacio = configuracion.obtener_credenciales_portal("SGES")
    assert vacio.usuario == ""
    assert vacio.contrasena == ""

    configuracion.guardar_credenciales_portal(
        "SGES", url="https://sges.test/", usuario="admin", contrasena="clave-sges"
    )
    configuracion.guardar_credenciales_portal(
        "SIMAT", usuario="simat-user", contrasena="clave-simat"
    )

    sges = configuracion.obtener_credenciales_portal("SGES")
    simat = configuracion.obtener_credenciales_portal("SIMAT")
    assert (sges.url, sges.usuario, sges.contrasena) == ("https://sges.test/", "admin", "clave-sges")
    assert (simat.usuario, simat.contrasena) == ("simat-user", "clave-simat")

    # La contraseña no se guarda en texto plano en la BD.
    import sqlite3

    con = sqlite3.connect(tmp_path / "modelo" / "edusync.db")
    filas = con.execute(
        "SELECT portal, contrasena_protegida FROM credenciales_portal"
    ).fetchall()
    con.close()
    valores = {portal: valor for portal, valor in filas}
    assert "clave-sges" not in (valores["SGES"] or "")
    assert "clave-simat" not in (valores["SIMAT"] or "")
    assert valores["SGES"]
    assert valores["SIMAT"]


def test_estado_procesos_en_bd(monkeypatch, tmp_path):
    _usar_tmp(monkeypatch, tmp_path)

    assert configuracion.obtener_estado_procesos("andrew") == {}
    reg = configuracion.marcar_proceso_completado("andrew", "reprobados")
    assert reg["completado"] is True
    assert configuracion.obtener_estado_procesos("andrew")["reprobados"]["completado"] is True
    assert configuracion.obtener_estado_procesos("otro") == {}


def test_primer_uso_crea_bd_y_tablas_y_recupera_tablas_faltantes(monkeypatch, tmp_path):
    _usar_tmp(monkeypatch, tmp_path)
    carpeta = tmp_path / "modelo"
    assert not carpeta.exists()

    # Primera vez: intenta conectar, crea carpeta/BD y todas las tablas.
    assert configuracion.obtener_configuracion().nombre == ""
    assert configuracion.obtener_credenciales_portal("SGES").url == ""
    assert configuracion.obtener_estado_procesos("admin") == {}

    ruta_db = carpeta / "edusync.db"
    assert ruta_db.exists()
    with configuracion.conectar() as conexion:
        tablas = {
            fila["name"]
            for fila in conexion.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"institucion", "credenciales_portal", "estado_procesos"} <= tablas
        # Simula una instalación dañada/incompleta: borra tablas.
        conexion.execute("DROP TABLE credenciales_portal")
        conexion.execute("DROP TABLE institucion")
        conexion.execute("DROP TABLE estado_procesos")
        conexion.commit()

    # Debe recrear las tablas automáticamente sin lanzar error.
    configuracion.guardar_configuracion(nombre_institucion="IE Prueba")
    configuracion.guardar_credenciales_portal(
        "SGES", url="https://sges.test/", usuario="admin", contrasena="secreta"
    )
    assert configuracion.obtener_configuracion().nombre == "IE Prueba"
    cred = configuracion.obtener_credenciales_portal("SGES")
    assert (cred.url, cred.usuario, cred.contrasena) == (
        "https://sges.test/",
        "admin",
        "secreta",
    )
