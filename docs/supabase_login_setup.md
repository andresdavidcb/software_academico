# Inicio de sesión de EduSync con Supabase

EduSync comprueba usuario y contraseña con **Supabase Auth** por HTTPS. El ejecutable
solo lleva la dirección del proyecto y la llave pública
(`src/simat/supabase_publico.py`), así que los clientes no necesitan `.env`.

## Puesta en marcha (una sola vez)

1. Crear las tablas y las funciones de acceso (repetir si cambia algo en `supabase/`):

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

## Sesión recordada

EduSync recuerda la sesión 24 horas desde que se escribe la contraseña. Guarda los tokens
de Supabase (no la contraseña) en `modelo/edusync.db`, cifrados con el usuario de Windows.
Cada vez que se abre, el servidor comprueba la cuenta. **Cerrar sesión** la borra; úsalo en
equipos compartidos. El plazo está en `DURACION`, en `src/simat/sesion_guardada.py`.

## Suspender o reactivar

El `superadmin` tiene un menú propio, sin los procesos: **Perfil de usuario** (por ahora solo
el formulario) y **Usuarios**. En **Usuarios** se elige la cuenta y se pulsa **Suspender cuenta** o **Reactivar cuenta**. Nadie puede suspender su propia cuenta,
y el servidor rechaza la petición si quien la hace no es un superadmin activo.

También se puede hacer desde el equipo de desarrollo:

```powershell
python scripts/administrar_supabase.py perfil <usuario> --estado suspended
python scripts/administrar_supabase.py perfil <usuario> --estado active
```

El acceso se comprueba al iniciar sesión y antes de cada proceso. Si la cuenta se suspendió
con EduSync abierto, el proceso no empieza y se vuelve al inicio de sesión; un proceso que
ya estaba en marcha termina. Sin conexión con el servidor no se inician procesos.

También impiden entrar una `due_date` vencida en `perfiles` y una institución que no esté
`activa`.
