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


# ------------------- Completitud de configuración obligatoria ------------------- #


def _guardar_todo_completo(firma_ruta: str):
    configuracion.guardar_configuracion(
        nombre_institucion="IED Prueba",
        documento_identificacion="123456",
        nombre_rector="Rector Uno",
        firma_digital=firma_ruta,
    )
    configuracion.guardar_credenciales_portal(
        "SIMAT", usuario="u_simat", contrasena="c_simat"
    )
    configuracion.guardar_credenciales_portal(
        "SGES", url="https://sges.test/", usuario="u_sges", contrasena="c_sges"
    )
    configuracion.guardar_credenciales_portal(
        "HUMANO", usuario="111", contrasena="c_humano"
    )


def test_evaluar_pendientes_lista_exactamente_campos_vacios():
    inst_vacia = configuracion.ConfiguracionInstitucion()
    pendientes = configuracion.evaluar_pendientes_configuracion(
        inst_vacia, {}, firma_existe=False
    )
    assert len(pendientes) == 11
    assert ("Datos institucionales", "Nombre de la institución") in pendientes
    assert ("Datos institucionales", "Firma digital") in pendientes
    assert ("SIMAT", "Usuario") in pendientes
    assert ("SGES", "Página web") in pendientes
    assert ("Humano en línea", "Documento de identidad") in pendientes

    inst = configuracion.ConfiguracionInstitucion("IE", "1", "Rector", "ruta.png")
    creds = {
        "SIMAT": configuracion.CredencialesPortal("SIMAT", "", "u", "c"),
        "SGES": configuracion.CredencialesPortal("SGES", "   ", "u", "c"),
        "HUMANO": configuracion.CredencialesPortal("HUMANO", "", "u", "c"),
    }
    # Solo falta la URL de SGES y la firma en disco.
    pendientes = configuracion.evaluar_pendientes_configuracion(
        inst, creds, firma_existe=False
    )
    assert pendientes == [
        ("Datos institucionales", "Firma digital"),
        ("SGES", "Página web"),
    ]


def test_configuracion_completa_requiere_firma_existente_en_disco(monkeypatch, tmp_path):
    _usar_tmp(monkeypatch, tmp_path)

    assert configuracion.configuracion_esta_completa() is False
    assert len(configuracion.obtener_pendientes_configuracion()) == 11

    # Aunque la ruta esté guardada, si el archivo no existe cuenta como pendiente.
    _guardar_todo_completo("modelo/firma_digital.png")
    assert configuracion.configuracion_esta_completa() is False
    assert configuracion.obtener_pendientes_configuracion() == [
        ("Datos institucionales", "Firma digital")
    ]

    carpeta_modelo = configuracion.ruta_carpeta_modelo()
    carpeta_modelo.mkdir(parents=True, exist_ok=True)
    firma = carpeta_modelo / "firma_digital.png"
    firma.write_bytes(b"png-de-prueba")

    assert configuracion.configuracion_esta_completa() is True
    assert configuracion.obtener_pendientes_configuracion() == []

    # Borrar la firma vuelve a bloquear los menús.
    firma.unlink()
    assert configuracion.configuracion_esta_completa() is False


def test_contrasena_no_descifrable_se_considera_pendiente(monkeypatch, tmp_path):
    _usar_tmp(monkeypatch, tmp_path)
    carpeta_modelo = configuracion.ruta_carpeta_modelo()
    carpeta_modelo.mkdir(parents=True, exist_ok=True)
    (carpeta_modelo / "firma_digital.png").write_bytes(b"png")
    _guardar_todo_completo(str(carpeta_modelo / "firma_digital.png"))
    assert configuracion.configuracion_esta_completa() is True

    # Corromper el valor DPAPI guardado (por ejemplo, BD movida a otro PC).
    with configuracion.conectar() as conexion:
        conexion.execute(
            "UPDATE credenciales_portal SET contrasena_protegida = ? WHERE portal = 'SIMAT'",
            ("dato-invalido-no-dpapi",),
        )
        conexion.commit()

    assert configuracion.configuracion_esta_completa() is False
    assert ("SIMAT", "Contraseña") in configuracion.obtener_pendientes_configuracion()
