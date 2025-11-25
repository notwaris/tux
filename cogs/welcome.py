import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageOps
import io
import aiohttp

GUILD_ID = 1369681574294982716
WELCOME_CHANNEL_ID = 1369681574744035422
BACKGROUND_URL = "https://i.postimg.cc/c1BG1jBh/Your-Lie-in-April.jpg"

class WelcomeSystem(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.font_path_title = "fonts/MonumentExtended-Regular.otf" 
        self.font_path_body = "fonts/DancingScript.ttf"

    def add_corners(self, im, rad):
        circle = Image.new('L', (rad * 2, rad * 2), 0)
        draw = ImageDraw.Draw(circle)
        draw.ellipse((0, 0, rad * 2, rad * 2), fill=255)
        alpha = Image.new('L', im.size, 255)
        w, h = im.size
        alpha.paste(circle.crop((0, 0, rad, rad)), (0, 0))
        alpha.paste(circle.crop((0, rad, rad, rad * 2)), (0, h - rad))
        alpha.paste(circle.crop((rad, 0, rad * 2, rad)), (w - rad, 0))
        alpha.paste(circle.crop((rad, rad, rad * 2, rad * 2)), (w - rad, h - rad))
        im.putalpha(alpha)
        return im

    async def generate_welcome_card(self, member):
        W, H = 1000, 500
        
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
            background = Image.new("RGBA", (W, H), (20, 20, 20, 255))

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        draw.rectangle([(0, 0), (W, H)], fill=(0, 0, 0, 90))
        background = Image.alpha_composite(background, overlay)

        draw = ImageDraw.Draw(background)
        
        border_margin = 20
        draw.rectangle(
            [(border_margin, border_margin), (W - border_margin, H - border_margin)],
            outline=(255, 255, 255, 100),
            width=2
        )

        avatar_size = 200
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
            
            glow_size = avatar_size + 10
            glow = Image.new("RGBA", (glow_size, glow_size), (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow)
            glow_draw.ellipse((0, 0, glow_size, glow_size), fill=(255, 255, 255, 50))
            glow = glow.filter(ImageFilter.GaussianBlur(5))
            
            avatar_x = (W - avatar_size) // 2
            avatar_y = 80
            
            glow_x = (W - glow_size) // 2
            glow_y = avatar_y - 5
            
            background.paste(glow, (glow_x, glow_y), glow)
            background.paste(avatar, (avatar_x, avatar_y), avatar)
            
        except Exception:
            pass

        try:
            font_welcome = ImageFont.truetype(self.font_path_title, 70)
            font_name = ImageFont.truetype(self.font_path_title, 60)
            font_footer = ImageFont.truetype(self.font_path_body, 30)
        except:
            font_welcome = ImageFont.load_default()
            font_name = ImageFont.load_default()
            font_footer = ImageFont.load_default()

        def draw_centered_text(y_pos, text, font, color, shadow_color=(0,0,0), offset=(3,3)):
            bbox = draw.textbbox((0, 0), text, font=font)
            text_w = bbox[2] - bbox[0]
            x_pos = (W - text_w) / 2
            
            draw.text((x_pos + offset[0], y_pos + offset[1]), text, font=font, fill=shadow_color)
            draw.text((x_pos, y_pos), text, font=font, fill=color)
            return bbox[3] - bbox[1]

        current_y = 300
        draw_centered_text(current_y, "WELCOME", font_welcome, (255, 255, 255))
        
        current_y += 75
        draw_centered_text(current_y, str(member.name), font_name, (255, 183, 197)) 
        
        current_y += 70
        member_text = f"Member #{len(member.guild.members)}"
        draw_centered_text(current_y, member_text, font_footer, (200, 200, 200))

        buffer = io.BytesIO()
        background.save(buffer, format="PNG")
        buffer.seek(0)
        
        return discord.File(buffer, filename="welcome.png")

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
