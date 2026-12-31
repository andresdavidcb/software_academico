# Plan: formulario web para docentes con Supabase

> **Estado:** pendiente. Aquí solo se documenta la decisión; no hay código ni cambios
> en Supabase.
>
> **Se hará después** de registrar en Humano en línea las contribuciones y evidencias de
> un docente, usando el archivo que hoy genera el formulario de Google.

## 1. Situación actual

El formulario de Google (Apps Script) recoge las contribuciones, criterios y evidencias
de cada docente en una hoja de cálculo, que se descarga como Excel. El archivo ya tiene
el formato necesario para los pasos en Humano en línea.

Sirve para desarrollar y probar, pero no para distribuir EduSync:

1. **Configuración por rector.** Cada uno tendría que crear la hoja, pegar el código y
   publicarlo. Usar una sola cuenta de Google para todos no es seguro: los datos de todos
   los colegios quedarían juntos y visibles para quien tenga esa cuenta.
2. **Paso manual del archivo.** El usuario tendría que descargarlo y copiarlo en una
   carpeta determinada, algo inviable en un programa de automatización.

## 2. Solución elegida

Una página web propia que guarda las respuestas en Supabase, que EduSync ya usa para el
inicio de sesión.

1. El rector pulsa **Crear enlace para docentes** en EduSync.
2. EduSync crea el enlace de la institución y un código personal por docente, a partir
   del listado de docentes guardado en la base local.
3. El docente abre el enlace, escribe su código y llena el formulario, sin cuenta de Google.
4. El rector ve en EduSync quién respondió y quién falta.
5. EduSync trae las respuestas a su base local, sin archivos de por medio.
6. **Evaluación docente** las lee de la base local y las registra en Humano en línea.

## 3. Formato de los datos (contrato que se debe conservar)

El proceso de Humano en línea se construye primero sobre este formato. Si la lectura del
Excel queda separada de los pasos en el portal, después solo cambia el origen de los datos.

| Hoja | Columnas | Filas por docente |
|---|---|---|
| `Docentes` | Documento, Docente, Académica (%), Administrativa (%), Comunitaria (%), Fecha de envío | 1 |
| `Evidencias` | Documento, N.º, Evidencia, Tipo, Competencias que soporta | Una por evidencia distinta |
| `Competencias` | Documento, Área, Competencia, Contribución, Criterios de evaluación, Evidencias | 11 |
| `Historial` | Documento, Fecha de envío, Copia completa del envío (JSON) | Una por envío |

`Documento` relaciona las hojas. Las evidencias se numeran `E1`, `E2`… por docente, y
`Competencias` las cita separadas por comas (`E1, E3`).

**Reglas que la página y el servidor deben validar**

- Los porcentajes de las tres áreas son enteros mayores que 0 y suman 70.
- Son 8 competencias funcionales y 3 comportamentales distintas:

  | Área | Competencias |
  |---|---|
  | Académica | Dominio curricular; Planeación y organización; Pedagógica y didáctica; Evaluación del aprendizaje |
  | Administrativa | Uso de recursos; Seguimiento de procesos |
  | Comunitaria | Comunicación institucional; Comunidad y entorno |
  | Comportamental (elegir 3) | Liderazgo; Comunicación y relaciones interpersonales; Trabajo en equipo; Negociación y mediación; Compromiso social e institucional; Iniciativa; Orientación al logro |

- Las comportamentales no llevan criterios de evaluación.
- Cada competencia tiene de 1 a 5 evidencias, de tipo `Documental` o `Testimonial`.
- Dos evidencias son la misma si solo cambian tildes, mayúsculas o puntuación.
- Máximo de caracteres: contribución 400 (comportamental 300), criterios 250,
  evidencia 100, nombre 60. El documento tiene de 6 a 10 dígitos.
- Un nuevo envío reemplaza al anterior, que se conserva en el historial. La numeración
  de las evidencias puede cambiar.

## 4. Base de datos (propuesta)

Ya existen `public.instituciones` y `public.perfiles` (con `institucion_id`), creadas en
`supabase/01_login_seguro.sql`. Faltaría:

| Tabla | Contenido |
|---|---|
| `convocatorias` | Institución, año, identificador del enlace, fecha de cierre y estado |
| `docentes_convocatoria` | Convocatoria, docente y huella (hash) de su código personal |
| `respuestas` | Porcentajes, competencias y evidencias del envío vigente, y su fecha |
| `respuestas_historial` | Copia de cada envío |

- Asociar cada cuenta de EduSync a su institución. Es la base para separar los colegios.
- Mantener el modelo actual: tablas con RLS y sin permisos directos; el acceso solo se da
  mediante funciones que validan los permisos en el servidor.
- El rector accede con su sesión, únicamente a los datos de su institución.
- El docente solo puede enviar su formulario con un código válido y vigente. Hay que
  limitar los intentos fallidos y no permitir consultar datos de otros docentes.

## 5. Página web y alojamiento

- Página estática (HTML y JavaScript), sin servidor propio. Se reutilizan el diseño y las
  validaciones del formulario actual.
- Puede alojarse en un servicio de páginas estáticas, como Cloudflare Pages o Netlify.
  Revisar las condiciones de su plan gratuito al contratarlo.
- Usar un dominio propio desde el inicio: da confianza a los docentes y los enlaces
  siguen sirviendo si se cambia de proveedor.
- La página solo lleva la URL y la llave **pública** de Supabase. Nunca `SUPABASE_DB_URL`
  ni la llave secreta.

## 6. Datos personales

- Pedir solo lo necesario y mostrar la autorización de tratamiento de datos (Ley 1581 de
  2012). Revisar el texto con alguien que conozca la norma.
- Definir cuánto tiempo permanecen las respuestas en la nube y borrarlas después de
  traerlas a EduSync.
- No subir al repositorio respuestas, nombres ni documentos reales: es público.

## 7. Orden de trabajo

- [ ] 0. Registrar un docente en Humano en línea con el Excel actual (**primero**).
- [ ] 1. SQL de convocatorias, códigos y respuestas, con pruebas de separación entre instituciones.
- [ ] 2. EduSync: crear el enlace y los códigos, ver el avance y traer las respuestas.
- [ ] 3. Página web, probada en local.
- [ ] 4. Alojamiento y dominio; guardar la dirección en EduSync.
- [ ] 5. Cambiar el origen de datos de **Evaluación docente**: de Excel a la base local.

## 8. Por decidir

- Proveedor de alojamiento y dominio.
- Cómo se entrega el código a cada docente (impreso, correo o WhatsApp).
- Si el docente puede corregir después de enviar y hasta qué fecha.
- Plan de Supabase: el gratuito puede pausar proyectos sin actividad.
