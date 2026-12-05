import discord
from discord.ext import commands
from discord import app_commands
from typing import Optional
import json, os

# ── CONFIG ────────────────────────────────────────────────────────────────────
TOKEN    = os.environ.get("TOKEN", "TON_TOKEN_ICI")
GUILD_ID = int(os.environ.get("GUILD_ID", "0"))   # ID de ton serveur Discord
OWNER_ID = int(os.environ.get("OWNER_ID", "0"))   # Ton ID Discord perso

# Fichier de config persistant (Railway garde le volume)
CONFIG_FILE = "config.json"

def load_cfg() -> dict:
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return json.load(f)
    return {}

def save_cfg(cfg: dict):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)

# ── BOT ───────────────────────────────────────────────────────────────────────
intents = discord.Intents.all()
bot     = commands.Bot(command_prefix="!", intents=intents)
tree    = bot.tree

# ── EVENTS ────────────────────────────────────────────────────────────────────

@bot.event
async def on_ready():
    if GUILD_ID:
        guild = discord.Object(id=GUILD_ID)
        tree.copy_global_to(guild=guild)
        await tree.sync(guild=guild)   # sync instantané sur ton serveur uniquement
    else:
        await tree.sync()              # sync global (peut prendre ~1h)
    print(f"[LCF] {bot.user} en ligne — commandes sync OK")

def is_owner(interaction: discord.Interaction) -> bool:
    return interaction.user.id == OWNER_ID

@bot.event
async def on_member_join(member: discord.Member):
    cfg = load_cfg()
    gid = str(member.guild.id)

    # ── Auto-role ─────────────────────────────────────────────────────────────
    autorole_id = cfg.get(gid, {}).get("autorole")
    if autorole_id:
        role = member.guild.get_role(int(autorole_id))
        if role:
            try:
                await member.add_roles(role, reason="Auto-role LCF")
            except discord.Forbidden:
                pass

    # ── Message de bienvenue ──────────────────────────────────────────────────
    welcome_id = cfg.get(gid, {}).get("welcome_channel")
    if welcome_id:
        ch = member.guild.get_channel(int(welcome_id))
        if ch:
            e = discord.Embed(
                title="Bienvenue !",
                description=f"Yo {member.mention} ! Bienvenue sur **{member.guild.name}** 🏴",
                color=0x5865f2
            )
            e.set_thumbnail(url=member.display_avatar.url)
            e.set_footer(text=f"Membre #{member.guild.member_count}")
            await ch.send(embed=e)

# ── VIEWS PERSISTANTS (Ticket) ────────────────────────────────────────────────

class TicketButton(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="📩  Ouvrir un ticket",
        style=discord.ButtonStyle.primary,
        custom_id="lcf:open_ticket"
    )
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg     = load_cfg()
        gid     = str(interaction.guild_id)
        cat_id  = cfg.get(gid, {}).get("ticket_category")
        staff_id = cfg.get(gid, {}).get("ticket_staff_role")

        # Vérifie si un ticket existe déjà pour ce user
        existing = discord.utils.get(
            interaction.guild.text_channels,
            name=f"ticket-{interaction.user.name.lower().replace(' ', '-')}"
        )
        if existing:
            await interaction.response.send_message(
                f"Tu as déjà un ticket ouvert : {existing.mention}", ephemeral=True
            )
            return

        # Permissions du salon ticket
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user:               discord.PermissionOverwrite(view_channel=True, send_messages=True),
        }
        if staff_id:
            staff_role = interaction.guild.get_role(int(staff_id))
            if staff_role:
                overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True)

        category = None
        if cat_id:
            category = interaction.guild.get_channel(int(cat_id))

        ticket_ch = await interaction.guild.create_text_channel(
            name=f"ticket-{interaction.user.name.lower().replace(' ', '-')}",
            category=category,
            overwrites=overwrites,
            topic=f"Ticket de {interaction.user} | ID: {interaction.user.id}"
        )

        e = discord.Embed(
            title="📩  Ticket ouvert",
            description=(
                f"Bonjour {interaction.user.mention} !\n\n"
                "Explique ton problème ou ta demande, le staff va te répondre.\n\n"
                "Clique sur **Fermer** quand c'est réglé."
            ),
            color=0x5865f2
        )
        await ticket_ch.send(
            content=interaction.user.mention,
            embed=e,
            view=TicketCloseView()
        )
        await interaction.response.send_message(
            f"Ticket créé : {ticket_ch.mention}", ephemeral=True
        )


class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="🔒  Fermer le ticket",
        style=discord.ButtonStyle.danger,
        custom_id="lcf:close_ticket"
    )
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg      = load_cfg()
        gid      = str(interaction.guild_id)
        staff_id = cfg.get(gid, {}).get("ticket_staff_role")

        # Seul le staff ou le proprio du ticket peut fermer
        is_staff = False
        if staff_id:
            staff_role = interaction.guild.get_role(int(staff_id))
            if staff_role and staff_role in interaction.user.roles:
                is_staff = True

        channel_owner_id = interaction.channel.topic.split("ID: ")[-1] if interaction.channel.topic else None
        is_owner = channel_owner_id and str(interaction.user.id) == channel_owner_id

        if not is_staff and not is_owner and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("T'as pas les droits pour fermer ce ticket.", ephemeral=True)
            return

        e = discord.Embed(
            title="🔒  Ticket fermé",
            description=f"Fermé par {interaction.user.mention}. Suppression dans 5 secondes.",
            color=0xed4245
        )
        await interaction.response.send_message(embed=e)
        await discord.utils.sleep_until(
            discord.utils.utcnow().replace(second=discord.utils.utcnow().second + 5)
        )
        import asyncio
        await asyncio.sleep(5)
        try:
            await interaction.channel.delete(reason=f"Ticket fermé par {interaction.user}")
        except Exception:
            pass


# ── SLASH COMMANDS : SETUP ────────────────────────────────────────────────────

@tree.command(name="setup_autorole", description="Définir le rôle donné automatiquement à chaque nouveau membre")
@app_commands.describe(role="Rôle à donner automatiquement")
@app_commands.default_permissions(administrator=True)
async def setup_autorole(interaction: discord.Interaction, role: discord.Role):
    if OWNER_ID and interaction.user.id != OWNER_ID:
        await interaction.response.send_message("T'as pas accès.", ephemeral=True); return
    cfg = load_cfg()
    gid = str(interaction.guild_id)
    cfg.setdefault(gid, {})["autorole"] = role.id
    save_cfg(cfg)

    e = discord.Embed(
        title="✅  Auto-role configuré",
        description=f"Chaque nouveau membre recevra automatiquement {role.mention}",
        color=0x57f287
    )
    await interaction.response.send_message(embed=e, ephemeral=True)


@tree.command(name="setup_welcome", description="Définir le salon de bienvenue")
@app_commands.describe(salon="Salon où envoyer les messages de bienvenue")
@app_commands.default_permissions(administrator=True)
async def setup_welcome(interaction: discord.Interaction, salon: discord.TextChannel):
    if OWNER_ID and interaction.user.id != OWNER_ID:
        await interaction.response.send_message("T'as pas accès.", ephemeral=True); return
    cfg = load_cfg()
    gid = str(interaction.guild_id)
    cfg.setdefault(gid, {})["welcome_channel"] = salon.id
    save_cfg(cfg)

    e = discord.Embed(
        title="✅  Salon bienvenue configuré",
        description=f"Les messages de bienvenue iront dans {salon.mention}",
        color=0x57f287
    )
    await interaction.response.send_message(embed=e, ephemeral=True)


@tree.command(name="setup_ticket", description="Envoyer le panel ticket dans ce salon")
@app_commands.describe(
    categorie="Catégorie où créer les tickets (optionnel)",
    role_staff="Rôle qui peut voir tous les tickets"
)
@app_commands.default_permissions(administrator=True)
async def setup_ticket(
    interaction: discord.Interaction,
    role_staff: discord.Role,
    categorie: Optional[discord.CategoryChannel] = None
):
    if OWNER_ID and interaction.user.id != OWNER_ID:
        await interaction.response.send_message("T'as pas accès.", ephemeral=True); return
    cfg = load_cfg()
    gid = str(interaction.guild_id)
    cfg.setdefault(gid, {})["ticket_staff_role"] = role_staff.id
    if categorie:
        cfg[gid]["ticket_category"] = categorie.id
    save_cfg(cfg)

    e = discord.Embed(
        title="📩  Système de tickets",
        description=(
            "Clique sur le bouton ci-dessous pour ouvrir un ticket.\n"
            "Le staff te répondra dès que possible."
        ),
        color=0x5865f2
    )
    e.set_footer(text="Low Cortisol Faction")

    await interaction.channel.send(embed=e, view=TicketButton())
    await interaction.response.send_message("✅ Panel ticket envoyé !", ephemeral=True)


@tree.command(name="setup_info", description="Voir la config actuelle du bot")
@app_commands.default_permissions(administrator=True)
async def setup_info(interaction: discord.Interaction):
    if OWNER_ID and interaction.user.id != OWNER_ID:
        await interaction.response.send_message("T'as pas accès.", ephemeral=True); return
    cfg  = load_cfg()
    gid  = str(interaction.guild_id)
    gcfg = cfg.get(gid, {})

    autorole_id  = gcfg.get("autorole")
    welcome_id   = gcfg.get("welcome_channel")
    staff_id     = gcfg.get("ticket_staff_role")
    cat_id       = gcfg.get("ticket_category")

    autorole  = interaction.guild.get_role(int(autorole_id)).mention   if autorole_id else "`non configuré`"
    welcome   = interaction.guild.get_channel(int(welcome_id)).mention if welcome_id  else "`non configuré`"
    staff     = interaction.guild.get_role(int(staff_id)).mention      if staff_id    else "`non configuré`"
    cat       = interaction.guild.get_channel(int(cat_id)).name        if cat_id      else "`aucune`"

    e = discord.Embed(title="⚙️  Config actuelle", color=0x2b2d31)
    e.add_field(name="Auto-role",           value=autorole,      inline=False)
    e.add_field(name="Salon bienvenue",     value=welcome,       inline=False)
    e.add_field(name="Role staff tickets",  value=staff,         inline=False)
    e.add_field(name="Catégorie tickets",   value=f"`{cat}`",    inline=False)
    await interaction.response.send_message(embed=e, ephemeral=True)


# ── PERSISTANCE DES VIEWS AU REDÉMARRAGE ─────────────────────────────────────
@bot.event
async def setup_hook():
    bot.add_view(TicketButton())
    bot.add_view(TicketCloseView())

bot.run(TOKEN)
