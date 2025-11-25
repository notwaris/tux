import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageChops
import io
import aiohttp

GUILD_ID = 1369681574294982716
WELCOME_CHANNEL_ID = 1442722058298462258
BACKGROUND_URL = "https://i.postimg.cc/c1BG1jBh/Your-Lie-in-April.jpg"

class WelcomeSystem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.font_path_title = "fonts/MonumentExtended-Regular.otf" 
        self.font_path_body = "fonts/DancingScript.ttf"

    async def generate_welcome_card(self, member):
        W, H = 1024, 500
        
        try:
            async with self.bot.http_session.get(BACKGROUND_URL) as response:
                bg_data = await response.read()
            background = Image.open(io.BytesIO(bg_data)).convert("RGBA")
            
            bg_ratio = background.width / background.height
            target_ratio = W / H
            
            if bg_ratio > target_ratio:
                new_height = H
                new_width = int(new_height * bg_ratio)
            else:
                new_width = W
                new_height = int(new_width / bg_ratio)
                
            background = background.resize((new_width, new_height), Image.Resampling.LANCZOS)
            left = (background.width - W) / 2
            top = (background.height - H) / 2
            background = background.crop((left, top, left + W, top + H))
            background = background.filter(ImageFilter.GaussianBlur(5))
            
        except Exception:
            background = Image.new("RGBA", (W, H), (20, 20, 20, 255))

        # Vignette
        gradient = Image.new('L', (W, H), 0)
        draw_grad = ImageDraw.Draw(gradient)
        draw_grad.ellipse((W//2 - 600, H//2 - 300, W//2 + 600, H//2 + 300), fill=255)
        gradient = gradient.filter(ImageFilter.GaussianBlur(100))
        gradient = ImageOps.invert(gradient)
        
        vignette = Image.new('RGBA', (W, H), (0, 0, 0, 220))
        vignette.putalpha(gradient)
        background = Image.alpha_composite(background, vignette)

        # Glass Panel
        panel_w, panel_h = 700, 380
        panel_x = (W - panel_w) // 2
        panel_y = (H - panel_h) // 2
        
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_overlay = ImageDraw.Draw(overlay)
        
        draw_overlay.rounded_rectangle(
            [(panel_x, panel_y), (panel_x + panel_w, panel_y + panel_h)],
            radius=30,
            fill=(0, 0, 0, 100),
            outline=(255, 255, 255, 30),
            width=2
        )
        background = Image.alpha_composite(background, overlay)

        draw = ImageDraw.Draw(background)

        # Avatar
        avatar_size = 180
        try:
            avatar_url = member.display_avatar.with_format("png").url
            async with self.bot.http_session.get(avatar_url) as response:
                avatar_data = await response.read()
            avatar = Image.open(io.BytesIO(avatar_data)).convert("RGBA")
            avatar = avatar.resize((avatar_size, avatar_size), Image.Resampling.LANCZOS)
            
            mask = Image.new("L", (avatar_size, avatar_size), 0)
            mask_draw = ImageDraw.Draw(mask)
            mask_draw.ellipse((0, 0, avatar_size, avatar_size), fill=255)
            avatar = ImageOps.fit(avatar, mask.size, centering=(0.5, 0.5))
            avatar.putalpha(mask)
            
            # Glow
            glow_size = avatar_size + 40
            glow = Image.new("RGBA", (glow_size, glow_size), (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            glow_draw.ellipse((0, 0, glow_size, glow_size), fill=(255, 183, 197, 100))
            glow = glow.filter(ImageFilter.GaussianBlur(15))
            
            # Rings
            ring_size = avatar_size + 8
            ring = Image.new("RGBA", (ring_size, ring_size), (0, 0, 0, 0))
            ring_draw = ImageDraw.Draw(ring)
            ring_draw.ellipse((0, 0, ring_size, ring_size), outline=(255, 255, 255, 255), width=4)
            
            cx = W // 2
            cy = panel_y + 50 + (avatar_size // 2) 
            
            background.paste(glow, (cx - glow_size//2, cy - glow_size//2), glow)
            background.paste(avatar, (cx - avatar_size//2, cy - avatar_size//2), avatar)
            background.paste(ring, (cx - ring_size//2, cy - ring_size//2), ring)

        except Exception:
            pass

        # Text
        try:
            font_welcome = ImageFont.truetype(self.font_path_title, 50)
            font_name = ImageFont.truetype(self.font_path_title, 40)
            font_small = ImageFont.truetype(self.font_path_body, 28)
        except:
            font_welcome = ImageFont.load_default()
            font_name = ImageFont.load_default()
            font_small = ImageFont.load_default()

        def draw_text_centered(text, y, font, color, glow_color=(0,0,0,150)):
            bbox = draw.textbbox((0, 0), text, font=font)
            text_w = bbox[2] - bbox[0]
            x = (W - text_w) / 2
            
            # Shadow
            draw.text((x+2, y+2), text, font=font, fill=glow_color)
            draw.text((x, y), text, font=font, fill=color)
            return y + (bbox[3] - bbox[1])

        # Draw Text
        text_y_start = panel_y + avatar_size + 70
        
        draw_text_centered("WELCOME", text_y_start, font_welcome, (255, 255, 255))
        
        name_y = text_y_start + 60
        draw_text_centered(str(member.name).upper(), name_y, font_name, (255, 183, 197))
        
        # Decorative Line
        line_y = name_y + 60
        draw.line([(W//2 - 50, line_y), (W//2 + 50, line_y)], fill=(255, 255, 255, 150), width=2)
        
        # Member Count
        count_text = f"MEMBER #{len(member.guild.members)}"
        draw_text_centered(count_text, line_y + 20, font_small, (200, 200, 200))

        buffer = io.BytesIO()
        background.save(buffer, format="PNG")
        buffer.seek(0)
        return discord.File(buffer, filename="welcome_op.png")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        if member.guild.id != GUILD_ID:
            return

        channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
        if not channel:
            try:
                channel = await self.bot.fetch_channel(WELCOME_CHANNEL_ID)
            except:
                return
        
        welcome_file = await self.generate_welcome_card(member)

        await channel.send(
            content=f"Welcome {member.mention} to **Your Lie In April**!", 
            file=welcome_file
        )

async def setup(bot):
    if 'http_session' not in bot.__dict__:
        bot.http_session = aiohttp.ClientSession()
    await bot.add_cog(WelcomeSystem(bot))
