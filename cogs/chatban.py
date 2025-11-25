import discord
from discord.ext import commands

ALLOWED_CHANNEL_ID = 1369681574744035422
RESTRICTED_USERS = {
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
        if message.author.bot:
            return
        if message.author.id in RESTRICTED_USERS:
            if message.channel.id != ALLOWED_CHANNEL_ID:
                try:
                    await message.delete()
                except:
                    pass


async def setup(bot: commands.Bot):
    await bot.add_cog(ChatBan(bot))
