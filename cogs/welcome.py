import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps, ImageChops
import io
import aiohttp

GUILD_ID = 1369681574294982716
WELCOME_CHANNEL_ID = 1369681574744035422
BACKGROUND_URL = "https://i.postimg.cc/c1BG1jBh/Your-Lie-in-April.jpg"

class WelcomeSystem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.font_path_bold = "arialbd.ttf"
        self.font_path_reg = "arial.ttf"

    async def generate_welcome_card(self, member):
        W, H = 1000, 400
        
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
            background = background.filter(ImageFilter.GaussianBlur(3))
            
        except Exception:
            background = Image.new("RGBA", (W, H), (25, 25, 25, 255))

        gradient = Image.new('L', (W, H), color=0)
        draw_grad = ImageDraw.Draw(gradient)
        for x in range(W):
            alpha = int(255 * (1 - (x / (W * 1.2))))
            draw_grad.line([(x, 0), (x, H)], fill=alpha)
        
        black_overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        black_draw = ImageDraw.Draw(black_overlay)
        black_draw.rectangle([(0, 0), (W, H)], fill=(10, 10, 10))
        black_overlay.putalpha(gradient)
        
        background = Image.alpha_composite(background, black_overlay)
        
        draw = ImageDraw.Draw(background)

        draw.line([(30, 30), (50, 30)], fill=(255, 183, 197), width=3)
        draw.line([(30, 30), (30, 50)], fill=(255, 183, 197), width=3)
        
        draw.line([(W-30, H-30), (W-50, H-30)], fill=(255, 183, 197), width=3)
        draw.line([(W-30, H-30), (W-30, H-50)], fill=(255, 183, 197), width=3)

        avatar_size = 260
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

            glow = Image.new("RGBA", (avatar_size + 40, avatar_size + 40), (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            glow_draw.ellipse((0, 0, avatar_size + 40, avatar_size + 40), fill=(0, 0, 0, 150))
            glow = glow.filter(ImageFilter.GaussianBlur(15))

            ring_size = avatar_size + 10
            ring = Image.new("RGBA", (ring_size, ring_size), (0, 0, 0, 0))
            ring_draw = ImageDraw.Draw(ring)
            ring_draw.ellipse((0, 0, ring_size, ring_size), outline=(255, 255, 255, 200), width=3)
            ring_draw.ellipse((6, 6, ring_size-6, ring_size-6), outline=(255, 183, 197, 255), width=2)

            avatar_x = 60
            avatar_y = (H - avatar_size) // 2
            
            background.paste(glow, (avatar_x - 20, avatar_y - 20), glow)
            background.paste(avatar, (avatar_x, avatar_y), avatar)
            background.paste(ring, (avatar_x - 5, avatar_y - 5), ring)
            
        except Exception:
            pass

        text_x = 360
        
        try:
            font_welcome = ImageFont.truetype(self.font_path_bold, 65)
            font_name = ImageFont.truetype(self.font_path_bold, 55)
            font_tag = ImageFont.truetype(self.font_path_reg, 24)
        except:
            font_welcome = ImageFont.load_default()
            font_name = ImageFont.load_default()
            font_tag = ImageFont.load_default()

        draw.text((text_x + 3, 90 + 3), "WELCOME", font=font_welcome, fill=(0, 0, 0))
        draw.text((text_x, 90), "WELCOME", font=font_welcome, fill=(255, 255, 255))

        draw.line([(text_x, 165), (text_x + 100, 165)], fill=(255, 183, 197), width=4)

        name_text = str(member.name).upper()
        if len(name_text) > 15:
            name_text = name_text[:15] + "..."
            
        draw.text((text_x + 2, 185 + 2), name_text, font=font_name, fill=(0, 0, 0))
        draw.text((text_x, 185), name_text, font=font_name, fill=(255, 183, 197))

        member_text = f"MEMBER #{len(member.guild.members)}"
        tag_bbox = draw.textbbox((0, 0), member_text, font=font_tag)
        tag_w = tag_bbox[2] - tag_bbox[0]
        tag_h = tag_bbox[3] - tag_bbox[1]
        
        tag_padding = 15
        tag_rect = [
            (text_x, 270), 
            (text_x + tag_w + (tag_padding*2), 270 + tag_h + (tag_padding*2))
        ]
        
        tag_overlay = Image.new("RGBA", background.size, (0,0,0,0))
        tag_draw = ImageDraw.Draw(tag_overlay)
        tag_draw.rounded_rectangle(tag_rect, radius=20, fill=(255, 255, 255, 40), outline=(255, 255, 255, 100), width=1)
        background = Image.alpha_composite(background, tag_overlay)
        
        draw = ImageDraw.Draw(background)
        draw.text((text_x + tag_padding, 270 + tag_padding), member_text, font=font_tag, fill=(220, 220, 220))

        buffer = io.BytesIO()
        background.save(buffer, format="PNG")
        buffer.seek(0)
        
        return discord.File(buffer, filename="welcome_card.png")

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
