-- EduSync: suspender y reactivar cuentas desde la aplicación (solo superadmin).
-- Se aplica con: python scripts/administrar_supabase.py aplicar
-- Requiere 01_login_seguro.sql. Se puede ejecutar varias veces y no modifica datos.

-- Detiene la operación si quien llama no es un superadmin con acceso vigente. Se
-- comprueba en el servidor: ocultar el menú en la aplicación no sería suficiente.
create or replace function public.exigir_superadmin()
returns void
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  contexto jsonb := public.mi_contexto();
begin
  if contexto is null
     or contexto ->> 'rol' is distinct from 'superadmin'
     or contexto ->> 'user_state' is distinct from 'active'
     or coalesce(contexto ->> 'institucion_estado', 'activa') <> 'activa'
     or (contexto ->> 'vencida')::boolean then
    raise exception 'Solo un superadmin activo puede administrar usuarios.'
      using errcode = '42501';
  end if;
end;
$$;

create or replace function public.admin_listar_usuarios()
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  perform public.exigir_superadmin();
  return (
    select coalesce(jsonb_agg(jsonb_build_object(
      'username', p.username,
      'rol', p.rol,
      'user_state', p.user_state,
      'due_date', p.due_date,
      'vencida', coalesce(
        p.due_date < (now() at time zone 'America/Bogota')::date, false
      ),
      'institucion', i.nombre,
      'es_propia', p.id = auth.uid()
    ) order by p.username), '[]'::jsonb)
    from public.perfiles p
    left join public.instituciones i on i.id = p.institucion_id
  );
end;
$$;

-- Los avisos con código P0001 se muestran tal cual en la aplicación.
create or replace function public.admin_cambiar_estado(p_username text, p_estado text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  destino uuid;
begin
  perform public.exigir_superadmin();
  if p_estado is null or p_estado not in ('active', 'suspended') then
    raise exception 'El estado solicitado no es válido.' using errcode = 'P0001';
  end if;
  select id into destino from public.perfiles where username = lower(btrim(p_username));
  if destino is null then
    raise exception 'Ese usuario ya no existe. Actualiza la lista.' using errcode = 'P0001';
  end if;
  if destino = auth.uid() then
    raise exception 'No puedes cambiar el estado de tu propia cuenta.' using errcode = 'P0001';
  end if;
  update public.perfiles
  set user_state = p_estado, updated_at = now()
  where id = destino;
end;
$$;

-- Supabase concede permisos por defecto a las funciones nuevas: se quitan todos.
revoke all on function public.exigir_superadmin() from public, anon, authenticated;
revoke all on function public.admin_listar_usuarios() from public, anon, authenticated;
revoke all on function public.admin_cambiar_estado(text, text) from public, anon, authenticated;
grant execute on function public.admin_listar_usuarios() to authenticated;
grant execute on function public.admin_cambiar_estado(text, text) to authenticated;
