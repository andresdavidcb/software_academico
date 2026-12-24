# Configuraci?n Supabase (login de la app EduSync)

1. Crea un proyecto en Supabase.
2. En Supabase > Project Settings > Database, copia la conexi?n (URI).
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

> La app verifica: usuario + contrase?a correctos y `user_state = 'active'`.

5. Genera el hash de contrase?a localmente (no guardes texto plano):

```powershell
.\.venv\Scripts\python.exe -c "from simat.auth import hash_password; print(hash_password('TU_PASSWORD'))"
```

## Suspender / reactivar usuarios (control superadministrador)

- Suspender (no podr? ingresar):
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

## Recomendaci?n de control
Para esta fase es suficiente con:
- `user_state` (`active` / `inactive` o `inhabilitado`) para cortar acceso por no pago/incumplimiento.
- `due_date` para controlar vencimiento de pago (puedes automatizar bloqueo en una fase siguiente).

Opcional (siguiente fase): rol superadmin, auditor?a de accesos y panel admin dentro de la app.
