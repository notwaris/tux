import discord
import os
import psutil
from discord.ext import commands

def get_custom_activity():
    return discord.CustomActivity(
        name="Custom Status",
        state="I told a lie..",
    )

class Bot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix='?', intents=discord.Intents.all(), help_command=None)
        self.owner_ids = [399231443945127937]

    async def on_ready(self):
        print(f'{self.user.display_name} is ready!')
        activity = get_custom_activity()
        await self.change_presence(status=discord.Status.idle, activity=activity)

    async def setup_hook(self):
        await self.load_extension('jishaku')
        for filename in os.listdir('./cogs'):
            if filename.endswith('.py'):
                try:
                    await self.load_extension(f'cogs.{filename[:-3]}')
                    print(f'[Loaded] `{filename}`')
                except Exception as e:
                    print(f'Failed to load {filename}: {e}')
        await self.tree.sync()

bot = Bot()
bot.run('MTQ0MjAzNzM1MzkwMzI5NjU5Mw.Gy_FuQ.BNLWZH78Bz-jcNq_jQ5cfc5-pl-LzwKlUydKzg')
