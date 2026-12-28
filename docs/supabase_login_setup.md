# Configuración Supabase (login de la app EduSync)

> **ADVERTENCIA DE SEGURIDAD (importante):** este documento describe el método **transicional actual** (conexión directa PostgreSQL con `psycopg` y `SUPABASE_DB_URL`). Ese método **expone la contraseña del superusuario `postgres` si distribuyes el `.env` junto al `.exe`**.
>
> - `.env` es **solo para tu PC de desarrollo**. Nunca lo incluyas en la carpeta `dist\EduSync` que entregues a instituciones.
> - Para pasar a producción sin secretos en el cliente, sigue la guía paso a paso: **[`migracion_auth_supabase_segura.md`](./migracion_auth_supabase_segura.md)** (Opción B: Supabase Auth nativo + RLS, recomendada; y Opción A: RPC + RLS).

1. Crea un proyecto en Supabase.
2. En Supabase > Project Settings > Database, copia la conexión (URI).
3. En tu `.env` agrega:

```env
SUPABASE_DB_URL=postgresql://USER:PASSWORD@HOST:5432/postgres?sslmode=require
SUPABASE_USERS_TABLE=users
```

4. Crea la tabla y un usuario inicial (ejemplo para tabla `users`):

```sql
create table if not exists public.users (
  name text not null unique,
  password text not null,
  due_date date,
  created_at timestamptz not null default now(),
  user_state text not null default 'active'
);

-- Ejemplo (idealmente password con hash PBKDF2 generado por simat.auth.hash_password)
insert into public.users (name, password, due_date, user_state)
values ('andrew', 'PEGA_AQUI_EL_HASH_O_PASSWORD', null, 'active')
on conflict (name) do update
set password = excluded.password,
    user_state = excluded.user_state;
```

> La app verifica: usuario + contraseña correctos y `user_state = 'active'`.

5. Genera el hash de contraseña localmente (no guardes texto plano):

```powershell
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'src'); from simat.auth import hash_password; print(hash_password('TU_PASSWORD'))"
```

> Nota: el método actual solo verifica hashes `pbkdf2_sha256$...` generados por `simat.auth.hash_password` (además de texto plano legado). No uses `crypt()` de PostgreSQL aquí porque genera bcrypt, formato que `src/simat/auth.py` no reconoce. En la tabla `users` el único valor que habilita el ingreso es `user_state = 'active'` (en minúsculas); cualquier otro valor bloquea el acceso.

## Suspender / reactivar usuarios (control superadministrador)

- Suspender (no podrá ingresar):
```sql
update public.users
set user_state = 'inactive'
where name = 'usuario_demo';
```

- Reactivar:
```sql
update public.users
set user_state = 'active'
where name = 'usuario_demo';
```

## Recomendación de control
Para esta fase es suficiente con:
- `user_state` (`active` / `inactive` o `inhabilitado`) para cortar acceso por no pago/incumplimiento.
- `due_date` para controlar vencimiento de pago (puedes automatizar bloqueo en una fase siguiente).

Opcional (siguiente fase): rol superadmin, auditoría de accesos y panel admin dentro de la app.
