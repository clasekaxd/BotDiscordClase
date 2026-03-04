# Bot Discord — Manipulación de roles y recordatorios

Pequeño bot en Python con comandos slash para:
- crear roles con color y hoist (separados en la lista),
- asignar roles a usuarios,
- programar recordatorios que se envían un día antes (persistencia en JSON).

**Requisitos**
- Python 3.10+

**Instalación**
1. Crea un entorno virtual e instala dependencias:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Copia `.env.example` a `.env` y ajusta las variables:

```text
DISCORD_TOKEN=tu_token_aqui
# GUILD_ID=123456789012345678  # opcional: sincroniza comandos solo en ese servidor
ALUMNOS_ID=1478753334079783157  # ID del rol "Alumnos" para posicionar nuevos roles
```

3. Ejecuta el bot:

```powershell
.\venv\Scripts\python.exe bot.py
```

**Archivos importantes**
- `bot.py`: lógica del bot y comandos.
- `requirements.txt`: dependencias.
- `.env` / `.env.example`: variables de entorno.
- `reminders.json`: persistencia de recordatorios (se crea automáticamente).

**Permisos y intents**
- El bot necesita permiso `Manage Roles` en el servidor para crear/editar/asignar roles.
- Activa en el Portal de Desarrolladores las intents privilegiadas si las usas: `Server Members Intent` y `Message Content Intent` (aunque no son necesarias para los comandos slash básicos).

**Comandos Slash**

- **`/crear_rol`**: Crear un rol
  - Parámetros: `nombre` (string), `color` (hex, p.ej. `#FF0000` o `FF0000`), `separado` (bool — hoist)
  - Comportamiento: crea el rol con el color y, si es posible, lo posiciona por encima del rol definido por `ALUMNOS_ID`.
  - Uso: `/crear_rol nombre:MiRol color:#00FF00 separado:true`

- **`/añadir_rol`**: Asignar un rol a un usuario
  - Parámetros: `usuario` (Member), `rol` (Role)
  - Uso: `/añadir_rol usuario:@Usuario rol:@MiRol`

- **`/recordar`**: Programar un recordatorio
  - Parámetros: `fecha` (string), `mensaje` (string), `canal` (opcional, TextChannel)
  - Fecha: acepta formatos de lenguaje natural gracias a `dateparser` (ej.: `2026-03-10 18:00`, `mañana 14:00`, `next monday 9am`, `25 diciembre`).
  - Si no indicas hora, se usará por defecto `09:00` (hora local).
  - El recordatorio se enviará exactamente 1 día antes de la fecha objetivo (misma hora).
  - El recordatorio se guarda en `reminders.json` y se programa en background.
  - Respuesta: devuelve un `id` del recordatorio.
  - Uso: `/recordar fecha:"2026-03-10 18:00" mensaje:"Enviar informe" canal:#general`

- **`/recordatorios`**: Listar recordatorios
  - Parámetros: `usuario` (opcional). Si no se indica, lista los del autor.
  - Sólo administradores pueden listar recordatorios de otros usuarios.
  - Uso: `/recordatorios` o `/recordatorios usuario:@OtroUsuario`

- **`/cancelar_recordatorio`**: Cancelar un recordatorio
  - Parámetros: `id` (string) — el id devuelto al crear el recordatorio.
  - Solo el autor o un administrador pueden cancelar.
  - Uso: `/cancelar_recordatorio id:abcd-ef01-...`

**Persistencia y comportamiento**
- Los recordatorios se guardan en `reminders.json` para sobrevivir reinicios.
- Al arrancar, el bot carga `reminders.json` y reprograma los recordatorios futuros.
- Cuando se envía un recordatorio, la entrada se borra del JSON.
- Si el bot se reinicia y un recordatorio ya expiró, no se reenvía (se puede limpiar manualmente o añadir lógica adicional).

**Limitaciones / notas**
- Las fechas usan la zona horaria del sistema donde corre el bot; almacenan y comparan en UTC internamente.
- Los recordatorios se envían al canal indicado; si el bot no puede enviar (permisos o canal inexistente), se ignora el error.
- Actualmente la persistencia es un JSON plano; puedo migrar a una base de datos si necesitas escalabilidad o búsquedas avanzadas.

**Sugerencias adicionales**
- Si quieres que el bot confirme por DM cuando envía un recordatorio, puedo añadirlo.
- Puedo añadir una interfaz más amigable para `/recordatorios` (embeds, botones para cancelar, paginación).

Si quieres que añada alguna de las mejoras (DM al autor, cancelar con botón, migrar a DB), dime cuál y la implemento.
