import discord
from discord.ext import commands, tasks
import asyncio
import logging
import time

SERVER_ID = 1369681574294982716
VOICE_CHANNEL_ID = 1403742511419232287
INVC_ROLE_ID = 1373322611114901737
TEXT_CHANNEL_ID = None  # set to a text channel ID if you want messages purged when bot connects

class PersistentMusicBot(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.target_server_id = SERVER_ID
        self.target_channel_id = VOICE_CHANNEL_ID
        self.invc_role_id = INVC_ROLE_ID
        self.text_channel_id = TEXT_CHANNEL_ID
        self.auto_join_enabled = True
        self.connection_attempts = {}
        self.max_retries = 3
        self.last_connection_time = {}
        self.is_connecting = False
        self.purge_limit = 50
        self.disconnect_after_cleanup = True
        self.disconnect_delay = 5
        self.whitelist_bot_ids = { }  # add bot IDs you don't want removed from VC (leave empty to only keep this bot)
        self.connection_check.start()

    def cog_unload(self):
        self.connection_check.cancel()

    @tasks.loop(seconds=300)
    async def connection_check(self):
        if not self.auto_join_enabled or self.is_connecting:
            return
        try:
            guild = self.bot.get_guild(self.target_server_id)
            if not guild:
                return
            channel = guild.get_channel(self.target_channel_id)
            if not channel:
                return
            voice_client = guild.voice_client
            if not voice_client or not voice_client.is_connected():
                await self.connect_to_channel(channel)
            elif voice_client.channel and voice_client.channel.id != self.target_channel_id:
                try:
                    await voice_client.move_to(channel)
                    await self.mute_bot(guild)
                except Exception as e:
                    logging.error(f"Failed to move to channel: {e}")
            else:
                await self.mute_bot(guild)
        except Exception as e:
            logging.error(f"Error in connection_check: {e}")

    @connection_check.before_loop
    async def before_connection_check(self):
        await self.bot.wait_until_ready()
        await asyncio.sleep(30)

    async def connect_to_channel(self, channel):
        if self.is_connecting:
            return None
        self.is_connecting = True
        guild = channel.guild
        guild_id = guild.id
        current_time = time.time()
        last_time = self.last_connection_time.get(guild_id, 0)
        if current_time - last_time < 60:
            self.is_connecting = False
            return None
        self.last_connection_time[guild_id] = current_time
        if guild_id not in self.connection_attempts:
            self.connection_attempts[guild_id] = 0
        elif self.connection_attempts[guild_id] >= self.max_retries:
            await asyncio.sleep(120)
            self.connection_attempts[guild_id] = 0
        try:
            if guild.voice_client:
                if guild.voice_client.is_connected() and guild.voice_client.channel.id == channel.id:
                    await self.mute_bot(guild)
                    self.is_connecting = False
                    return guild.voice_client
                try:
                    await guild.voice_client.disconnect(force=True)
                    await asyncio.sleep(2)
                except Exception:
                    pass
            logging.info(f"Connecting to voice channel: {channel.name}")
            voice_client = await channel.connect(timeout=30.0, self_deaf=False, self_mute=True)
            await asyncio.sleep(2)
            await self.mute_bot(guild)
            self.connection_attempts[guild_id] = 0
            logging.info(f"Successfully connected to: {channel.name}")
            await self.post_connect_cleanup(guild, voice_client)
            self.is_connecting = False
            return voice_client
        except discord.ClientException as e:
            self.connection_attempts[guild_id] += 1
            if "Already connected" in str(e) and guild.voice_client:
                if guild.voice_client.channel.id == channel.id:
                    await self.mute_bot(guild)
                    self.connection_attempts[guild_id] = 0
                    self.is_connecting = False
                    return guild.voice_client
            logging.error(f"Discord ClientException: {e}")
        except asyncio.TimeoutError:
            self.connection_attempts[guild_id] += 1
            logging.error(f"Connection timeout for guild {guild_id}")
        except discord.errors.ConnectionClosed as e:
            self.connection_attempts[guild_id] += 1
            logging.error(f"Connection closed with code {getattr(e,'code',None)}: {e}")
            if getattr(e, "code", None) == 4006:
                await asyncio.sleep(30)
        except Exception as e:
            self.connection_attempts[guild_id] += 1
            logging.error(f"Unexpected error connecting to voice: {e}")
        finally:
            self.is_connecting = False
        return None

    async def post_connect_cleanup(self, guild, voice_client):
        try:
            await self.cleanup_text_channel(guild)
            await self.remove_bots_from_vc(voice_client.channel)
            if self.disconnect_after_cleanup:
                await asyncio.sleep(self.disconnect_delay)
                if guild.voice_client:
                    try:
                        await guild.voice_client.disconnect(force=True)
                    except Exception as e:
                        logging.warning(f"Failed to disconnect after cleanup: {e}")
        except Exception as e:
            logging.error(f"Error in post_connect_cleanup: {e}")

    async def cleanup_text_channel(self, guild):
        if not self.text_channel_id:
            return
        channel = guild.get_channel(self.text_channel_id)
        if not channel or not isinstance(channel, discord.TextChannel):
            return
        try:
            await channel.purge(limit=self.purge_limit)
        except Exception as e:
            logging.warning(f"Failed to purge messages: {e}")

    async def remove_bots_from_vc(self, vc_channel):
        if not vc_channel:
            return
        try:
            for m in list(vc_channel.members):
                if m.bot and m.id != getattr(self.bot.user, "id", None) and m.id not in self.whitelist_bot_ids:
                    try:
                        await m.move_to(None)
                    except Exception as e:
                        logging.warning(f"Failed to remove bot {m}: {e}")
        except Exception as e:
            logging.error(f"Error removing bots from VC: {e}")

    async def mute_bot(self, guild):
        try:
            bot_member = guild.get_member(self.bot.user.id)
            if not bot_member:
                bot_member = guild.me
            if bot_member and bot_member.voice and not bot_member.voice.mute:
                await bot_member.edit(mute=True, deafen=False)
        except Exception as e:
            logging.debug(f"mute_bot error: {e}")

    @commands.Cog.listener()
    async def on_ready(self):
        logging.info("Bot is ready")
        await asyncio.sleep(15)
        guild = self.bot.get_guild(self.target_server_id)
        if guild:
            channel = guild.get_channel(self.target_channel_id)
            if channel and not guild.voice_client:
                logging.info(f"Initial connection to {channel.name}")
                await self.connect_to_channel(channel)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        if member.id == getattr(self.bot.user, "id", None):
            if after.channel is None and before.channel is not None:
                logging.info("Bot disconnected from voice")
                if self.auto_join_enabled and not self.is_connecting:
                    await asyncio.sleep(10)
                    guild = self.bot.get_guild(self.target_server_id)
                    if guild and not guild.voice_client:
                        channel = guild.get_channel(self.target_channel_id)
                        if channel:
                            await self.connect_to_channel(channel)
            return
        if member.bot:
            return
        guild = member.guild
        invc_role = guild.get_role(self.invc_role_id)
        if not invc_role:
            return
        if after.channel is not None and before.channel is None:
            try:
                await member.add_roles(invc_role, reason="Joined voice channel")
            except Exception as e:
                logging.debug(f"Failed to add role: {e}")
        elif after.channel is None and before.channel is not None:
            try:
                await member.remove_roles(invc_role, reason="Left voice channel")
            except Exception as e:
                logging.debug(f"Failed to remove role: {e}")

async def setup(bot: commands.Bot):
    await bot.add_cog(PersistentMusicBot(bot))
    