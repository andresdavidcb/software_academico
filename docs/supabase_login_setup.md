# Inicio de sesión de EduSync con Supabase

EduSync comprueba usuario y contraseña con **Supabase Auth** por HTTPS. El ejecutable
solo lleva la dirección del proyecto y la llave pública
(`src/simat/supabase_publico.py`), así que los clientes no necesitan `.env`.

## Puesta en marcha (una sola vez)

1. Crear las tablas y la función de acceso:

   ```powershell
   python scripts/administrar_supabase.py aplicar
   ```

2. En Supabase, **Authentication > Sign In / Providers**, desactivar
   **Allow new users to sign up**. Los accesos los crea solo el administrador.
3. Crear las cuentas (siguiente apartado) y comprobar que todo quedó cerrado:

   ```powershell
   python scripts/administrar_supabase.py verificar
   ```

4. Cuando nadie use versiones anteriores, borrar la tabla antigua `public.users`
   (guarda contraseñas en texto plano) y cambiar la contraseña de la base de datos.

## Crear un usuario

1. **Authentication > Users > Add user > Create new user**: correo
   `<usuario>@edusync.local`, una contraseña nueva y **Auto Confirm User** activado.
2. Darle acceso: `python scripts/administrar_supabase.py perfil <usuario>`
   (`--rol superadmin` para un administrador, `--correo` si usa un correo real).

En EduSync la persona escribe solo `<usuario>`.

## Suspender o reactivar

```powershell
python scripts/administrar_supabase.py perfil <usuario> --estado suspended
python scripts/administrar_supabase.py perfil <usuario> --estado active
```

El bloqueo se aplica en el siguiente inicio de sesión. También impiden entrar una
`due_date` vencida en `perfiles` y una institución que no esté `activa`.
