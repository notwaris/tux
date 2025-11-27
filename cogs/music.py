import discord
import asyncio
import contextlib
import io
import aiohttp
from typing import Dict, Optional
from dataclasses import dataclass
from discord.ext import commands
import yt_dlp
from discord import ui

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

try:
    discord.opus.load_opus('libopus.so.0')
except Exception:
    pass

class YTDL:
    ydl_opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "default_search": "ytsearch",
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "source_address": "0.0.0.0",
        "extract_flat": False,
        "nocheckcertificate": True,
        "ignoreerrors": False,
        "logtostderr": False,
        "cookiefile": "cookies.txt",
        "user_agent": USER_AGENT,
        "verbose": False,
        "youtube_include_dash_manifest": False
    }

    @classmethod
    def extract(cls, query: str) -> Dict:
        with yt_dlp.YoutubeDL(cls.ydl_opts) as ydl:
            return ydl.extract_info(query, download=False)

def select_audio_url(info: Dict) -> str:
    if not info:
        return ""
    if "url" in info and info.get("is_live"):
        return info["url"]
    
    formats = info.get("formats") or []
    best_url = info.get("url") or ""
    best_score = -1
    
    for f in formats:
        acodec = f.get("acodec") or ""
        if acodec == "none":  
            continue
            
        protocol = f.get("protocol") or ""
        if "m3u8" in protocol:
            continue
            
        abr = f.get("abr") or f.get("tbr") or 0
        score = float(abr)
        
        if score > best_score:
            best_score = score
            best_url = f.get("url") or best_url
            
    return best_url

def format_duration(seconds: Optional[int]) -> str:
    if not seconds:
        return "LIVE"
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"

@dataclass
class Track:
    title: str
    webpage_url: str
    audio_url: str
    thumbnail: str
    duration: Optional[int] = None
    requester: Optional[discord.Member] = None

    @classmethod
    def from_info(cls, info: Dict, requester: discord.Member = None) -> "Track":
        title = info.get("title") or "Unknown Track"
        webpage = info.get("webpage_url") or ""
        audio = select_audio_url(info)
        thumbnail = info.get("thumbnail") or ""
        duration = info.get("duration")
        return cls(title, webpage, audio, thumbnail, duration, requester)

    @classmethod
    def from_query(cls, query: str, requester: discord.Member = None) -> "Track":
        info = YTDL.extract(query)
        if "entries" in info:
            info = info["entries"][0]
        return cls.from_info(info, requester)

class GuildPlayer:
    def __init__(self, guild: discord.Guild, bot: commands.Bot):
        self.guild = guild
        self.bot = bot
        self.queue: asyncio.Queue[Track] = asyncio.Queue()
        self.current: Optional[Track] = None
        self.next_event = asyncio.Event()
        self.looping = False
        self.volume = 1.0
        self._task: Optional[asyncio.Task] = None

    async def ensure_voice(self, channel: discord.VoiceChannel):
        if not self.guild.voice_client:
            try:
                await channel.connect(timeout=60, reconnect=True, self_deaf=True)
            except asyncio.TimeoutError:
                raise
        elif self.guild.voice_client.channel != channel:
            await self.guild.voice_client.move_to(channel)

    async def add(self, track: Track):
        await self.queue.put(track)
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._player_loop())

    async def _player_loop(self):
        while True:
            self.next_event.clear()
            try:
                if self.looping and self.current:
                    track = self.current
                else:
                    track = await asyncio.wait_for(self.queue.get(), timeout=300)
            except asyncio.TimeoutError:
                await self.stop()
                return
            
            self.current = track
            vc = self.guild.voice_client
            if not vc:
                self.current = None
                return
            
            try:
                source = await self._make_source(track)
            except Exception as e:
                print(f"[ERROR] Could not play {track.title}: {e}")
                self.current = None
                continue

            def _after(e):
                self.bot.loop.call_soon_threadsafe(self.next_event.set)

            vc.play(source, after=_after)
            await self.next_event.wait()
            
            if not self.looping:
                self.current = None
            
            await asyncio.sleep(0.1)

    async def _make_source(self, track: Track) -> discord.AudioSource:
        await asyncio.sleep(10)
        
        ffmpeg_options = {
            'before_options': f'-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -user_agent "{USER_AGENT}"',
            'options': '-vn -b:a 320k -ar 48000 -ac 2 -bufsize 6000k',
            'executable': 'ffmpeg'
        }
        
        return await discord.FFmpegOpusAudio.from_probe(
            track.audio_url,
            **ffmpeg_options
        )

    async def skip(self):
        vc = self.guild.voice_client
        if vc and vc.is_playing():
            if self.looping:
                self.looping = False 
            vc.stop()

    async def stop(self):
        vc = self.guild.voice_client
        if vc:
            try:
                await vc.disconnect(force=True)
            except Exception:
                pass
        self.current = None
        self.looping = False
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
                self.queue.task_done()
            except asyncio.QueueEmpty:
                break
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(Exception):
                await self._task

class PrimaryControlsRow(ui.ActionRow):
    def __init__(self, player: GuildPlayer):
        super().__init__()
        self.player = player
    
    @ui.button(label="Previous", style=discord.ButtonStyle.secondary, custom_id="back_button")
    async def previous_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Previous track not available", ephemeral=True)
    
    @ui.button(label="Stop", style=discord.ButtonStyle.secondary, custom_id="stop")
    async def stop_button(self, interaction: discord.Interaction, button: ui.Button):
        await self.player.stop()
        await interaction.response.send_message("Stopped playback", ephemeral=True)
    
    @ui.button(label="Pause", style=discord.ButtonStyle.secondary, custom_id="pause_btn")
    async def pause_button(self, interaction: discord.Interaction, button: ui.Button):
        vc = interaction.guild.voice_client
        if vc and vc.is_playing():
            vc.pause()
            await interaction.response.send_message("Paused", ephemeral=True)
        elif vc and vc.is_paused():
            vc.resume()
            await interaction.response.send_message("Resumed", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing playing", ephemeral=True)
    
    @ui.button(label="Skip", style=discord.ButtonStyle.secondary, custom_id="skip")
    async def skip_button(self, interaction: discord.Interaction, button: ui.Button):
        if self.player.current:
            await self.player.skip()
            await interaction.response.send_message("Skipped", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing to skip", ephemeral=True)
    
    @ui.button(label="Like", style=discord.ButtonStyle.secondary, custom_id="like")
    async def like_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Liked", ephemeral=True)

class SecondaryControlsRow(ui.ActionRow):
    def __init__(self, player: GuildPlayer):
        super().__init__()
        self.player = player
    
    @ui.button(label="Volume Down", style=discord.ButtonStyle.secondary, custom_id="volume_down")
    async def volume_down_button(self, interaction: discord.Interaction, button: ui.Button):
        self.player.volume = max(0.0, self.player.volume - 0.1)
        if interaction.guild.voice_client and interaction.guild.voice_client.source:
            interaction.guild.voice_client.source.volume = self.player.volume
        await interaction.response.send_message(f"Volume: {int(self.player.volume * 100)}%", ephemeral=True)
    
    @ui.button(label="Volume Up", style=discord.ButtonStyle.secondary, custom_id="volume_up")
    async def volume_up_button(self, interaction: discord.Interaction, button: ui.Button):
        self.player.volume = min(1.0, self.player.volume + 0.1)
        if interaction.guild.voice_client and interaction.guild.voice_client.source:
            interaction.guild.voice_client.source.volume = self.player.volume
        await interaction.response.send_message(f"Volume: {int(self.player.volume * 100)}%", ephemeral=True)
    
    @ui.button(label="Loop", style=discord.ButtonStyle.secondary, custom_id="loop")
    async def loop_button(self, interaction: discord.Interaction, button: ui.Button):
        if self.player.current:
            self.player.looping = not self.player.looping
            status = "Enabled" if self.player.looping else "Disabled"
            await interaction.response.send_message(f"Loop {status}", ephemeral=True)
        else:
            await interaction.response.send_message("Nothing playing", ephemeral=True)
    
    @ui.button(label="Shuffle Queue", style=discord.ButtonStyle.secondary, custom_id="shuffle")
    async def shuffle_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_message("Queue shuffled", ephemeral=True)

class NowPlayingLayout(ui.LayoutView):
    def __init__(self, track: Track, is_looping: bool, player: GuildPlayer):
        super().__init__(timeout=None)
        self.track = track
        self.is_looping = is_looping
        
        main_container = ui.Container()
        
        status = "NOW PLAYING (LOOP)" if is_looping else "NOW PLAYING"
        duration = format_duration(track.duration)
        
        if track.thumbnail:
            thumbnail_section = ui.Section(
                ui.TextDisplay(f"### {status}"),
                ui.TextDisplay(f"{track.title} [{duration}]"),
                accessory=ui.Thumbnail(track.thumbnail)
            )
        else:
            thumbnail_section = ui.Section(
                ui.TextDisplay(f"### {status}"),
                ui.TextDisplay(f"{track.title} [{duration}]")
            )
        
        main_container.append(thumbnail_section)
        
        req_name = track.requester.display_name if track.requester else "Unknown"
        link_section = ui.Section(
            ui.TextDisplay(f"-# Requested by {req_name}"),
            accessory=ui.Button(label="Open", url=track.webpage_url, style=discord.ButtonStyle.link)
        )
        
        main_container.append(link_section)
        main_container.append(ui.Separator(spacing="small", divider=True))
        
        primary_controls = PrimaryControlsRow(player)
        main_container.append(primary_controls)
        
        secondary_controls = SecondaryControlsRow(player)
        main_container.append(secondary_controls)
        
        self.append(main_container)

class QueuedTrackLayout(ui.LayoutView):
    def __init__(self, track: Track, player: GuildPlayer):
        super().__init__(timeout=None)
        self.track = track
        
        main_container = ui.Container()
        
        duration = format_duration(track.duration)
        
        if track.thumbnail:
            thumbnail_section = ui.Section(
                ui.TextDisplay(f"### ADDED TO QUEUE"),
                ui.TextDisplay(f"{track.title} [{duration}]"),
                accessory=ui.Thumbnail(track.thumbnail)
            )
        else:
            thumbnail_section = ui.Section(
                ui.TextDisplay(f"### ADDED TO QUEUE"),
                ui.TextDisplay(f"{track.title} [{duration}]")
            )
        
        main_container.append(thumbnail_section)
        
        req_name = track.requester.display_name if track.requester else "Unknown"
        link_section = ui.Section(
            ui.TextDisplay(f"-# Requested by {req_name}"),
            accessory=ui.Button(label="Open", url=track.webpage_url, style=discord.ButtonStyle.link)
        )
        
        main_container.append(link_section)
        main_container.append(ui.Separator(spacing="small", divider=True))
        
        primary_controls = PrimaryControlsRow(player)
        main_container.append(primary_controls)
        
        secondary_controls = SecondaryControlsRow(player)
        main_container.append(secondary_controls)
        
        self.append(main_container)

class QueueDisplayLayout(ui.LayoutView):
    def __init__(self, player: GuildPlayer, queue_list: list):
        super().__init__(timeout=None)
        
        main_container = ui.Container()
        
        if player.current:
            status = "NOW PLAYING (LOOP)" if player.looping else "NOW PLAYING"
            duration = format_duration(player.current.duration)
            
            current_section = ui.Section(
                ui.TextDisplay(f"### {status}"),
                ui.TextDisplay(f"{player.current.title} [{duration}]")
            )
            main_container.append(current_section)
            main_container.append(ui.Separator(spacing="small", divider=True))
        
        if not queue_list and not player.current:
            main_container.append(ui.TextDisplay("### Queue is Empty\nAdd songs using the play command"))
        elif queue_list:
            queue_text = "### UP NEXT\n\n"
            for idx, track in enumerate(queue_list[:10], 1):
                duration = format_duration(track.duration)
                queue_text += f"`{idx}.` {track.title} [{duration}]\n"
            
            if len(queue_list) > 10:
                queue_text += f"\n-# ...and {len(queue_list) - 10} more tracks"
            
            main_container.append(ui.TextDisplay(queue_text))
        
        self.append(main_container)

class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players: Dict[int, GuildPlayer] = {}
        self.session = aiohttp.ClientSession()

    async def cog_unload(self):
        await self.session.close()

    def get_player(self, guild: discord.Guild) -> GuildPlayer:
        if guild.id not in self.players:
            self.players[guild.id] = GuildPlayer(guild, self.bot)
        return self.players[guild.id]

    @commands.command()
    async def join(self, ctx: commands.Context):
        if not ctx.author.voice or not ctx.author.voice.channel:
            container = ui.Container()
            container.append(ui.TextDisplay("### Error\nYou must be in a voice channel"))
            layout = ui.LayoutView()
            layout.append(container)
            return await ctx.send(view=layout)
        
        player = self.get_player(ctx.guild)
        try:
            await player.ensure_voice(ctx.author.voice.channel)
            
            container = ui.Container()
            container.append(ui.TextDisplay(f"### Connected\nJoined {ctx.author.voice.channel.name}"))
            layout = ui.LayoutView()
            layout.append(container)
            await ctx.send(view=layout)
        except asyncio.TimeoutError:
            container = ui.Container()
            container.append(ui.TextDisplay("### Error\nConnection timed out"))
            layout = ui.LayoutView()
            layout.append(container)
            await ctx.send(view=layout)

    @commands.command(aliases=["p"])
    async def play(self, ctx: commands.Context, *, query: str):
        if not ctx.author.voice or not ctx.author.voice.channel:
            container = ui.Container()
            container.append(ui.TextDisplay("### Error\nJoin a voice channel first"))
            layout = ui.LayoutView()
            layout.append(container)
            return await ctx.send(view=layout)
        
        player = self.get_player(ctx.guild)
        try:
            await player.ensure_voice(ctx.author.voice.channel)
        except asyncio.TimeoutError:
            container = ui.Container()
            container.append(ui.TextDisplay("### Error\nConnection timed out"))
            layout = ui.LayoutView()
            layout.append(container)
            return await ctx.send(view=layout)
        
        container = ui.Container()
        container.append(ui.TextDisplay(f"### Searching\n{query}"))
        layout = ui.LayoutView()
        layout.append(container)
        msg = await ctx.send(view=layout)
        
        try:
            track = await self.bot.loop.run_in_executor(None, Track.from_query, query, ctx.author)
        except Exception as e:
            container = ui.Container()
            container.append(ui.TextDisplay(f"### Error\nCould not find song: {e}"))
            layout = ui.LayoutView()
            layout.append(container)
            return await msg.edit(view=layout)
            
        if not track.audio_url:
            container = ui.Container()
            container.append(ui.TextDisplay("### Error\nCould not resolve audio stream"))
            layout = ui.LayoutView()
            layout.append(container)
            return await msg.edit(view=layout)
            
        is_now_playing = player.current is None
        await player.add(track)
        
        await msg.delete()
        
        if is_now_playing:
            layout = NowPlayingLayout(track, False, player)
        else:
            layout = QueuedTrackLayout(track, player)
        
        await ctx.send(view=layout)

    @commands.command()
    async def pause(self, ctx: commands.Context):
        vc = ctx.guild.voice_client
        container = ui.Container()
        if not vc or not vc.is_playing():
            container.append(ui.TextDisplay("### Error\nNothing playing"))
        else:
            vc.pause()
            container.append(ui.TextDisplay("### Paused\nPlayback paused"))
        
        layout = ui.LayoutView()
        layout.append(container)
        await ctx.send(view=layout)

    @commands.command()
    async def resume(self, ctx: commands.Context):
        vc = ctx.guild.voice_client
        container = ui.Container()
        if not vc or not vc.is_paused():
            container.append(ui.TextDisplay("### Error\nNothing is paused"))
        else:
            vc.resume()
            container.append(ui.TextDisplay("### Resumed\nPlayback resumed"))
        
        layout = ui.LayoutView()
        layout.append(container)
        await ctx.send(view=layout)

    @commands.command(aliases=["s", "next"])
    async def skip(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        container = ui.Container()
        if not player.current:
            container.append(ui.TextDisplay("### Error\nNothing to skip"))
        else:
            await player.skip()
            container.append(ui.TextDisplay("### Skipped\nSkipped to next track"))
        
        layout = ui.LayoutView()
        layout.append(container)
        await ctx.send(view=layout)

    @commands.command(aliases=["q"])
    async def queue(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        
        copy_list = []
        while not player.queue.empty():
            t = await player.queue.get()
            copy_list.append(t)
        
        layout = QueueDisplayLayout(player, copy_list)
        
        for t in copy_list:
            await player.queue.put(t)
        
        await ctx.send(view=layout)

    @commands.command(aliases=["np"])
    async def nowplaying(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        if not player.current:
            container = ui.Container()
            container.append(ui.TextDisplay("### Error\nNothing is playing"))
            layout = ui.LayoutView()
            layout.append(container)
            return await ctx.send(view=layout)
        
        layout = NowPlayingLayout(player.current, player.looping, player)
        await ctx.send(view=layout)

    @commands.command(aliases=["vol"])
    async def volume(self, ctx: commands.Context, vol: int):
        player = self.get_player(ctx.guild)
        container = ui.Container()
        
        if not 0 <= vol <= 100:
            container.append(ui.TextDisplay("### Error\nVolume must be between 0 and 100"))
        else:
            player.volume = vol / 100
            if ctx.guild.voice_client and ctx.guild.voice_client.source:
                ctx.guild.voice_client.source.volume = player.volume
            container.append(ui.TextDisplay(f"### Volume Changed\nSet to {vol}%"))
        
        layout = ui.LayoutView()
        layout.append(container)
        await ctx.send(view=layout)

    @commands.command(aliases=["l"])
    async def loop(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        container = ui.Container()
        
        if not player.current:
            container.append(ui.TextDisplay("### Error\nNothing playing to loop"))
        else:
            player.looping = not player.looping
            status = "Enabled" if player.looping else "Disabled"
            container.append(ui.TextDisplay(f"### Loop {status}\nLoop mode {status.lower()}"))
        
        layout = ui.LayoutView()
        layout.append(container)
        await ctx.send(view=layout)

    @commands.command(aliases=["dc", "leave"])
    async def stop(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        await player.stop()
        
        container = ui.Container()
        container.append(ui.TextDisplay("### Disconnected\nCleared queue and disconnected"))
        layout = ui.LayoutView()
        layout.append(container)
        await ctx.send(view=layout)

async def setup(bot):
    await bot.add_cog(Music(bot))
