"""Administración de los accesos de EduSync en Supabase (solo desarrollo).

Uso:
    python scripts/administrar_supabase.py aplicar
    python scripts/administrar_supabase.py perfil andrew
    python scripts/administrar_supabase.py perfil superadmin --rol superadmin
    python scripts/administrar_supabase.py perfil andrew --estado suspended
    python scripts/administrar_supabase.py listar
    python scripts/administrar_supabase.py verificar

``perfil`` da acceso a un usuario que ya existe en Supabase (Authentication > Users)
con el correo <usuario>@edusync.local, o con el que se indique en --correo.

Usa SUPABASE_DB_URL del .env de este equipo. Este script no viaja en el ejecutable.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from simat.auth import _http_json, correo_de_usuario  # noqa: E402
from simat.entorno import cargar_env  # noqa: E402

SQL = sorted((RAIZ / "supabase").glob("[0-9]*.sql"))
TABLAS_CERRADAS = ("perfiles", "instituciones", "users")
FUNCIONES = {
    "mi_contexto": {},
    "admin_listar_usuarios": {},
    "admin_cambiar_estado": {"p_username": "", "p_estado": ""},
}


def _conectar():
    import psycopg

    cargar_env()
    url = (os.getenv("SUPABASE_DB_URL") or "").strip()
    if not url:
        raise SystemExit("Falta SUPABASE_DB_URL en el .env de este equipo.")
    return psycopg.connect(url, connect_timeout=10)


def aplicar() -> int:
    """Crea tablas y funciones en una sola transacción: o todo, o nada."""
    with _conectar() as conexion:
        for archivo in SQL:
            conexion.execute(archivo.read_text(encoding="utf-8"))
        abiertas = [
            tabla
            for tabla in TABLAS_CERRADAS
            for rol in ("anon", "authenticated")
            if conexion.execute(
                "select to_regclass(%s) is not null and "
                "has_table_privilege(%s, to_regclass(%s), 'select,insert,update,delete')",
                (f"public.{tabla}", rol, f"public.{tabla}"),
            ).fetchone()[0]
        ]
        if abiertas:
            conexion.rollback()
            print("No se aplicó nada: quedarían tablas abiertas:", ", ".join(abiertas))
            return 1
    print("Listo: tablas y funciones creadas, sin acceso directo con la llave pública.")
    return 0


def perfil(opciones: argparse.Namespace) -> int:
    usuario = opciones.usuario.strip().lower()
    correo = (opciones.correo or correo_de_usuario(usuario)).strip().lower()
    with _conectar() as conexion:
        fila = conexion.execute(
            "select id from auth.users where lower(email) = %s", (correo,)
        ).fetchone()
        if fila is None:
            print(f"No existe {correo}. Créalo primero en Supabase: Authentication > Users.")
            return 1
        # Solo se cambian los datos indicados; los demás conservan su valor.
        conexion.execute(
            """
            insert into public.perfiles (id, username, rol, user_state)
            values (%(id)s, %(usuario)s, coalesce(%(rol)s, 'usuario'), coalesce(%(estado)s, 'active'))
            on conflict (id) do update set
              username = excluded.username,
              rol = coalesce(%(rol)s, public.perfiles.rol),
              user_state = coalesce(%(estado)s, public.perfiles.user_state),
              updated_at = now()
            """,
            {"id": fila[0], "usuario": usuario, "rol": opciones.rol, "estado": opciones.estado},
        )
    print(f"Perfil de {usuario} guardado.")
    return 0


def listar() -> int:
    with _conectar() as conexion:
        for fila in conexion.execute(
            "select p.username, p.rol, p.user_state, coalesce(i.nombre, '-'), p.due_date "
            "from public.perfiles p left join public.instituciones i on i.id = p.institucion_id "
            "order by p.username"
        ):
            print("  ".join(str(valor if valor is not None else "-") for valor in fila))
    return 0


def verificar() -> int:
    """Comprueba desde fuera lo que podría hacer alguien con la llave pública."""
    problemas = []
    for tabla in TABLAS_CERRADAS:
        estado, datos = _http_json("GET", f"/rest/v1/{tabla}?select=*&limit=1")
        if estado == 200 and datos:
            problemas.append(f"la tabla {tabla} se puede leer sin iniciar sesión")
    for funcion, cuerpo in FUNCIONES.items():
        estado, _ = _http_json("POST", f"/rest/v1/rpc/{funcion}", cuerpo)
        if estado == 404:
            problemas.append(f"{funcion}() no existe: falta ejecutar 'aplicar'")
        elif estado not in (401, 403):
            problemas.append(f"{funcion}() responde sin iniciar sesión (código {estado})")
    estado, ajustes = _http_json("GET", "/auth/v1/settings")
    if estado != 200 or not ajustes.get("disable_signup"):
        problemas.append("el registro público está abierto (Authentication > Sign In / Providers)")
    print("\n".join(f"PENDIENTE: {p}" for p in problemas) or "Todo correcto.")
    return 1 if problemas else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Administra los accesos de EduSync en Supabase.")
    acciones = parser.add_subparsers(dest="accion", required=True)
    for nombre in ("aplicar", "listar", "verificar"):
        acciones.add_parser(nombre)
    p = acciones.add_parser("perfil")
    p.add_argument("usuario")
    p.add_argument("--correo")
    p.add_argument("--rol", choices=("superadmin", "admin_institucion", "usuario"))
    p.add_argument("--estado", choices=("active", "inactive", "suspended"))
    opciones = parser.parse_args()
    if opciones.accion == "perfil":
        return perfil(opciones)
    return {"aplicar": aplicar, "listar": listar, "verificar": verificar}[opciones.accion]()


if __name__ == "__main__":
    raise SystemExit(main())
