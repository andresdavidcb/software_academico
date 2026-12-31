"""Textos visibles de la interfaz gráfica de EduSync.

Centraliza etiquetas, botones, pestañas, mensajes de estado y diálogos para que
las vistas y los controladores no tengan cadenas de texto dispersas en el código.

Nota: este archivo no reemplaza a ``src/simat/texto.py`` (que contiene utilidades
de normalización de texto para comparar datos de SIMAT/SGES).
"""

from __future__ import annotations

APP_NAME = "EduSync"
APP_TAGLINE = "Gestión académica automatizada"
ANCHO = 1100
ALTO = 700
ANCHO_MIN = 980
ALTO_MIN = 640
# Si validar la sesión guardada tarda más, se muestra la pantalla de espera.
MS_ESPERA_OCULTA = 1500
MS_MENSAJE_TEMPORAL = 5000


class TextosLogin:
    BRANDING_DESC = "Automatiza procesos SIMAT y SGES\ncon una experiencia clara y segura."
    TITULO = "Iniciar sesión"
    SUBTITULO = "Ingresa tus credenciales para continuar."
    USUARIO = "Usuario"
    CONTRASENA = "Contraseña"
    BOTON_INGRESAR = "Ingresar"
    BOTON_VALIDANDO = "Validando..."
    PIE = "Acceso local de la aplicación EduSync."
    ESTADO_INICIAL = "Listo para iniciar sesión."
    VALIDANDO = "Validando credenciales..."
    RESTAURANDO = "Recuperando tu sesión..."
    FALLO = "Inicio de sesión fallido."
    ERROR_CONEXION = "No se pudo iniciar sesión. Verifica la conexión e intenta de nuevo."
    CUENTA_INHABILITADA = "Tu cuenta está inhabilitada. Contacta al administrador."
    SESION_INICIADA = "Sesión iniciada\n{nombre}{rol}"
    BIENVENIDA = "Bienvenido, {nombre}."


class TextosMenuPrincipal:
    PANEL_PROCESOS = "Panel de procesos"
    TITULO_MENU = "MENÚ PRINCIPAL"
    CERRAR_SESION = "Cerrar sesión"
    CENTRO_AUTOMATIZACION = "Centro de automatización académica"
    BADGE = "  EduSync  "
    SUFIJO_BLOQUEADO = " (bloqueado)"
    AVISO_BLOQUEADO = "Diligencia todos los datos para avanzar en los demás procesos"
    PENDIENTE_LECTURA_FALLIDA = ("Configuración", "No se pudo leer la configuración local")
    SECCION_ACTIVA = "Sección activa: {seccion}"

    KEY_FIN = "fin"
    KEY_INICIO = "inicio"
    KEY_DOCENTES = "docentes"
    KEY_CONFIG = "config"
    KEY_PERFIL = "perfil"
    KEY_USUARIOS = "usuarios"
    # No dependen de los datos de la institución: nunca se bloquean.
    KEYS_SIN_BLOQUEO = (KEY_CONFIG, KEY_PERFIL, KEY_USUARIOS)
    # Cada rol ve solo su propio menú, en este orden de arriba hacia abajo.
    KEYS_USUARIO = (KEY_CONFIG, KEY_DOCENTES, KEY_FIN, KEY_INICIO)
    KEYS_SUPERADMIN = (KEY_PERFIL, KEY_USUARIOS)

    ITEM_FIN = ("Fin año escolar", "Procesos de cierre y control del año lectivo.")
    ITEM_INICIO = (
        "Inicio año escolar",
        "Procesos de preparación y sincronización del nuevo año.",
    )
    ITEM_DOCENTES = ("Nómina docentes", "Consulta y carga de docentes desde SGES.")
    ITEM_CONFIG = ("Configuración", "Datos de la institución y credenciales de los portales.")
    ITEM_PERFIL = ("Perfil de usuario", "Nombre de usuario y contraseña de tu cuenta.")
    ITEM_USUARIOS = ("Usuarios", "Suspensión y reactivación de cuentas de EduSync.")

    PROCESO_EN_EJECUCION_TITULO = "Proceso en ejecución"
    PROCESO_EN_EJECUCION_MSG = "Espera a que finalice el proceso actual antes de cerrar sesión."


class TextosProcesos:
    REALIZADO = "✓ Realizado"
    ULTIMA_EJECUCION = "Última ejecución: {fecha}"
    EJECUTAR = "Ejecutar"
    EJECUTAR_DE_NUEVO = "Ejecutar de nuevo"
    PROXIMAMENTE = "Próximamente"

    DIALOGO_REEJEC_TITULO = "Proceso ya realizado"
    DIALOGO_REEJEC_ICONO = "⚠"
    MENSAJE_REEJECUCION = "Este proceso ya se realizó, ¿qué desea hacer?"
    OPCION_REEMPLAZAR = "Descargar nuevamente y reemplazarlos"
    OPCION_CANCELAR = "No deseo ejecutar este proceso"

    ERROR_STATUS = "Ocurrió un error durante la ejecución."
    ERROR_TITULO = "Error"
    ERROR_MENSAJE = "Ops, algo salió mal, intento de nuevo más tarde!"
    SIN_COMPROBAR_STATUS = "No se pudo comprobar tu cuenta. El proceso no se ejecutó."
    SIN_COMPROBAR_TITULO = "Sin conexión"
    EXITO_STATUS = "Proceso completado correctamente."
    EXITO_TITULO = "Proceso finalizado"
    EXITO_MENSAJE = "El procedimiento se realizó correctamente"


class TextosFinalizacion:
    KEY = TextosMenuPrincipal.KEY_FIN
    LABEL, DESCRIPCION_MENU = TextosMenuPrincipal.ITEM_FIN

    HEADER = (
        "Finalización año escolar",
        "Cierre académico y control de resultados del periodo.",
        "Procesos de finalización",
        "Selecciona una acción para ejecutar el proceso correspondiente.",
    )

    ID_REPROBADOS = "reprobados"
    TITULO_REPROBADOS = "Registrar reprobados"
    DESC_REPROBADOS = "Marca en SIMAT los estudiantes reprobados según el consolidado."
    STATUS_REPROBADOS = "Registrando reprobados en SIMAT..."
    CONFIRMAR_TITULO = "Confirmar acción"
    MENSAJE_CONFIRMACION = (
        "Está a punto de reprobar los estudiantes del año lectivo. "
        "Una vez presione Sí, el proceso se hará efectivo y no se podrán deshacer los cambios."
    )

    ID_CONSOLIDADO = "consolidado_final"
    TITULO_CONSOLIDADO = "Generar consolidado final"
    DESC_CONSOLIDADO = (
        "Descarga el consolidado final desde SGES en la carpeta consolidados."
    )
    STATUS_CONSOLIDADO = "Generando consolidado final desde SGES..."

    ID_EFICIENCIA = "eficiencia_interna"
    TITULO_EFICIENCIA = "Generar cuadro de eficiencia interna"
    DESC_EFICIENCIA = "Módulo en preparación. Próximamente disponible."

    ID_EVALUACION = "evaluacion_docente"
    TITULO_EVALUACION = "Evaluación docente"
    DESC_EVALUACION = "Busca a cada docente en Humano en línea y abre sus evidencias."
    STATUS_EVALUACION = "Conectando con Humano en línea..."
    STATUS_VERIFICACION = (
        "Humano en línea pide una verificación: resuélvela en la ventana de Chrome. "
        "EduSync continuará solo."
    )
    STATUS_VERIFICADO = "Verificación completada. Continuando..."

    PROXIMAMENTE_MENSAJE = (
        "El módulo 'Generar cuadro de eficiencia interna' estará disponible en una próxima fase."
    )


class TextosInicio:
    KEY = TextosMenuPrincipal.KEY_INICIO
    LABEL, DESCRIPCION_MENU = TextosMenuPrincipal.ITEM_INICIO

    HEADER = (
        "Inicio año escolar",
        "Preparación operativa y sincronización para el nuevo año lectivo.",
        "Procesos de inicio",
        "Ejecuta reportes, matrículas y sincronización con las plataformas integradas.",
    )

    ID_MATRICULAS = "matriculas_masivas"
    TITULO_MATRICULAS = "Matrículas masivas"
    DESC_MATRICULAS = "Matrículas masivas por sede y grado en SIMAT."
    STATUS_MATRICULAS = "Ejecutando matrículas masivas en SIMAT..."

    ID_REPORTES = "reportes_simat"
    TITULO_REPORTES = "Generar reporte de matrículas SIMAT"
    DESC_REPORTES = "Genera, descarga y procesa el reporte de matrículas desde SIMAT."
    STATUS_REPORTES = "Generando reportes SIMAT..."

    ID_SINCRONIZACION = "sincronizacion_sges"
    TITULO_SINCRONIZACION = "Sincronización matrículas SGES"
    DESC_SINCRONIZACION = (
        "Conecta con SGES y valida/configura el año escolar para sincronización."
    )
    STATUS_SINCRONIZACION = "Sincronizando matrículas con SGES..."


class TextosDocentes:
    KEY = TextosMenuPrincipal.KEY_DOCENTES
    LABEL, DESCRIPCION_MENU = TextosMenuPrincipal.ITEM_DOCENTES

    HEADER = (
        "Nómina docentes",
        "Carga información de docentes desde SGES.",
        "Docentes",
        "Selecciona una pestaña y ejecuta la acción disponible.",
    )

    TAB_SGES = "Docentes SGES"
    TAB_LISTADO = "Listado docentes"
    DESC_TAB_LISTADO = "Docentes guardados en este equipo."
    DESC_TAB_SGES = "Consulta de docentes registrados en SGES."
    ID_PROCESO = "docentes_sges"
    TITULO_TARJETA = "Obtener docentes SGES"
    DESCRIPCION_TARJETA = (
        "Inicia sesión en SGES, consulta la lista de docentes y la muestra en la pestaña "
        "Listado docentes."
    )
    BOTON_INICIAL = "Obtener docentes SGES"
    STATUS_PROCESO = "Obteniendo docentes desde SGES..."

    # Campo de la tabla personas: (título de la columna, ancho).
    COLUMNAS_LISTADO = {
        "nombre": ("Nombre", 165),
        "tipo_documento": ("Tipo de documento", 142),
        "numero_documento": ("N.º documento", 98),
        "rol": ("Rol", 68),
        "tipo_nombramiento": ("Nombramiento", 102),
    }
    LISTADO_VACIO = "Aún no hay docentes. Cárgalos desde la pestaña Docentes SGES."
    LISTADO_AYUDA = "{total} docentes. Haz doble clic en un dato para editarlo."
    DATO_GUARDADO = "Dato guardado: {nombre}."
    ERROR_GUARDAR = "No se pudo guardar el dato. Intenta de nuevo."


class TextosPerfil:
    KEY = TextosMenuPrincipal.KEY_PERFIL
    LABEL, DESCRIPCION_MENU = TextosMenuPrincipal.ITEM_PERFIL

    HEADER = (
        "Perfil de usuario",
        "Administra los datos de tu cuenta.",
        "Datos de la cuenta",
        "Modifica tu nombre de usuario o solicita una nueva contraseña.",
    )

    DESC_NOMBRE = "Es el nombre con el que inicias sesión en EduSync."
    NOMBRE_USUARIO = "Nombre de usuario"
    GUARDAR = "Guardar"
    DESC_CONTRASENA = "Solicita una nueva contraseña para tu cuenta."
    SOLICITAR_CONTRASENA = "Solicitar nueva contraseña"
    PROXIMAMENTE = "Esta función estará disponible próximamente."


class TextosUsuarios:
    KEY = TextosMenuPrincipal.KEY_USUARIOS
    LABEL, DESCRIPCION_MENU = TextosMenuPrincipal.ITEM_USUARIOS

    HEADER = (
        "Usuarios",
        "Controla quién puede usar EduSync.",
        "Cuentas de usuario",
        "Selecciona una cuenta para suspenderla o reactivarla.",
    )

    COLUMNAS = ("Usuario", "Estado", "Rol", "Vence", "Institución")
    ROLES = {
        "superadmin": "Superadministrador",
        "admin_institucion": "Admin. de institución",
        "usuario": "Usuario",
    }
    ESTADOS = {"active": "Activa", "suspended": "Suspendida", "inactive": "Inactiva"}
    ESTADO_VENCIDA = "Vencida"
    CUENTA_PROPIA = "{usuario} (tú)"
    SIN_VALOR = "—"

    ACTUALIZAR = "Actualizar"
    SUSPENDER = "Suspender cuenta"
    REACTIVAR = "Reactivar cuenta"

    CARGANDO = "Cargando usuarios..."
    GUARDANDO = "Guardando el cambio..."
    TOTAL = "{total} cuentas registradas."
    TOTAL_UNA = "1 cuenta registrada."
    SUSPENDIDA = "La cuenta de {usuario} quedó suspendida."
    REACTIVADA = "La cuenta de {usuario} quedó activa."
    AYUDA_PROPIA = "No puedes suspender tu propia cuenta."

    CONFIRMAR_TITULO = "Suspender cuenta"
    CONFIRMAR_MENSAJE = (
        "¿Suspender la cuenta de {usuario}?\n\n"
        "No podrá iniciar sesión ni ejecutar procesos nuevos. "
        "Puedes reactivarla cuando quieras."
    )

    ERROR_PERMISO = "Solo un superadministrador activo puede administrar usuarios."
    ERROR_NO_INSTALADO = "El servidor aún no tiene habilitada la administración de usuarios."
    ERROR_INESPERADO = "No se pudo completar la operación. Intenta de nuevo."


class TextosConfiguracion:
    KEY = TextosMenuPrincipal.KEY_CONFIG
    LABEL, DESCRIPCION_MENU = TextosMenuPrincipal.ITEM_CONFIG

    HEADER = (
        "Configuración",
        "Administra los datos locales de la institución y los accesos a portales.",
        "Configuración de la institución",
        "Completa los campos y pulsa Guardar para habilitar los demás menús.",
    )

    TAB_INSTITUCION = "Datos institucionales"
    TAB_SIMAT = "SIMAT"
    TAB_SGES = "SGES"
    TAB_HUMANO = "Humano en línea"
    TABS = (TAB_INSTITUCION, TAB_SIMAT, TAB_SGES, TAB_HUMANO)

    DESC_TAB_INSTITUCION = "Completa los datos de la institución."
    DESC_TAB_SIMAT = "Datos para ingresar a SIMAT."
    DESC_TAB_SGES = "Datos para ingresar a SGES."
    DESC_TAB_HUMANO = "Datos para ingresar a Humano en línea."

    NOMBRE_INSTITUCION = "Nombre de la institución"
    DOCUMENTO_INSTITUCION = "Documento de identificación"
    NOMBRE_RECTOR = "Nombre del rector"
    FIRMA_DIGITAL = "Firma digital"
    SELECCIONAR_IMAGEN = "Seleccionar imagen"
    PREVIEW_INICIAL = "Sin imagen seleccionada"
    PREVIEW_VACIO = "Sin imagen\nseleccionada"
    PREVIEW_NO_ENCONTRADA = "No se encontró\nla imagen"
    PREVIEW_ERROR = "No se pudo mostrar\nla imagen"

    USUARIO = "Usuario"
    CONTRASENA = "Contraseña"
    PAGINA_WEB = "Página web"
    DOCUMENTO_IDENTIDAD = "Documento de identidad"
    GUARDAR = "Guardar"

    DIALOGO_FIRMA_TITULO = "Seleccionar firma digital"
    DIALOGO_FIRMA_FILETYPES = (
        ("Imágenes (PNG o JPG)", "*.png *.jpg *.jpeg"),
        ("PNG", "*.png"),
        ("JPG", "*.jpg *.jpeg"),
        ("Todos los archivos", "*.*"),
    )

    FIRMA_PROGRESO = "Procesando imagen... {porcentaje} %"
    FIRMA_PROCESANDO_STATUS = "Procesando la imagen de la firma. Espera un momento..."
    FIRMA_TERMINADA_STATUS = "Procesamiento de la imagen finalizado."
    FIRMA_ERROR_PROCESO = "No se pudo procesar la imagen automáticamente: {error}"
    FIRMA_ACCIONES = {
        "fondo_removido": "Imagen cargada: se quitó el fondo y se ajustó la firma.",
        "recortada": "Imagen cargada: ya tenía fondo transparente; se ajustó al tamaño de la firma.",
        "sin_cambios": "Imagen cargada.",
    }
    FIRMA_CARGADA_DEFAULT = "Imagen cargada."

    GUARDAR_ERROR_TITULO = "Error"
    GUARDAR_ERROR = "No se pudo guardar la configuración. Intenta de nuevo."
    PARCIAL_STATUS = "Configuración guardada parcialmente. Faltan datos para habilitar los menús."
    PARCIAL_MENSAJE = "Datos guardados. Continúa con {seccion}."
    COMPLETA_STATUS = "Configuración guardada. Todos los menús están habilitados."
    COMPLETA_MENSAJE = "Configuración guardada."
    COMPLETA_DIALOGO_TITULO = "Configuración guardada"
    COMPLETA_DIALOGO_MENSAJE = (
        "La configuración se guardó correctamente. Ya puedes acceder a todos los menús."
    )
