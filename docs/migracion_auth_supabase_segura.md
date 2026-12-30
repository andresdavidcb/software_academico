# Guía de migración a autenticación segura en Supabase (sin secretos en el cliente)

Esta guía documenta el proceso completo para eliminar `SUPABASE_DB_URL` (contraseña del usuario `postgres` de la base de datos) y el archivo `.env` de la aplicación distribuida de **EduSync**.

Quedan documentadas las dos opciones analizadas:

- **Opción B — Supabase Auth nativo (recomendada a mediano plazo, la elegida como dirección deseada, pendiente de implementar).**
  Usa el servicio de autenticación de Supabase (`auth.users`) más tablas de control (`public.perfiles`, `public.instituciones`, `public.app_releases`) protegidas con RLS. Es la base de la arquitectura multi-institución (control plane central + datos aislados por institución + auto-actualización).
- **Opción A — RPC + RLS conservando `public.users` (alternativa rápida si algún día se quiere una solución más corta).**
  Mantiene la tabla actual `public.users`, bloquea su lectura directa y expone únicamente una función `login_app(...)` en el servidor.

> **Estado actual:** la Opción B está implementada en el código (sin `app_releases` ni pantalla de administración, que quedan para más adelante). La puesta en marcha y la gestión de usuarios están en [`supabase_login_setup.md`](./supabase_login_setup.md); el SQL vigente es `supabase/01_login_seguro.sql`, más restrictivo que el ejemplo de B.3. Este documento se conserva como referencia del diseño.

---

## 1. Por qué hay que hacer esto (riesgo real)

1. **`SUPABASE_DB_URL` contiene la contraseña de `postgres` (superusuario).**
   Quien obtenga esa cadena puede conectarse con cualquier cliente PostgreSQL desde fuera de la aplicación, saltarse toda la interfaz, leer contraseñas de usuarios, modificar `user_state` o borrar tablas. **Row Level Security (RLS) no protege contra el rol `postgres`**, porque es superusuario y omite RLS.
2. **Ocultar el secreto en el cliente no funciona:**
   - **`.env` junto al `.exe`:** cualquiera abre el archivo con el Bloc de notas.
   - **Meter `.env` dentro del `.exe` con PyInstaller:** se extrae fácilmente de la carpeta `_internal` o del archivo empaquetado.
   - **Descompilar el `.exe`:** los `.pyc` de PyInstaller se extraen y descompilan (`pyinstxtractor` + `pycdc`/`decompyle3`), exponiendo cualquier contraseña escrita en el código fuente.
   - **Cifrar `.env`, ofuscar o pasar a Base64:** la clave para descifrar tendría que estar en el propio `.exe` para que el programa funcione, así que también se extrae. Lo mismo aplica para cifrar `SUPABASE_DB_URL` con DPAPI: si la app corre en la sesión del usuario, ese mismo usuario puede llamar a `CryptUnprotectData`.
3. **Qué credenciales SÍ pueden ir en el cliente (compiladas en el `.exe` o en un archivo público de configuración):**
   - `SUPABASE_URL` (ejemplo de formato: `https://<PROJECT_REF>.supabase.co`).
   - `SUPABASE_ANON_KEY` (llave pública legada `eyJ...`) o la nueva **Publishable key** (`sb_publishable_...`).
   - Estas llaves son **públicas por diseño** y su seguridad depende de que **RLS** esté bien configurado en todas las tablas y de qué funciones RPC se expongan.
4. **Qué credenciales NUNCA van en el cliente (ni `.env`, ni código, ni `.exe`):**
   - `SUPABASE_DB_URL` o cualquier `postgres://` / `postgresql://` con contraseña.
   - `SUPABASE_SERVICE_ROLE_KEY` o nueva **Secret key** (`sb_secret_...`). Estas llaves **omiten RLS por completo**.
   - `app_password` de producción o contraseñas maestras.

> **Acción inmediata pendiente de higiene de seguridad:** la contraseña real de la base de datos (`postgres`) y el host del proyecto fueron pegados en una conversación de chat. Antes de pasar a producción, restáurala en Supabase (**Project Settings → Database → Reset database password**) y actualiza tu `.env` **solo de desarrollo**. Además, la contraseña de acceso de un usuario de la app nunca debe ser igual a la contraseña de la base de datos.

---

## 2. Diferencias entre las llaves de Supabase (importante para no tener errores raros)

En **Project Settings → API Keys** Supabase puede mostrar dos generaciones de llaves:

| Tipo | Formato típico | ¿Puede ir en EduSync? | Cabeceras HTTP |
|---|---|---|---|
| **Publishable key** (nueva, pública) | `sb_publishable_...` | Sí | En llamadas sin sesión envía `apikey: sb_publishable_...` (**no** la pongas como `Bearer` si te da error de JWT). En llamadas con sesión envía `apikey: sb_publishable_...` y `Authorization: Bearer <access_token>`. |
| **Legacy `anon` public** | `eyJhbGciOi...` (JWT) | Sí | Puedes enviar `apikey: <anon>` y `Authorization: Bearer <anon>` cuando no hay sesión, y `Authorization: Bearer <access_token>` cuando el usuario ya inició sesión. |
| **Secret key / `service_role`** | `sb_secret_...` o JWT con `"role":"service_role"` | **NUNCA** | Solo servidores tuyos o scripts locales de administración ejecutados por ti, jamás distribuidos. |

---

# PARTE A — Opción B: Supabase Auth nativo (arquitectura objetivo)

## B.1. Arquitectura resultante

1. **Control plane central (Supabase):**
   - `auth.users`: gestionado por Supabase Auth (contraseñas con bcrypt, recuperación de clave, rate-limit, tokens JWT y refresh tokens).
   - `public.perfiles`: vincula cada `auth.users.id` con `username`, `rol` (`superadmin`, `admin_institucion`, `usuario`), `user_state` (`active`, `inactive`, `suspended`), `institucion_id` y `due_date`.
   - `public.instituciones`: catálogo de instituciones (`codigo`, `nombre`, `estado`).
   - `public.app_releases`: versiones publicadas de EduSync para auto-actualización (`version`, `url_descarga`, `sha256`, `obligatoria`).
   - Todo protegido con **RLS**: un usuario solo puede leer su propio perfil y los datos públicos/necesarios de su institución; solo `superadmin` crea/modifica instituciones, suspende cuentas y publica versiones.
2. **Datos de cada institución (aislados):**
   - La configuración y estado local por institución pasan de `modelo/edusync.db` (relativo a la carpeta) a una BD por institución en el perfil de Windows del usuario, por ejemplo:
     `%APPDATA%\EduSync\data\<codigo_institucion>\edusync.db`.
   - Así, aunque en el mismo equipo trabajen dos instituciones, no se mezclan sus credenciales SGES/SIMAT ni su estado de procesos. Las contraseñas locales se siguen guardando cifradas con **DPAPI** (`src/simat/configuracion.py`).
3. **Cliente EduSync:**
   - Solo conoce `SUPABASE_URL` y `SUPABASE_ANON_KEY` (constantes compiladas).
   - Inicia sesión por HTTPS contra `/auth/v1/token?grant_type=password`.
   - Llama a la RPC `mi_contexto()` con el token del usuario para obtener perfil, estado e institución en una sola consulta.
   - Si `user_state != 'active'` o la institución está suspendida, cierra sesión y bloquea el ingreso.

## B.2. Paso 1 — Configurar Supabase Auth en el Dashboard

1. Entra a Supabase → tu proyecto → **Authentication → Sign In / Providers** (en algunas versiones: **Authentication → Providers → Email**).
2. Activa **Email**.
3. **Login por nombre de usuario (sin email real de las personas):**
   - Para conservar la experiencia actual (el usuario escribe `andrew` en vez de un correo), usaremos correos internos sintéticos de la forma `<username>@edusync.local`.
   - En **Authentication → Sign In / Providers → Email** (o **Authentication → Providers → Email**), **desactiva "Confirm email"** mientras uses correos sintéticos, porque `@edusync.local` no recibe correos reales. (Si más adelante usas correos reales, puedes activar confirmación de email y recuperación de contraseña).
4. En **Authentication → Rate Limits** verifica los límites por defecto de intentos de login; Supabase ya limita fuerza bruta por IP en su endpoint de autenticación.
5. En **Project Settings → API Keys** copia:
   - `Project URL` → será `SUPABASE_URL`.
   - `Publishable key` (`sb_publishable_...`) o `anon public` (`eyJ...`) → será `SUPABASE_ANON_KEY`.

## B.3. Paso 2 — Script SQL completo (ejecutar en SQL Editor de Supabase)

Ve a **SQL Editor → New query**, pega todo este bloque y haz clic en **Run**. Es idempotente en su mayor parte (puedes volver a correrlo si ajustas políticas).

```sql
-- =====================================================================
-- EduSync - Control plane seguro con Supabase Auth + RLS
-- Ejecutar en: Supabase Dashboard -> SQL Editor
-- =====================================================================

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------
-- 1. Tablas de control
-- ---------------------------------------------------------------------
create table if not exists public.instituciones (
  id uuid primary key default gen_random_uuid(),
  codigo text not null unique,                 -- ej. 'COL001' (carpeta local y subdominio lógico)
  nombre text not null,
  estado text not null default 'activa'
    check (estado in ('activa', 'suspendida', 'inactiva')),
  created_at timestamptz not null default now()
);

create table if not exists public.perfiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text not null unique,
  nombre text,
  rol text not null default 'usuario'
    check (rol in ('superadmin', 'admin_institucion', 'usuario')),
  user_state text not null default 'active'
    check (user_state in ('active', 'inactive', 'suspended')),
  institucion_id uuid references public.instituciones(id) on delete set null,
  due_date date,                               -- opcional: vencimiento de pago/licencia
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.app_releases (
  id bigint generated always as identity primary key,
  version text not null unique,                -- ej. '1.0.1' (comparar con simat.__version__)
  url_descarga text not null,                  -- URL HTTPS del instalador/zip nuevo
  sha256 text not null,                        -- hash SHA256 del archivo publicado
  obligatoria boolean not null default false,
  activa boolean not null default true,
  notas text,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------------
-- 2. Funciones auxiliares SECURITY DEFINER
--    (evitan recursión infinita de políticas RLS sobre perfiles)
-- ---------------------------------------------------------------------
create or replace function public.mi_rol()
returns text
language sql
stable
security definer
set search_path = public
as $$
  select rol from public.perfiles where id = auth.uid();
$$;

create or replace function public.mi_institucion_id()
returns uuid
language sql
stable
security definer
set search_path = public
as $$
  select institucion_id from public.perfiles where id = auth.uid();
$$;

revoke all on function public.mi_rol() from public, anon;
revoke all on function public.mi_institucion_id() from public, anon;
grant execute on function public.mi_rol() to authenticated;
grant execute on function public.mi_institucion_id() to authenticated;

-- RPC de contexto: el cliente la llama justo después del login para saber
-- quién es, su rol, su institución y si tiene acceso vigente.
create or replace function public.mi_contexto()
returns jsonb
language plpgsql
stable
security definer
set search_path = public
as $$
declare
  v_perfil public.perfiles%rowtype;
  v_inst   public.instituciones%rowtype;
begin
  if auth.uid() is null then
    return jsonb_build_object('ok', false, 'motivo', 'sin_sesion');
  end if;

  select * into v_perfil from public.perfiles where id = auth.uid();
  if not found then
    return jsonb_build_object('ok', false, 'motivo', 'sin_perfil');
  end if;

  if v_perfil.institucion_id is not null then
    select * into v_inst from public.instituciones where id = v_perfil.institucion_id;
  end if;

  return jsonb_build_object(
    'ok', true,
    'username', v_perfil.username,
    'nombre', v_perfil.nombre,
    'rol', v_perfil.rol,
    'user_state', v_perfil.user_state,
    'due_date', v_perfil.due_date,
    'institucion_id', v_perfil.institucion_id,
    'institucion_codigo', v_inst.codigo,
    'institucion_nombre', v_inst.nombre,
    'institucion_estado', v_inst.estado
  );
end;
$$;

revoke all on function public.mi_contexto() from public, anon;
grant execute on function public.mi_contexto() to authenticated;

-- ---------------------------------------------------------------------
-- 3. Habilitar RLS y quitar permisos a anon en tablas internas
-- ---------------------------------------------------------------------
alter table public.instituciones enable row level security;
alter table public.perfiles enable row level security;
alter table public.app_releases enable row level security;

revoke all on public.instituciones from anon;
revoke all on public.perfiles from anon;
revoke all on public.app_releases from anon;

grant select on public.instituciones to authenticated;
grant select on public.perfiles to authenticated;
grant select on public.app_releases to authenticated;
-- Las escrituras se hacen vía policies de superadmin (abajo).

-- ---------------------------------------------------------------------
-- 4. Políticas RLS
--    Nota: se borran antes por si re-ejecutas el script.
-- ---------------------------------------------------------------------
drop policy if exists "perfiles_select" on public.perfiles;
create policy "perfiles_select"
on public.perfiles for select to authenticated
using (
  id = auth.uid()
  or public.mi_rol() = 'superadmin'
  or (
    public.mi_rol() = 'admin_institucion'
    and institucion_id is not distinct from public.mi_institucion_id()
  )
);

-- Solo superadmin puede cambiar roles, estados, vencimientos o institución.
drop policy if exists "perfiles_insert_superadmin" on public.perfiles;
create policy "perfiles_insert_superadmin"
on public.perfiles for insert to authenticated
with check (public.mi_rol() = 'superadmin');

drop policy if exists "perfiles_update_superadmin" on public.perfiles;
create policy "perfiles_update_superadmin"
on public.perfiles for update to authenticated
using (public.mi_rol() = 'superadmin')
with check (public.mi_rol() = 'superadmin');

drop policy if exists "perfiles_delete_superadmin" on public.perfiles;
create policy "perfiles_delete_superadmin"
on public.perfiles for delete to authenticated
using (public.mi_rol() = 'superadmin');

-- instituciones: un usuario ve su institución; superadmin las ve todas y las gestiona.
drop policy if exists "instituciones_select" on public.instituciones;
create policy "instituciones_select"
on public.instituciones for select to authenticated
using (
  id = public.mi_institucion_id()
  or public.mi_rol() = 'superadmin'
);

drop policy if exists "instituciones_all_superadmin" on public.instituciones;
create policy "instituciones_all_superadmin"
on public.instituciones for all to authenticated
using (public.mi_rol() = 'superadmin')
with check (public.mi_rol() = 'superadmin');

-- app_releases: cualquier usuario con sesión ve versiones activas; superadmin gestiona.
drop policy if exists "releases_select" on public.app_releases;
create policy "releases_select"
on public.app_releases for select to authenticated
using (activa = true or public.mi_rol() = 'superadmin');

drop policy if exists "releases_all_superadmin" on public.app_releases;
create policy "releases_all_superadmin"
on public.app_releases for all to authenticated
using (public.mi_rol() = 'superadmin')
with check (public.mi_rol() = 'superadmin');

-- (Opcional) Si quieres chequear versión ANTES del login con la llave pública:
-- grant select on public.app_releases to anon;
-- y cambia la policy releases_select a:
-- using (activa = true) para rol anon (o mantén la policy actual para authenticated).
```

> **Por qué `SECURITY DEFINER` en `mi_rol()` y `mi_institucion_id()`:** si una política sobre `perfiles` consulta directamente `public.perfiles`, PostgreSQL vuelve a aplicar las políticas de `perfiles` y lanza el error `infinite recursion detected in policy for relation "perfiles"`. Estas funciones se ejecutan con permisos de su dueño (`postgres`), saltan esa recursión y solo devuelven un dato del usuario autenticado (`auth.uid()`). Llevan `set search_path = public` para evitar ataques de suplantación de esquema.

## B.4. Paso 3 — Crear institución, superadmin y usuarios

### 3.1 Crear una institución (como superadmin por SQL o desde la app admin)

```sql
insert into public.instituciones (codigo, nombre, estado)
values ('COL001', 'Nombre de la Institución Educativa', 'activa')
on conflict (codigo) do nothing;
```

### 3.2 Crear el primer usuario `superadmin`

1. En Supabase ve a **Authentication → Users → Add user → Create new user**.
2. Crea un usuario con:
   - **Email:** `admin@edusync.local` (o el correo real que quieras usar como superadmin).
   - **Password:** una contraseña fuerte y exclusiva (guárdala en tu gestor de contraseñas).
   - Marca **Auto Confirm User** si aparece la opción.
3. Asígnale el perfil de `superadmin` en **SQL Editor**:

```sql
insert into public.perfiles (id, username, nombre, rol, user_state, institucion_id)
select u.id, 'superadmin', 'Superadministrador', 'superadmin', 'active', null
from auth.users u
where u.email = 'admin@edusync.local'
on conflict (id) do update
  set rol = 'superadmin', user_state = 'active';
```

### 3.3 Crear un usuario normal de institución (ejemplo `andrew`)

1. En **Authentication → Users → Add user → Create new user**:
   - **Email:** `andrew@edusync.local` (convención: `<username_en_minusculas>@edusync.local`).
   - **Password:** la contraseña que usará la persona en EduSync.
   - **Auto Confirm User:** activado.
2. En **SQL Editor** crea su perfil asociado a la institución:

```sql
insert into public.perfiles (id, username, nombre, rol, user_state, institucion_id)
select u.id, 'andrew', 'Andrew', 'usuario', 'active', i.id
from auth.users u
join public.instituciones i on i.codigo = 'COL001'
where u.email = 'andrew@edusync.local'
on conflict (id) do update
  set username = excluded.username,
      institucion_id = excluded.institucion_id,
      user_state = 'active';
```

> **Regla para `username`:** guarda en `perfiles.username` y en la parte local del email la misma cadena normalizada (`strip().lower()`, sin espacios ni `@`). En el login, EduSync convertirá lo que escriba la persona en `f"{usuario.strip().lower()}@edusync.local"` antes de llamar a Supabase Auth. (Si el superadmin quiere entrar con otro correo real, puedes guardar la columna `email_login` en `perfiles` o simplemente entrar con la parte local si usas también `@edusync.local` para él).

### 3.4 Suspender / reactivar acceso (lo que hará el superadministrador)

```sql
-- Suspender a una persona:
update public.perfiles
set user_state = 'suspended', updated_at = now()
where username = 'andrew';

-- Reactivar:
update public.perfiles
set user_state = 'active', updated_at = now()
where username = 'andrew';

-- Suspender TODA una institución (todos sus usuarios quedan bloqueados al entrar):
update public.instituciones
set estado = 'suspendida'
where codigo = 'COL001';

-- Reactivar institución:
update public.instituciones
set estado = 'activa'
where codigo = 'COL001';
```

Para que el superadministrador haga esto **desde la interfaz de EduSync** sin abrir Supabase, se agregará más adelante una pestaña/pantalla "Administración" visible solo si `mi_contexto().rol == 'superadmin'`, que hará `PATCH /rest/v1/perfiles?username=eq.<usuario>` con el `access_token` del superadmin (las políticas RLS `perfiles_update_superadmin` ya lo permiten de forma segura).

## B.5. Paso 4 — Qué pasa con los usuarios actuales de `public.users` (migración)

Hay un detalle técnico importante:

- Hoy `public.users.password` guarda hashes **PBKDF2-SHA256** con formato propio (`pbkdf2_sha256$200000$...`), generados por `simat.auth.hash_password`.
- **Supabase Auth usa bcrypt** internamente y no acepta importar hashes PBKDF2 personalizados (su importador de `password_hash` espera bcrypt/otros formatos específicos).
- Por tanto, al pasar a Supabase Auth **no se pueden copiar los hashes PBKDF2 tal cual**. Tienes tres caminos válidos:

1. **Asignar contraseña inicial nueva (más simple y seguro, recomendado):**
   - Creas cada usuario en Supabase Auth con una contraseña temporal fuerte (paso B.4) y se la entregas por canal privado.
   - Opcional: en el primer ingreso EduSync puede ofrecer cambio de contraseña usando `PUT /auth/v1/user` con `{"password": "nueva_clave"}` y el `access_token` del usuario.
2. **Migración perezosa (lazy) en el primer inicio de sesión (sin cambiar la clave al usuario):**
   - Mientras dure la transición, creas un pequeño servicio/Edge Function en Supabase (`migrate-login`) que recibe `(username, password)`.
   - La Edge Function (corriendo en servidor, con `SUPABASE_SERVICE_ROLE_KEY` solo en el entorno de la función) verifica primero si el usuario ya existe en Auth; si no existe, lee `public.users` en el servidor, verifica el hash PBKDF2 en Python/TS (WebCrypto `PBKDF2` SHA-256, 200.000 iteraciones, salt en base64), y **solo si coincide** llama a `supabase.auth.admin.createUser({ email, password, email_confirm: true })` con la clave recién escrita (Supabase la guarda ya en bcrypt) y crea su fila en `perfiles`.
   - Nunca expone la `service_role` key al cliente. Una vez migrados todos los usuarios, se desactiva la Edge Function y se borra `public.users`.
3. **Script local de administración ejecutado solo por ti:**
   - Script Python corrido en tu PC (no incluido en el `.exe`) que usa la **Secret key / `service_role`** leída de una variable de entorno temporal para crear usuarios en `/auth/v1/admin/users`. Como no sabes las contraseñas (solo tienes el hash PBKDF2), tendrás que pasar contraseñas temporales; equivale al camino 1.

## B.6. Paso 5 — Cambios en el código de EduSync

### 5.1 Constantes públicas en el código (sin `.env` para auth)

Crear un módulo pequeño, por ejemplo `src/simat/supabase_publico.py`:

```python
"""Configuración pública de Supabase embebida en EduSync.

Estos valores NO son secretos: la seguridad depende de RLS y Supabase Auth.
NUNCA colocar aquí SUPABASE_DB_URL, contraseñas de Postgres ni service_role.
"""

SUPABASE_URL = "https://<PROJECT_REF>.supabase.co"
SUPABASE_ANON_KEY = "<ANON_JWT_O_SB_PUBLISHABLE_KEY>"
DOMINIO_EMAIL_INTERNO = "edusync.local"
```

(Estos valores también pueden sobreescribirse por `.env` **solo en desarrollo** si `SUPABASE_URL` / `SUPABASE_ANON_KEY` existen en el entorno, pero para producción se usan las constantes y no hace falta `.env`.)

### 5.2 Reemplazar `autenticar_usuario` en `src/simat/auth.py`

Se elimina `psycopg` del flujo del cliente. No hace falta instalar `requests`: se puede usar `urllib.request` de la librería estándar.

Ejemplo de referencia listo para adaptar (mantiene `AuthError` y `UsuarioApp` para no romper `interfaz.py` y los tests):

```python
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

from simat.supabase_publico import SUPABASE_URL, SUPABASE_ANON_KEY, DOMINIO_EMAIL_INTERNO


def _http_json(metodo: str, url: str, cuerpo: dict | None, headers: dict, timeout: int = 15):
    datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
    req = urllib.request.Request(url, data=datos, method=metodo)
    req.add_header("apikey", SUPABASE_ANON_KEY)
    req.add_header("Content-Type", "application/json")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            crudo = resp.read().decode("utf-8")
            return resp.status, (json.loads(crudo) if crudo else {})
    except urllib.error.HTTPError as e:
        crudo = e.read().decode("utf-8", errors="replace")
        try:
            detalle = json.loads(crudo)
        except Exception:
            detalle = {"mensaje": crudo}
        return e.code, detalle
    except Exception as e:
        raise AuthError(
            "No se pudo conectar con el servidor de autenticación. Revisa tu conexión a internet."
        ) from e


def autenticar_usuario_supabase_auth(username: str, password: str) -> UsuarioApp:
    usuario = (username or "").strip().lower()
    clave = password or ""
    if not usuario or not clave:
        raise AuthError("Ingresa usuario y contraseña.")

    email = f"{usuario}@{DOMINIO_EMAIL_INTERNO}"
    base = SUPABASE_URL.rstrip("/")

    # 1) Login contra Supabase Auth
    status, data = _http_json(
        "POST",
        f"{base}/auth/v1/token?grant_type=password",
        {"email": email, "password": clave},
        headers={},
    )
    if status != 200 or "access_token" not in data:
        raise AuthError("Usuario o contraseña incorrectos.")

    access_token = data["access_token"]

    # 2) Consultar perfil, rol, estado e institución vía RPC protegida
    status_ctx, ctx = _http_json(
        "POST",
        f"{base}/rest/v1/rpc/mi_contexto",
        {},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if status_ctx != 200 or not isinstance(ctx, dict) or not ctx.get("ok"):
        raise AuthError("Tu usuario no tiene un perfil válido en EduSync. Contacta al administrador.")

    estado = str(ctx.get("user_state") or "").strip().lower()
    if estado != "active":
        raise AuthError("Tu cuenta está inhabilitada. Contacta al administrador.")

    inst_estado = ctx.get("institucion_estado")
    if inst_estado is not None and str(inst_estado).strip().lower() != "activa":
        raise AuthError("El acceso de tu institución está suspendido. Contacta al administrador.")

    due = ctx.get("due_date")
    if due:
        try:
            if date.fromisoformat(str(due)[:10]) < date.today():
                raise AuthError("La licencia de tu cuenta está vencida. Contacta al administrador.")
        except ValueError:
            pass

    # Opcional: guardar access_token/refresh_token SOLO en memoria (sesión actual)
    # o cifrados con DPAPI si se implementa "recordar sesión".
    return UsuarioApp(
        username=str(ctx.get("username") or usuario),
        estado=estado,
        rol=str(ctx.get("rol") or "usuario"),
    )
```

Puntos adicionales a tener en cuenta al implementarlo:
- **Bloqueo continuo (no solo al entrar):** si el superadmin suspende a un usuario mientras trabaja, la app lo sabrá cuando vuelva a consultar `mi_contexto()` (por ejemplo, al iniciar cada proceso o cada cierto tiempo) o si intenta refrescar el token. Además, como RLS protege las tablas, aunque manipule la app local no podrá leer/escribir tablas centrales.
- **Cerrar sesión:** llamar `POST /auth/v1/logout` con `Authorization: Bearer <access_token>` al salir de la aplicación o cerrar sesión en la UI, y borrar los tokens de memoria.
- **Manejo de errores en UI:** conservar en `interfaz.py` el mensaje amigable para fallos inesperados (`Ops, algo salió mal, intento de nuevo más tarde!`) y mostrar los `AuthError` de credenciales/cuenta inhabilitada tal cual.
- **Eliminar en producción los accesos de respaldo inseguros:**
  - Quitar o desactivar `AUTH_SOURCE=env` y el fallback `app_user`/`app_password` (si quedan activos, alguien que edite `.env` junto al `.exe` podría saltarse Supabase poniendo `AUTH_SOURCE=env` y su propio usuario/clave local). **Este punto es crítico:** mientras exista `AUTH_SOURCE=env` o `auto` con fallback local, un ingeniero puede crear un `.env` con `app_user=x` y `app_password=y` y entrar sin pasar por Supabase.
  - Quitar `SUPABASE_DB_URL`, `SUPABASE_USERS_TABLE`, `_obtener_db_url()` y `_autenticar_usuario_db()` del cliente. Si los necesitas para un script interno de migración, muévelos a una carpeta `scripts_admin/` que no se empaquete.
  - En `EduSync.spec` quitar `'psycopg'` y `'psycopg.pq'` de `hiddenimports` si ya ningún módulo empaquetado los importa (reduce tamaño y superficie de ataque). Quitar también `psycopg` de `dependencies` en `pyproject.toml` solo cuando ya no se use en ningún script incluido.
  - Actualizar `tests/test_auth.py` mockeando `_http_json` (sin llamadas de red reales) para cubrir: login OK, clave errónea (400), `user_state != 'active'`, institución suspendida, sin perfil y error de red.

## B.7. Paso 6 — Eliminar `.env` de la distribución y limpiar restos

1. **Carpeta del ejecutable:**
   - `EduSync.spec` ya tiene `datas=[]` (no empaqueta `.env`), **pero** existe un `dist\EduSync\.env` en tu máquina de desarrollo (quedó de copias/pruebas previas).
   - Al compilar con `pyinstaller --noconfirm EduSync.spec`, PyInstaller borra y recrea `dist\EduSync`, pero **si copias manualmente el `.env` para probar el `.exe`, lo estás volviendo a meter en la carpeta que luego comprimes y entregas**.
   - Crea un script `empaquetar_release.ps1` que compile, verifique que no haya secretos y comprima:

```powershell
# empaquetar_release.ps1 (solo para tu PC de desarrollo)
$ErrorActionPreference = "Stop"
.\.venv\Scripts\pyinstaller.exe --noconfirm EduSync.spec

$dist = "dist\EduSync"
# 1) No debe existir .env junto al ejecutable
if (Test-Path "$dist\.env") { throw "ERROR: hay un .env dentro de $dist" }

# 2) Verificar que ningún archivo de configuración del paquete contenga claves de BD o service_role
$sospechosos = Get-ChildItem $dist -Recurse -File -Include *.env,*.ini,*.txt,*.json,*.cfg |
    Select-String -Pattern "SUPABASE_DB_URL|service_role|sb_secret_" -SimpleMatch:$false
if ($sospechosos) { $sospechosos; throw "ERROR: posibles secretos encontrados en $dist" }

Write-Host "Paquete limpio de secretos de configuración en $dist"
```

2. **Ojo con los strings compilados dentro de los `.pyc`:**
   - Aunque no haya `.env`, mientras `auth.py` contenga lectura de `SUPABASE_DB_URL` (o una URL pegada en código) un ingeniero puede extraer el `.pyc` y leer la cadena de conexión. Por eso la eliminación del código `psycopg` + `SUPABASE_DB_URL` en el cliente es obligatoria antes de entregar el `.exe` a terceros.
3. **Rotar la contraseña de BD expuesta:**
   - En Supabase: **Project Settings → Database → Reset database password**.
   - Actualiza tu `.env` local de desarrollo únicamente (`.env` ya está en `.gitignore` y nunca debe subirse a GitHub).
4. **Cerrar el acceso a la tabla legada `public.users` (cuando ya nadie la use):**

```sql
-- Opción 1: borrarla definitivamente tras confirmar migración completa
drop table if exists public.users;

-- Opción 2: conservarla temporalmente pero totalmente cerrada a roles públicos
alter table public.users enable row level security;
revoke all on public.users from anon, authenticated, public;
-- (El rol postgres la sigue viendo desde SQL Editor, pero ninguna llave pública puede tocarla).
```

## B.8. Paso 7 — Verificación de seguridad antes de distribuir

Haz estas pruebas **antes** de entregar EduSync a una institución:

1. **Prueba con la llave pública sin sesión (simulando a un atacante que extrajo `SUPABASE_ANON_KEY`):**
   ```powershell
   $url = "https://<PROJECT_REF>.supabase.co"
   $anon = "<ANON_KEY>"
   Invoke-RestMethod -Uri "$url/rest/v1/perfiles?select=*" -Headers @{ apikey = $anon; Authorization = "Bearer $anon" }
   Invoke-RestMethod -Uri "$url/rest/v1/instituciones?select=*" -Headers @{ apikey = $anon; Authorization = "Bearer $anon" }
   ```
   - Debe fallar con `401`/`403` o devolver `[]` (vacío), **nunca** filas con datos.
   - Prueba también a hacer `PATCH`/`POST` sobre `/rest/v1/perfiles`: debe ser rechazado.
   - En Supabase hay además un botón **RLS / Security Advisor** (**Advisors → Security Advisor**) que te avisa si alguna tabla tiene RLS deshabilitado o políticas permisivas. Revísalo y deja todo en verde.
2. **Prueba con sesión de usuario normal (`rol = 'usuario'`):**
   - Puede llamar a `mi_contexto()` y leer su propio perfil.
   - No puede modificar `perfiles.user_state` ni `perfiles.rol` (intenta un `PATCH` desde PowerShell con su `access_token`: debe afectar 0 filas o devolver error).
   - No ve perfiles de otra institución.
3. **Prueba funcional de acceso:**
   - Usuario `active` + contraseña correcta → entra.
   - Usuario `suspended` o `inactive` → mensaje `Tu cuenta está inhabilitada...` aunque la contraseña sea correcta.
   - Institución en `suspendida` → bloqueado.
   - Contraseña incorrecta → `Usuario o contraseña incorrectos.`
4. **Prueba anti-bypass local:**
   - Crea junto al `.exe` un `.env` malicioso con `AUTH_SOURCE=env`, `app_user=hacker`, `app_password=123` → **debe seguir sin poder entrar** (por eso es obligatorio eliminar el fallback `env` en producción).

---

# PARTE C — Opción A (alternativa documentada): RPC + RLS conservando `public.users`

Si en algún momento quisieras una migración más corta sin Supabase Auth, esta opción conserva `public.users` pero **también elimina `SUPABASE_DB_URL` del cliente** (el cliente llamaría por HTTPS a `POST /rest/v1/rpc/login_app` usando solo `SUPABASE_URL` + `SUPABASE_ANON_KEY`).

Detalles clave de esta opción:
- `pgcrypto` (`crypt` / `gen_salt('bf')`) genera **bcrypt**, que **no es compatible** con el formato `pbkdf2_sha256$...` de `simat.auth.hash_password`. No se pueden mezclar sin re-hashear.
- La RPC `login_app` queda expuesta a la llave pública `anon`: sin límite de intentos, cualquiera podría hacer fuerza bruta contra esa URL. Por eso el script incluye bloqueo temporal tras varios fallos.

Script SQL de referencia (no ejecutar si vas por la Opción B):

```sql
create extension if not exists pgcrypto;

-- Columna para hash bcrypt (convive un tiempo con la columna password antigua)
alter table public.users add column if not exists password_bcrypt text;

-- Control de intentos fallidos (invisible para anon/authenticated)
create table if not exists public.login_intentos (
  nombre text primary key,
  fallos integer not null default 0,
  bloqueado_hasta timestamptz
);
alter table public.login_intentos enable row level security;
revoke all on public.login_intentos from anon, authenticated, public;

create or replace function public.login_app(p_name text, p_password text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_row public.users%rowtype;
  v_int public.login_intentos%rowtype;
  v_key text := lower(trim(coalesce(p_name, '')));
begin
  if v_key = '' or p_password is null or length(p_password) > 200 then
    return jsonb_build_object('ok', false, 'error', 'invalid_credentials');
  end if;

  select * into v_int from public.login_intentos where nombre = v_key;
  if found and v_int.bloqueado_hasta is not null and v_int.bloqueado_hasta > now() then
    return jsonb_build_object('ok', false, 'error', 'too_many_attempts');
  end if;

  select * into v_row from public.users where lower(name) = v_key limit 1;

  if not found or v_row.password_bcrypt is null then
    -- Igualar tiempo para no revelar si el usuario existe
    perform crypt(coalesce(p_password, ''), gen_salt('bf', 10));
    insert into public.login_intentos (nombre, fallos, bloqueado_hasta)
    values (v_key, 1, null)
    on conflict (nombre) do update
      set fallos = case when public.login_intentos.bloqueado_hasta < now()
                        then 1 else public.login_intentos.fallos + 1 end,
          bloqueado_hasta = case
            when (case when public.login_intentos.bloqueado_hasta < now()
                       then 1 else public.login_intentos.fallos + 1 end) >= 8
            then now() + interval '5 minutes' else null end;
    return jsonb_build_object('ok', false, 'error', 'invalid_credentials');
  end if;

  if crypt(p_password, v_row.password_bcrypt) <> v_row.password_bcrypt then
    insert into public.login_intentos (nombre, fallos, bloqueado_hasta)
    values (v_key, 1, null)
    on conflict (nombre) do update
      set fallos = case when public.login_intentos.bloqueado_hasta < now()
                        then 1 else public.login_intentos.fallos + 1 end,
          bloqueado_hasta = case
            when (case when public.login_intentos.bloqueado_hasta < now()
                       then 1 else public.login_intentos.fallos + 1 end) >= 8
            then now() + interval '5 minutes' else null end;
    return jsonb_build_object('ok', false, 'error', 'invalid_credentials');
  end if;

  -- Login correcto: limpiar contador
  delete from public.login_intentos where nombre = v_key;

  if lower(coalesce(v_row.user_state, '')) <> 'active' then
    return jsonb_build_object('ok', false, 'error', 'disabled');
  end if;

  if v_row.due_date is not null and v_row.due_date < current_date then
    return jsonb_build_object('ok', false, 'error', 'expired');
  end if;

  return jsonb_build_object('ok', true, 'username', v_row.name, 'user_state', v_row.user_state);
end;
$$;

revoke all on function public.login_app(text, text) from public, authenticated;
grant execute on function public.login_app(text, text) to anon;

-- Cerrar por completo la tabla users a cualquier acceso directo externo:
alter table public.users enable row level security;
revoke all on public.users from anon, authenticated, public;
```

Para poblar `password_bcrypt` sin guardar la clave en el historial de queries de Supabase, hazlo desde un script local de administración que genere el hash bcrypt en Python o que llame a un SQL parametrizado desde tu PC con `psycopg` (usando tu `.env` de desarrollo), nunca pegando contraseñas reales en texto plano dentro de consultas guardadas en el historial de Supabase. Y aplica exactamente la misma limpieza del cliente (eliminar `psycopg`/`SUPABASE_DB_URL` y `AUTH_SOURCE=env`, quitar `.env` de `dist`).

---

# PARTE D — Auto-actualización y datos por institución (continuación de la arquitectura)

Una vez implementada la Opción B:

1. **Base de datos local por institución (requisito 2 de multi-institución):**
   - Hoy `src/simat/configuracion.py` guarda `modelo/edusync.db` en una ruta fija/relativa.
   - Cambiar a: `Path(os.environ["APPDATA"]) / "EduSync" / "data" / institucion_codigo / "edusync.db"`.
   - Ventajas: escribible sin permisos de administrador (a diferencia de `C:\Program Files\...`), no se borra al actualizar/reinstalar el programa y queda aislada por institución.
   - Migración inicial: al iniciar sesión y conocer `institucion_codigo` (`mi_contexto()`), si ya existe `modelo/edusync.db` de la configuración previa, copiarla/migrarla una vez a la carpeta de esa institución (preguntando o copiando solo configuración).
2. **Verificación y descarga de nueva versión (requisito 3):**
   - Versión actual en el código: `src/simat/__init__.py` → `__version__` (hoy `"0.1.0"`), también presente en `pyproject.toml`.
   - Al iniciar (tras login, usando `mi_contexto()` o `GET /rest/v1/app_releases?activa=eq.true&order=created_at.desc&limit=1` con el `access_token`), comparar versión remota vs `__version__` (`packaging.version` o tupla de enteros `(mayor, menor, parche)`).
   - Si hay versión mayor: mostrar aviso con notas, descargar `url_descarga` a `%TEMP%\EduSyncUpdate\`, **verificar SHA256** contra `app_releases.sha256` antes de ejecutar nada, y lanzar instalador/actualizador externo que reemplace los archivos de EduSync y vuelva a abrirlo.
   - El archivo descargable debe alojarse en un bucket o hosting de confianza; el instalador idealmente firmado digitalmente (Authenticode) para evitar alertas de Windows SmartScreen.

---

# PARTE E — Checklist resumen para el día que se implemente

- [ ] Contraseña de BD `postgres` rotada en Supabase (la anterior quedó expuesta en chat).
- [ ] `.env` de desarrollo actualizado (solo en tu PC, nunca en Git ni en `dist`).
- [ ] Opción B elegida y script SQL de **B.3** ejecutado sin errores en SQL Editor.
- [ ] **Security Advisor** de Supabase sin alertas críticas de RLS.
- [ ] `auth.users` creado para `superadmin` y usuarios + filas en `public.perfiles`.
- [ ] Pruebas con `anon` key en PowerShell confirman que `perfiles` e `instituciones` no son legibles sin sesión ni modificables por usuarios normales.
- [ ] `src/simat/supabase_publico.py` creado solo con `SUPABASE_URL` y llave pública.
- [ ] `src/simat/auth.py` migrado a HTTPS (`/auth/v1/token` + RPC `mi_contexto`), **sin `psycopg`, sin `SUPABASE_DB_URL` y sin `AUTH_SOURCE=env` / fallback `app_user` en producción**.
- [ ] Pruebas `tests/test_auth.py` actualizadas y `pytest -q` en verde.
- [ ] `EduSync.spec` sin `psycopg` en `hiddenimports` (y `pyproject.toml` revisado).
- [ ] Reconstrucción limpia del `.exe` y verificación de que `dist\EduSync\.env` **no existe**.
- [ ] Migración o eliminación segura de `public.users` legada.
- [ ] (Siguiente paso multi-institución) `edusync.db` por institución en `%APPDATA%\EduSync\data\<codigo>\` y chequeo de `app_releases`.

### Problemas típicos que ya vivimos y cómo evitarlos
- **PyCharm / `.exe` no toma cambios del `.env`:** `load_dotenv()` usa `override=False` por defecto y se ejecuta una vez por proceso. Variables ya definidas en el entorno de Windows o en la *Run Configuration* de PyCharm tienen prioridad sobre el archivo `.env`. Cierra el proceso por completo y revisa el panel de variables de entorno de la configuración de ejecución de PyCharm.
- **Error `failed to resolve host 'db....supabase.co'`:** era DNS/conexión directa IPv6; por HTTPS (Opción A o B) se usa `https://<PROJECT_REF>.supabase.co`, que ya resuelve sin problema en redes IPv4. Esto además elimina dependencia de puertos `5432`/`6543` abiertos en firewalls escolares.
- **Error `No se pudo consultar la tabla '...'`:** era un typo en `SUPABASE_USERS_TABLE` (`postgress`); con Supabase Auth + RPC `mi_contexto()` desaparece esa configuración frágil del cliente.
