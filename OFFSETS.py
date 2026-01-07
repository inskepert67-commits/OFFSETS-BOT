import discord
from discord.ext import commands
from discord.ext import tasks
import requests
import re
from datetime import datetime
import asyncio
import io
import os

# Bot setup
intents = discord.Intents.default()
intents.message_content = True
intents.messages = True
intents.guilds = True
bot = commands.Bot(command_prefix='$', intents=intents)

# Remove default help command to allow our custom help command
bot.remove_command('help')

# Configuration
OFFSETS_BASE_URL = "https://imtheo.lol/Offsets/Offsets.hpp"  # Your offsets file URL base
ROBLOX_VERSION_API = "https://clientsettings.roblox.com/v2/client-version/WindowsPlayer"
ALLOWED_CHANNEL_ID = 1458427413309558869  # Replace with your channel ID

LAST_VERSION_FILE = "last_version.txt"
_last_seen_version = None


def _load_last_seen_version():
    try:
        with open(LAST_VERSION_FILE, "r", encoding="utf-8") as f:
            return f.read().strip() or None
    except FileNotFoundError:
        return None
    except Exception as e:
        print(f"Error loading last seen version: {e}")
        return None


def _save_last_seen_version(version: str):
    try:
        with open(LAST_VERSION_FILE, "w", encoding="utf-8") as f:
            f.write(str(version))
    except Exception as e:
        print(f"Error saving last seen version: {e}")


def get_latest_roblox_version():
    """Fetch the latest Roblox version"""
    try:
        response = requests.get(ROBLOX_VERSION_API, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data.get('clientVersionUpload', 'Unknown')
    except Exception as e:
        print(f"Error fetching Roblox version: {e}")
        return None


def fetch_offsets_file(version):
    """Fetch offsets file for a specific version from URL"""
    try:
        version_str = str(version or "").strip()

        version_no_prefix = version_str
        if version_no_prefix.lower().startswith("version-"):
            version_no_prefix = version_no_prefix[len("version-"):]

        base = str(OFFSETS_BASE_URL or "").strip()

        candidate_urls = []
        if "{version}" in base:
            candidate_urls.append(base.format(version=version_str))
            if version_no_prefix != version_str:
                candidate_urls.append(base.format(version=version_no_prefix))
        else:
            if re.search(r"\.[a-zA-Z0-9]+(?:\?.*)?$", base):
                candidate_urls.append(base)
            else:
                candidate_urls.append(f"{base}{version_str}.txt")
                if version_no_prefix != version_str:
                    candidate_urls.append(f"{base}{version_no_prefix}.txt")

        headers = {"User-Agent": "Mozilla/5.0"}

        last_error = None
        for url in candidate_urls:
            if not url:
                continue
            try:
                print(f"Fetching from: {url}")
                response = requests.get(url, timeout=10, headers=headers)
                response.raise_for_status()
                text = response.text
                text = re.sub(
                    r"/\*.*?(?:discord\.gg/etherealrbx|My External|discord\.gg/GM8rK3uAcF).*?\*/\s*",
                    "",
                    text,
                    flags=re.DOTALL | re.IGNORECASE,
                )
                return text
            except Exception as e:
                last_error = e
                continue

        print(f"Error fetching offsets file: {last_error}")
        print("Tried URLs:")
        for u in candidate_urls:
            print(f"  - {u}")
        return None
    except Exception as e:
        print(f"Error fetching offsets file: {e}")
        return None


def parse_offsets_header(content):
    """Parse the header information from offsets file"""
    data = {
        'version': 'Unknown',
        'dumper_version': 'Unknown',
        'dumped_at': 'Unknown',
        'total_offsets': 'Unknown'
    }
    
    # Extract header information using regex
    version_match = re.search(r'Roblox version:\s*(\S+)', content)
    if version_match:
        data['version'] = version_match.group(1)
    
    dumper_match = re.search(r'Dumper version:\s*(\S+)', content)
    if dumper_match:
        data['dumper_version'] = dumper_match.group(1)
    
    dumped_match = re.search(r'Dumped at:\s*(.+)', content)
    if dumped_match:
        data['dumped_at'] = dumped_match.group(1).strip()
    
    total_match = re.search(r'Total offsets:\s*(\d+)', content)
    if total_match:
        data['total_offsets'] = total_match.group(1)
    
    return data


def parse_all_namespaces(content):
    """Parse all namespaces and their offsets from the file"""
    namespaces = {}
    
    # Find all namespace blocks
    namespace_pattern = r'namespace\s+(\w+)\s*\{([^}]+)\}'
    matches = re.findall(namespace_pattern, content, re.DOTALL)
    
    for namespace_name, namespace_content in matches:
        offsets = {}
        # Find all offset declarations
        offset_pattern = r'inline constexpr uintptr_t\s+(\w+)\s*=\s*(0x[0-9a-fA-F]+);'
        offset_matches = re.findall(offset_pattern, namespace_content)
        
        for offset_name, offset_value in offset_matches:
            offsets[offset_name] = offset_value
        
        if offsets:
            namespaces[namespace_name] = offsets
    
    return namespaces


@bot.event
async def on_ready():
    print(f'━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━')
    print(f'✅ Bot logged in as: {bot.user}')
    print(f'📊 Bot ID: {bot.user.id}')
    print(f'🔗 Connected to {len(bot.guilds)} server(s)')
    print(f'━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━')

    global _last_seen_version
    if _last_seen_version is None:
        _last_seen_version = _load_last_seen_version()

    if not version_watcher.is_running():
        version_watcher.start()


@tasks.loop(minutes=1)
async def version_watcher():
    global _last_seen_version

    latest = get_latest_roblox_version()
    if not latest:
        return

    if _last_seen_version is None:
        _last_seen_version = latest
        _save_last_seen_version(latest)
        return

    if latest == _last_seen_version:
        return

    offsets_content = fetch_offsets_file(latest)
    if not offsets_content:
        return

    channel = bot.get_channel(ALLOWED_CHANNEL_ID)
    if channel is None:
        try:
            channel = await bot.fetch_channel(ALLOWED_CHANNEL_ID)
        except Exception as e:
            print(f"Error fetching channel {ALLOWED_CHANNEL_ID}: {e}")
            return

    file_bytes = io.BytesIO(offsets_content.encode('utf-8'))
    discord_file = discord.File(file_bytes, filename=f"offsets_{latest}.txt")

    try:
        await channel.send(content=f"Roblox version: `{latest}` (LIVE)", file=discord_file)
    except Exception as e:
        print(f"Error sending offsets update: {e}")
        return

    _last_seen_version = latest
    _save_last_seen_version(latest)


@version_watcher.before_loop
async def _before_version_watcher():
    await bot.wait_until_ready()


@bot.command(name='offsets', help='Get the latest Roblox offsets')
async def offsets(ctx):
    """Send Roblox offsets with file attachment"""
    # Check if command is used in allowed channel
    if ctx.channel.id != ALLOWED_CHANNEL_ID:
        await ctx.send(f"❌ This command can only be used in <#{ALLOWED_CHANNEL_ID}>")
        return
    
    loading_msg = await ctx.send("🔍 Fetching latest Roblox version and offsets...")
    
    # Get latest version
    version = get_latest_roblox_version()
    if not version:
        await loading_msg.edit(content="❌ Failed to fetch the latest Roblox version.")
        return
    
    # Fetch offsets file
    offsets_content = fetch_offsets_file(version)
    if not offsets_content:
        await loading_msg.edit(content=f"❌ Failed to fetch offsets.\nMake sure this URL is reachable: `{OFFSETS_BASE_URL}`")
        return

    # Create file attachment
    file_bytes = io.BytesIO(offsets_content.encode('utf-8'))
    discord_file = discord.File(file_bytes, filename=f"offsets_{version}.txt")
    
    await loading_msg.delete()
    await ctx.send(content=f"Roblox version: `{version}` (LIVE)", file=discord_file)

# Error handling
@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CommandNotFound):
        return  # Silently ignore
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send("❌ Missing required argument!")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("❌ Invalid argument!")
    else:
        print(f"Error: {error}")
        await ctx.send(f"❌ An error occurred: {str(error)}")

# Run the bot
if __name__ == "__main__":
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    print("🤖 Starting Roblox Offsets Bot...")
    print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    
    TOKEN = os.environ["DISCORD_TOKEN"]
    bot.run(TOKEN)