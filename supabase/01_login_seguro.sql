-- EduSync: control de acceso sobre Supabase Auth.
-- Se aplica con: python scripts/administrar_supabase.py aplicar
-- Se puede ejecutar varias veces. No borra datos ni la tabla antigua public.users.

create table if not exists public.instituciones (
  id uuid primary key default gen_random_uuid(),
  codigo text not null unique,
  nombre text not null,
  estado text not null default 'activa'
    check (estado in ('activa', 'suspendida', 'inactiva')),
  created_at timestamptz not null default now()
);

create table if not exists public.perfiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text not null unique check (username = lower(btrim(username))),
  rol text not null default 'usuario'
    check (rol in ('superadmin', 'admin_institucion', 'usuario')),
  user_state text not null default 'active'
    check (user_state in ('active', 'inactive', 'suspended')),
  institucion_id uuid references public.instituciones(id) on delete restrict,
  due_date date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Con RLS activo, sin políticas y sin permisos, la llave pública no puede leer ni
-- escribir estas tablas. La aplicación solo dispone de la función mi_contexto().
alter table public.instituciones enable row level security;
alter table public.perfiles enable row level security;
revoke all on public.instituciones, public.perfiles from public, anon, authenticated;

-- Quién es el usuario de la sesión y si tiene acceso vigente. El vencimiento se
-- calcula aquí para no depender del reloj del equipo del cliente.
create or replace function public.mi_contexto()
returns jsonb
language sql
stable
security definer
set search_path = ''
as $$
  select jsonb_build_object(
    'username', p.username,
    'rol', p.rol,
    'user_state', p.user_state,
    'institucion_estado', i.estado,
    'vencida', coalesce(
      p.due_date < (now() at time zone 'America/Bogota')::date, false
    )
  )
  from public.perfiles p
  left join public.instituciones i on i.id = p.institucion_id
  where p.id = auth.uid();
$$;

revoke all on function public.mi_contexto() from public, anon;
grant execute on function public.mi_contexto() to authenticated;

-- La tabla antigua guarda contraseñas en texto plano: se cierra a las llaves
-- públicas. Las versiones anteriores de EduSync entran como postgres y no se afectan.
do $$
begin
  if to_regclass('public.users') is not null then
    alter table public.users enable row level security;
    revoke all on public.users from public, anon, authenticated;
  end if;
end
$$;
