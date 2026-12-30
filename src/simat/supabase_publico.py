"""Datos públicos de Supabase que viajan en el ejecutable.

No son secretos: la llave "publishable" solo permite iniciar sesión, y el acceso a los
datos lo controla el servidor. NUNCA poner aquí SUPABASE_DB_URL ni una llave secreta.

No se pueden cambiar desde ``.env`` a propósito: si se pudiera, bastaría con apuntar a
un servidor propio para saltarse el inicio de sesión.
"""

SUPABASE_URL = "https://dlwwlndinfcelsezrfuh.supabase.co"
SUPABASE_LLAVE_PUBLICA = "sb_publishable_JlxOK6U1CP1dytpwJE6kFg_pJ_wXcBg"
DOMINIO_CORREO_INTERNO = "edusync.local"
