import discord
from discord.ext import commands
import aiosqlite
import asyncio

class Media(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.server_id = 1369681574294982716
        self.channel_id = 1396080496152285226
        bot.loop.create_task(self.setup_db())
    
    async def setup_db(self):
        async with aiosqlite.connect('database/media.db') as db:
            await db.execute('''
                CREATE TABLE IF NOT EXISTS threads (
                    message_id INTEGER PRIMARY KEY,
                    thread_id INTEGER,
                    user_id INTEGER
                )
            ''')
            await db.commit()
    
    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return
        
        if message.guild.id != self.server_id:
            return
        
        if message.channel.id != self.channel_id:
            return
        
        if message.attachments:
            for attachment in message.attachments:
                if any(attachment.filename.lower().endswith(ext) for ext in ['.png', '.jpg', '.jpeg', '.gif', '.webp']):
                    file_ext = attachment.filename.split('.')[-1]
                    thread = await message.create_thread(name=f"💬 Image Discussion | {file_ext.upper()}")
                    await thread.send(f"Discuss about this image here!")
                    
                    async with aiosqlite.connect('database/media.db') as db:
                        await db.execute('INSERT INTO threads (message_id, thread_id, user_id) VALUES (?, ?, ?)',
                                       (message.id, thread.id, message.author.id))
                        await db.commit()
                    return
        
        if not isinstance(message.channel, discord.Thread):
            await message.delete()
            warning = await message.channel.send(f"{message.author.mention} Chatting is not allowed here! Please use the thread for discussion.")
            await warning.delete(delay=5)

async def setup(bot):
    await bot.add_cog(Media(bot))