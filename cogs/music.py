import discord
import asyncio
import contextlib
import io
import aiohttp
import random
from typing import Dict, Optional, List
from dataclasses import dataclass
from discord.ext import commands
import yt_dlp
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HISTORY_LIMIT = 50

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
        "verbose": False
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
        abr = f.get("abr") or f.get("tbr") or 0
        score = float(abr)
        if score > best_score and f.get("protocol"):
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
        self.original_url: Optional[str] = None
        self.next_event = asyncio.Event()
        self.looping = False
        self.autoplay = False
        self.history: List[str] = []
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
        
        if self.original_url is None:
            self.original_url = track.webpage_url

    async def _get_related_video_url(self, base_url: str) -> Optional[str]:
        try:
            info = await self.bot.loop.run_in_executor(None, YTDL.extract, base_url)
        except Exception:
            return None
        
        related_videos = info.get("related_videos") or []
        
        for video in related_videos:
            video_id = video.get("id")
            if video_id and video_id not in self.history:
                new_url = f"https://www.youtube.com/watch?v={video_id}"
                return new_url
        
        return None

    async def _player_loop(self):
        while True:
            self.next_event.clear()
            
            track_to_play: Optional[Track] = None
            
            if self.looping and self.current:
                track_to_play = self.current
            else:
                try:
                    track_to_play = await asyncio.wait_for(self.queue.get(), timeout=300)
                except asyncio.TimeoutError:
                    if self.current:
                        self.history.append(self.current.webpage_url)
                        self.current = None
                    await self.stop()
                    return
                except Exception:
                    await self.stop()
                    return
            
            if track_to_play is None:
                if self.autoplay and self.current:
                    base_url = self.current.webpage_url
                    new_url = await self._get_related_video_url(base_url)
                    
                    if new_url:
                        try:
                            track_to_play = await self.bot.loop.run_in_executor(None, Track.from_query, new_url)
                        except Exception:
                            track_to_play = None
                    
                    if track_to_play is None or not track_to_play.audio_url:
                        print(f"Autoplay failed for {base_url}. Disabling.")
                        self.autoplay = False
                        self.history.append(self.current.webpage_url)
                        self.current = None
                        await self.stop()
                        return
                    
                    track_to_play.requester = self.current.requester if self.current.requester else self.guild.me
                
                if track_to_play is None:
                    if self.current:
                        self.history.append(self.current.webpage_url)
                        self.current = None
                    await self.stop()
                    return

            if self.current:
                self.history.append(self.current.webpage_url)
                if len(self.history) > HISTORY_LIMIT:
                    del self.history[0]

            self.current = track_to_play
            vc = self.guild.voice_client
            if not vc:
                self.current = None
                return
            
            try:
                source = await self._make_source(track_to_play)
            except Exception as e:
                print(f"[ERROR] Could not play {track_to_play.title}: {e}")
                self.current = None
                continue

            def _after(e):
                self.bot.loop.call_soon_threadsafe(self.next_event.set)

            vc.play(source, after=_after)
            await self.next_event.wait()
            
            if not self.looping and self.current:
                if self.queue.empty():
                    continue

            await asyncio.sleep(5)

    async def _make_source(self, track: Track) -> discord.AudioSource:
        await asyncio.sleep(0)
        
        ffmpeg_options = {
            'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
            'options': f'-vn -b:a 320k -ar 48000 -ac 2 -bufsize 6000k -af "volume={self.volume}"',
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
        self.original_url = None
        self.looping = False
        self.autoplay = False
        self.history.clear()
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

class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.players: Dict[int, GuildPlayer] = {}
        self.session = aiohttp.ClientSession()
        
        self.font_title = self.load_font("font_bold.otf", 37) or ImageFont.load_default()
        self.font_detail = self.load_font("font_reg.ttf", 35) or ImageFont.load_default()
        self.font_small = self.load_font("font_reg.ttf", 25) or ImageFont.load_default()

    def load_font(self, name, size):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            try:
                return ImageFont.truetype("arial.ttf", size)
            except OSError:
                return None

    async def cog_unload(self):
        await self.session.close()

    def get_player(self, guild: discord.Guild) -> GuildPlayer:
        if guild.id not in self.players:
            self.players[guild.id] = GuildPlayer(guild, self.bot)
        return self.players[guild.id]

    def add_corners(self, im, rad):
        circle = Image.new('L', (rad * 2, rad * 2), 0)
        draw = ImageDraw.Draw(circle)
        draw.ellipse((0, 0, rad * 2 - 1, rad * 2 - 1), fill=255)
        alpha = Image.new('L', im.size, 255)
        w, h = im.size
        alpha.paste(circle.crop((0, 0, rad, rad)), (0, 0))
        alpha.paste(circle.crop((0, rad, rad, rad * 2)), (0, h - rad))
        alpha.paste(circle.crop((rad, 0, rad * 2, rad)), (w - rad, 0))
        alpha.paste(circle.crop((rad, rad, rad * 2, rad * 2)), (w - rad, h - rad))
        im.putalpha(alpha)
        return im

    async def generate_track_image(self, track: Track, status_text: str):
        W, H = 1000, 400
        
        img = Image.new('RGB', (W, H), color=(10, 10, 10))
        
        thumb_img = None
        try:
            async with self.session.get(track.thumbnail) as resp:
                if resp.status == 200:
                    data = await resp.read()
                    thumb_img = Image.open(io.BytesIO(data)).convert('RGB')
        except Exception:
            pass

        if thumb_img:
            bg_layer = thumb_img.resize((W, H), Image.Resampling.LANCZOS)
            bg_layer = bg_layer.filter(ImageFilter.GaussianBlur(40))
            
            overlay = Image.new('RGBA', (W, H), (0, 0, 0, 180))
            img.paste(bg_layer, (0, 0))
            img.paste(overlay, (0, 0), overlay)
            
            art_size = 320
            main_thumb = ImageOps.fit(thumb_img, (art_size, art_size), centering=(0.5, 0.5))
            main_thumb = self.add_corners(main_thumb, 30)
            
            shadow = Image.new('RGBA', (art_size + 20, art_size + 20), (0, 0, 0, 0))
            shadow_draw = ImageDraw.Draw(shadow)
            shadow_draw.rounded_rectangle((10, 10, art_size + 10, art_size + 10), radius=30, fill=(0, 0, 0, 150))
            shadow = shadow.filter(ImageFilter.GaussianBlur(10))
            
            img.paste(shadow, (35, 35), shadow)
            img.paste(main_thumb, (40, 40), main_thumb)
        
        draw = ImageDraw.Draw(img)
        
        text_x = 400
        
        draw.text((text_x, 50), status_text.upper(), font=self.font_small, fill=(255, 100, 100))
        
        title = track.title
        if len(title) > 28:
            title = title[:28] + "..."
        
        draw.text((text_x, 90), title, font=self.font_title, fill=(255, 255, 255))
        
        req_name = track.requester.display_name if track.requester else "Auto"
        draw.text((text_x, 180), f"Requested by {req_name}", font=self.font_detail, fill=(200, 200, 200))
        
        duration = format_duration(track.duration)
        draw.text((text_x, 230), f"Duration: {duration}", font=self.font_detail, fill=(200, 200, 200))
        
        bar_x = text_x
        bar_y = 320
        bar_w = 550
        bar_h = 8
        
        draw.rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), fill=(60, 60, 60), width=0)
        draw.rectangle((bar_x, bar_y, bar_x + (bar_w // 3), bar_y + bar_h), fill=(255, 255, 255), width=0)
        draw.ellipse((bar_x + (bar_w // 3) - 6, bar_y - 2, bar_x + (bar_w // 3) + 6, bar_y + 10), fill=(255, 255, 255))

        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        buffer.seek(0)
        return discord.File(buffer, filename="track_card.png")

    @commands.command()
    async def join(self, ctx: commands.Context):
        if not ctx.author.voice or not ctx.author.voice.channel:
            return await ctx.send("❌ You must be in a voice channel.")
        
        player = self.get_player(ctx.guild)
        try:
            await player.ensure_voice(ctx.author.voice.channel)
            await ctx.message.add_reaction("👍")
        except asyncio.TimeoutError:
            await ctx.send("❌ Connection timed out.")

    @commands.command(aliases=["p"])
    async def play(self, ctx: commands.Context, *, query: str):
        if not ctx.author.voice or not ctx.author.voice.channel:
            return await ctx.send("❌ Join a voice channel first.")
        
        player = self.get_player(ctx.guild)
        try:
            await player.ensure_voice(ctx.author.voice.channel)
        except asyncio.TimeoutError:
            return await ctx.send("❌ Connection timed out.")
        
        msg = await ctx.send(f"🔍 **Searching:** `{query}`...")
        
        try:
            track = await self.bot.loop.run_in_executor(None, Track.from_query, query, ctx.author)
        except Exception as e:
            return await msg.edit(content=f"❌ Error finding song: {e}")
            
        if not track.audio_url:
            return await msg.edit(content="❌ Could not resolve audio stream.")
            
        await player.add(track)
        
        status = "NOW PLAYING" if player.current is None else "QUEUED"
        img_file = await self.generate_track_image(track, status)
        await msg.delete()
        await ctx.send(file=img_file)

    @commands.command()
    async def pause(self, ctx: commands.Context):
        vc = ctx.guild.voice_client
        if not vc or not vc.is_playing():
            return await ctx.send("❌ Nothing playing.")
        vc.pause()
        await ctx.send("⏸ Paused.")

    @commands.command()
    async def resume(self, ctx: commands.Context):
        vc = ctx.guild.voice_client
        if not vc or not vc.is_paused():
            return await ctx.send("❌ Nothing is paused.")
        vc.resume()
        await ctx.send("▶ Resumed.")

    @commands.command(aliases=["s", "next"])
    async def skip(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        if not player.current:
             return await ctx.send("❌ Nothing to skip.")
        await player.skip()
        await ctx.send("⏭ Skipped.")

    @commands.command(aliases=["q"])
    async def queue(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        msg = ""
        
        if player.current:
            status = "🔁 Looping" if player.looping else "▶ Now Playing"
            autoplay_status = "ON" if player.autoplay else "OFF"
            msg += f"**{status} (Autoplay: {autoplay_status}):** {player.current.title} `[{format_duration(player.current.duration)}]`\n\n"
        
        if player.queue.empty() and not player.current:
            msg = "Queue is empty."
        elif not player.queue.empty():
            msg += "**Up Next:**\n"
            copy_list = []
            count = 1
            # Copy all items from the queue to a temporary list
            # and put them back. This is an inefficient way to peek,
            # but safe in a high-concurrency environment.
            while True:
                try:
                    t = player.queue.get_nowait()
                    copy_list.append(t)
                except asyncio.QueueEmpty:
                    break
            
            for t in copy_list:
                if count <= 10:
                    msg += f"`{count}.` {t.title} `[{format_duration(t.duration)}]`\n"
                count += 1
            if count > 11:
                msg += f"\n*...and {count - 11} more*"
            
            for t in copy_list:
                await player.queue.put(t)
        
        await ctx.send(msg)

    @commands.command(aliases=["np"])
    async def nowplaying(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        if not player.current:
            return await ctx.send("❌ Nothing is playing.")
        
        status = "NOW PLAYING (LOOP)" if player.looping else "NOW PLAYING"
        if player.autoplay:
             status += " (AUTOPLAY ON)"
        
        img_file = await self.generate_track_image(player.current, status)
        await ctx.send(file=img_file)

    @commands.command(aliases=["vol"])
    async def volume(self, ctx: commands.Context, vol: int):
        player = self.get_player(ctx.guild)
        if not 0 <= vol <= 100:
            return await ctx.send("❌ Volume must be between 0 and 100.")
        
        player.volume = vol / 100
            
        await ctx.send(f"🔊 Volume set to **{vol}%**. This will apply to the next song or if you replay the current one.")

    @commands.command(aliases=["l"])
    async def loop(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        if not player.current:
             return await ctx.send("❌ Nothing playing to loop.")
        
        player.looping = not player.looping
        status = "Enabled" if player.looping else "Disabled"
        await ctx.send(f"🔁 Loop **{status}**")

    @commands.command(aliases=["ap"])
    async def autoplay(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        
        player.autoplay = not player.autoplay
        status = "Enabled" if player.autoplay else "Disabled"
        
        await ctx.send(f"🤖 Autoplay **{status}**")


    @commands.command(aliases=["dc", "leave"])
    async def stop(self, ctx: commands.Context):
        player = self.get_player(ctx.guild)
        await player.stop()
        await ctx.send("👋 Disconnected and cleared queue.")

async def setup(bot):
    await bot.add_cog(Music(bot))
