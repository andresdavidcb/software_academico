from simat import estado


def test_marcar_y_obtener_estado(monkeypatch, tmp_path):
    # La fuente de verdad ahora es modelo/edusync.db (SQLite).
    monkeypatch.setenv("EDUSYNC_MODELO_DIR", str(tmp_path / "modelo"))
    monkeypatch.setenv("EDUSYNC_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(estado, "cargar_env", lambda: None)
    # Asegura que la configuración use el mismo directorio temporal.
    from simat import configuracion
    monkeypatch.setattr(configuracion, "cargar_env", lambda: None)

    assert estado.obtener_estado_procesos("andrew") == {}

    reg = estado.marcar_proceso_completado("andrew", "matriculas_masivas")
    assert reg["completado"] is True
    assert reg["usuario"] == "andrew"
    assert "ultima_ejecucion" in reg

    procesos = estado.obtener_estado_procesos("andrew")
    assert procesos["matriculas_masivas"]["completado"] is True

    # otro usuario aislado
    assert estado.obtener_estado_procesos("otro") == {}


def test_formatear_fecha_estado():
    assert estado.formatear_fecha_estado("2026-12-26T14:30:00") == "26/12/2026 14:30"
    assert estado.formatear_fecha_estado("") == ""
