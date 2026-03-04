import os
import discord
from discord.ext import commands
from discord import app_commands
from dotenv import load_dotenv
import asyncio
from datetime import datetime, timedelta, timezone
import dateparser
import uuid
import json
from pathlib import Path

# persistence
REMINDERS_FILE = Path("reminders.json")
scheduled_tasks: dict[str, asyncio.Task] = {}

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")
ALUMNOS_ID = int(os.getenv("ALUMNOS_ID", "1478753334079783157"))

intents = discord.Intents.all()

bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    if GUILD_ID:
        try:
            guild = discord.Object(id=int(GUILD_ID))
            bot.tree.copy_global_to(guild=guild)
            await bot.tree.sync(guild=guild)
            print(f"Synced commands to guild {GUILD_ID}")
        except Exception as e:
            print("Failed guild sync:", e)
    else:
        try:
            await bot.tree.sync()
            print("Synced global commands")
        except Exception as e:
            print("Failed global sync:", e)
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    # load and schedule reminders (use UTC-aware comparisons)
    reminders = load_reminders()
    now_utc = datetime.now(timezone.utc)
    for r in reminders:
        try:
            send_time = datetime.fromisoformat(r.get("reminder_iso"))
            if send_time.tzinfo is None:
                send_time = send_time.replace(tzinfo=timezone.utc)
            else:
                send_time = send_time.astimezone(timezone.utc)

            if send_time > now_utc:
                schedule_reminder(r)
            else:
                # past reminders: ignore (they will be cleaned when triggered or can be removed)
                pass
        except Exception:
            continue


@bot.tree.command(name="crear_rol")
@app_commands.describe(nombre="Nombre del rol", color="Color en hex (p.ej. #FF0000 o FF0000)", separado="¿Separar en la lista de miembros?")
async def crear_rol(interaction: discord.Interaction, nombre: str, color: str, separado: bool = True):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("Necesitas el permiso Manage Roles.", ephemeral=True)
        return

    if not interaction.guild.me.guild_permissions.manage_roles:
        await interaction.response.send_message("No tengo el permiso Manage Roles.", ephemeral=True)
        return

    hex_clean = color.lstrip("#")
    if len(hex_clean) not in (3, 6):
        await interaction.response.send_message("Color hex inválido. Usa #RRGGBB o RRGGBB.", ephemeral=True)
        return

    try:
        if len(hex_clean) == 3:
            hex_clean = ''.join([c*2 for c in hex_clean])
        color_int = int(hex_clean, 16)
        role_color = discord.Color(value=color_int)
    except ValueError:
        await interaction.response.send_message(
            f"Color hex inválido: '{color}'. Usa solo dígitos 0-9 y letras A-F (p.ej. #FF0000 o FF0000).",
            ephemeral=True,
        )
        return
    except Exception as e:
        await interaction.response.send_message(
            f"Error inesperado al parsear el color hex: {e}",
            ephemeral=True,
        )
        return

    try:
        role = await interaction.guild.create_role(name=nombre, color=role_color, hoist=separado)

        # Intentar posicionar el nuevo rol por encima del rol "Alumnos"
        alumnos = interaction.guild.get_role(ALUMNOS_ID)
        if alumnos:
            bot_top_pos = interaction.guild.me.top_role.position
            # Intentar ponerlo justo por encima de alumnos, pero no por encima del top role del bot
            desired_pos = min(alumnos.position + 1, bot_top_pos - 1)
            if desired_pos < 0:
                desired_pos = 0

            try:
                await role.edit(position=desired_pos)
                # Refrescar posición del rol
                new_role = interaction.guild.get_role(role.id)
                if new_role and new_role.position > alumnos.position:
                    await interaction.response.send_message(f"Rol creado: {role.mention} y posicionado sobre `Alumnos`.", ephemeral=False)
                else:
                    await interaction.response.send_message(f"Rol creado: {role.mention}. No pude colocarlo por encima de `Alumnos`; lo posicioné lo más alto posible.", ephemeral=False)
            except discord.Forbidden:
                await interaction.response.send_message(f"Rol creado: {role.mention}. No pude cambiar su posición por falta de permisos.", ephemeral=False)
            except Exception as e:
                await interaction.response.send_message(f"Rol creado: {role.mention}. Error al posicionar: {e}", ephemeral=False)
        else:
            await interaction.response.send_message(f"Rol creado: {role.mention}", ephemeral=False)
    except discord.Forbidden:
        await interaction.response.send_message("No puedo crear el rol: falta permiso o mi rol está por debajo.", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"Error creando el rol: {e}", ephemeral=True)


async def _send_reminder_at(send_time: datetime, channel: discord.TextChannel, author: discord.Member, mensaje: str, target_date: datetime):
    now = datetime.now()
    delay = (send_time - now).total_seconds()
    if delay > 0:
        await asyncio.sleep(delay)
    try:
        await channel.send(f"⏰ Recordatorio de {author.mention}: **{mensaje}**\nFecha objetivo: {target_date.isoformat()}")
    except Exception:
        # ignore send errors for now
        pass


def load_reminders():
    if not REMINDERS_FILE.exists():
        return []
    try:
        with REMINDERS_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_reminders(reminders):
    try:
        with REMINDERS_FILE.open("w", encoding="utf-8") as f:
            json.dump(reminders, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


async def _send_and_remove(reminder):
    # helper to wait until reminder time, send it, then remove from storage (UTC-aware)
    try:
        send_time = datetime.fromisoformat(reminder.get("reminder_iso"))
    except Exception:
        return

    # normalize to UTC-aware
    if send_time.tzinfo is None:
        send_time = send_time.replace(tzinfo=timezone.utc)
    else:
        send_time = send_time.astimezone(timezone.utc)

    now = datetime.now(timezone.utc)
    delay = (send_time - now).total_seconds()
    if delay > 0:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            # task was cancelled before sending
            return

    try:
        guild = bot.get_guild(reminder.get("guild_id"))
        if not guild:
            return
        channel = guild.get_channel(reminder.get("channel_id"))
        author = guild.get_member(reminder.get("author_id"))
        if channel:
            await channel.send(f"⏰ Recordatorio de {author.mention if author else 'usuario'}: **{reminder.get('message')}**\nFecha objetivo: {reminder.get('target_iso')}")
    except Exception:
        pass

    # remove from file and cleanup
    reminders = load_reminders()
    reminders = [r for r in reminders if r.get("id") != reminder.get("id")]
    save_reminders(reminders)
    scheduled_tasks.pop(reminder.get("id"), None)


def schedule_reminder(reminder):
    # schedule background task if time is in future
    send_time = datetime.fromisoformat(reminder["reminder_iso"])
    # normalize to UTC-aware
    if send_time.tzinfo is None:
        send_time = send_time.replace(tzinfo=timezone.utc)
    else:
        send_time = send_time.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if send_time <= now:
        return None
    task = asyncio.create_task(_send_and_remove(reminder))
    return task


@bot.tree.command(name="recordar")
@app_commands.describe(fecha="Fecha objetivo (cualquier formato)", mensaje="Mensaje del recordatorio", canal="Canal donde enviar (opcional)")
async def recordar(interaction: discord.Interaction, fecha: str, mensaje: str, canal: discord.TextChannel = None):
    if canal is None:
        canal = interaction.channel

    # Intentar parsear la fecha en formato libre
    parsed = dateparser.parse(
        fecha,
        settings={
            "PREFER_DATES_FROM": "future",
            "RETURN_AS_TIMEZONE_AWARE": True,
            "DATE_ORDER": "DMY",
        },
    )
    if not parsed:
        await interaction.response.send_message("No he podido entender la fecha. Usa un formato distinto.", ephemeral=True)
        return

    # Si parse devuelve aware datetime, ok; si es naive, asumir zona local
    if parsed.tzinfo is None:
        local_tz = datetime.now().astimezone().tzinfo
        parsed = parsed.replace(tzinfo=local_tz)

    # Si el parse no incluye hora (medianoche) y el usuario no indicó hora, asignar 09:00
    lower = fecha.lower()
    has_time_hint = (":" in fecha) or ("am" in lower) or ("pm" in lower) or ("h" in lower)
    if parsed.hour == 0 and parsed.minute == 0 and not has_time_hint:
        parsed = parsed.replace(hour=9, minute=0, second=0, microsecond=0)

    # convertir a UTC y calcular momento del recordatorio: un día antes (UTC)
    parsed_utc = parsed.astimezone(timezone.utc)
    reminder_time_utc = parsed_utc - timedelta(days=1)
    now_utc = datetime.now(timezone.utc)
    if reminder_time_utc <= now_utc:
        await interaction.response.send_message("La fecha/tiempo resultante para el recordatorio ya pasó. Elige una fecha futura.", ephemeral=True)
        return

    # persistir recordatorio
    reminder_id = str(uuid.uuid4())
    reminder = {
        "id": reminder_id,
        "guild_id": interaction.guild.id if interaction.guild else None,
        "channel_id": canal.id if canal else None,
        "author_id": interaction.user.id,
        "message": mensaje,
        "target_iso": parsed_utc.isoformat(),
        "reminder_iso": reminder_time_utc.isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    reminders = load_reminders()
    reminders.append(reminder)
    save_reminders(reminders)

    # schedule in background
    schedule_reminder(reminder)

    # mostrar fecha objetivo y momento del recordatorio en zona local para evitar confusiones
    try:
        reminder_local = (parsed - timedelta(days=1))
        target_local = parsed
        reminder_local_str = reminder_local.isoformat()
        target_local_str = target_local.isoformat()
    except Exception:
        reminder_local_str = reminder_time_utc.isoformat()
        target_local_str = parsed_utc.isoformat()

    await interaction.response.send_message(
        f"Recordatorio programado (id: {reminder_id}) para el {target_local_str} (objetivo).\nSe avisará el {reminder_local_str} en {canal.mention}.",
        ephemeral=False,
    )


@bot.tree.command(name="recordatorios")
@app_commands.describe(usuario="Usuario opcional para listar (solo admins pueden ver otros)")
async def recordatorios(interaction: discord.Interaction, usuario: discord.Member = None):
    # list reminders for the user (or all for admins)
    reminders = load_reminders()
    if usuario and not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Solo administradores pueden listar recordatorios de otros.", ephemeral=True)
        return

    # Filter reminders by user or show all if admin
    if usuario:
        user_reminders = [r for r in reminders if r.get("author_id") == usuario.id]
    else:
        user_reminders = [r for r in reminders if r.get("author_id") == interaction.user.id]

    # Build lines list
    lines = []
    for r in user_reminders:
        lines.append(f"ID: {r.get('id')} — En: {r.get('reminder_iso')} — Mensaje: {r.get('message')}")

    # Paginate to respect Discord's 2000-character message limit
    pages = []
    current_page = ""
    max_len = 1900  # keep some buffer below the hard 2000-char limit
    for line in lines:
        # +1 for the newline that will be added when joining
        if current_page and len(current_page) + 1 + len(line) > max_len:
            pages.append(current_page)
            current_page = line
        else:
            current_page = line if not current_page else current_page + "\n" + line
    if current_page:
        pages.append(current_page)

    # Send first page as the initial interaction response
    if pages:
        await interaction.response.send_message(pages[0], ephemeral=True)
        # Send remaining pages as followup messages
        for page in pages[1:]:
            await interaction.followup.send(page, ephemeral=True)
    else:
        await interaction.response.send_message("No hay recordatorios.", ephemeral=True)


@bot.tree.command(name="cancelar_recordatorio")
@app_commands.describe(id="ID del recordatorio a cancelar")
async def cancelar_recordatorio(interaction: discord.Interaction, id: str):
    reminders = load_reminders()
    found = None
    for r in reminders:
        if r.get("id") == id:
            found = r
            break
    if not found:
        await interaction.response.send_message("No encontré ese recordatorio.", ephemeral=True)
        return

    # only author or admin can cancel
    if found.get("author_id") != interaction.user.id and not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("No tienes permiso para cancelar ese recordatorio.", ephemeral=True)
        return

    # cancel scheduled task if exists
    task = scheduled_tasks.pop(id, None)
    if task and not task.done():
        task.cancel()

    reminders = [r for r in reminders if r.get("id") != id]
    save_reminders(reminders)
    await interaction.response.send_message(f"Recordatorio {id} cancelado.", ephemeral=False)


@bot.tree.command(name="añadir_rol")
@app_commands.describe(usuario="Usuario a quien asignar el rol", rol="Rol a asignar")
async def añadir_rol(interaction: discord.Interaction, usuario: discord.Member, rol: discord.Role):
    if not interaction.user.guild_permissions.manage_roles:
        await interaction.response.send_message("Necesitas el permiso Manage Roles.", ephemeral=True)
        return

    if not interaction.guild.me.guild_permissions.manage_roles:
        await interaction.response.send_message("No tengo el permiso Manage Roles.", ephemeral=True)
        return

    bot_top_role = interaction.guild.me.top_role
    if rol >= bot_top_role:
        await interaction.response.send_message("No puedo asignar ese rol porque está al mismo nivel o por encima de mi rol.", ephemeral=True)
        return

    try:
        await usuario.add_roles(rol, reason=f"Asignado por {interaction.user}")
        await interaction.response.send_message(f"Rol {rol.name} añadido a {usuario.mention}.", ephemeral=False)
    except discord.Forbidden:
        await interaction.response.send_message("No puedo asignar el rol: permiso denegado.", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"Error asignando el rol: {e}", ephemeral=True)


if __name__ == "__main__":
    if not TOKEN:
        print("Pon tu token en la variable de entorno DISCORD_TOKEN o en .env")
    else:
        bot.run(TOKEN)
