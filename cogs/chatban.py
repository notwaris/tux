import discord
from discord.ext import commands

TARGET_CHANNEL_ID = 1442717828678422580
BLOCKED_USER_IDS = {
    1078255455748501524,
    769419410045534229,
    935080018168660018,
    768320865821523999,
}


class ChatBan(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if (
            message.channel.id == TARGET_CHANNEL_ID
            and message.author.id in BLOCKED_USER_IDS
        ):
            try:
                await message.delete()
            except (discord.Forbidden, discord.HTTPException):
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(ChatBan(bot))
  
