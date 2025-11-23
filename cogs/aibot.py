import discord
import aiohttp
import aiosqlite
from datetime import datetime
from discord.ext import commands

OLLAMA_URL = "http://45.132.74.48:3456/api/generate"
MODEL_NAME = "openhermes"
DB_FILE = "database/users.db"

async def init_db():
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                name TEXT,
                last_interaction TEXT,
                mention INTEGER DEFAULT 1
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                user_id INTEGER,
                content TEXT,
                timestamp TEXT,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)
        await db.commit()

async def update_user(user, message_content):
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (id, name, last_interaction, mention) VALUES (?, ?, ?, 1)",
            (user.id, user.name, datetime.utcnow().isoformat())
        )
        await db.execute(
            "UPDATE users SET last_interaction = ? WHERE id = ?",
            (datetime.utcnow().isoformat(), user.id)
        )
        await db.execute(
            "INSERT INTO messages (user_id, content, timestamp) VALUES (?, ?, ?)",
            (user.id, message_content, datetime.utcnow().isoformat())
        )
        await db.commit()

async def get_mention_setting(user_id: int) -> bool:
    async with aiosqlite.connect(DB_FILE) as db:
        async with db.execute("SELECT mention FROM users WHERE id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                return bool(row[0])
            return True

async def set_mention_setting(user_id: int, value: bool):
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(
            "UPDATE users SET mention = ? WHERE id = ?",
            (1 if value else 0, user_id)
        )
        await db.commit()

async def get_ollama_reply(prompt):
    payload = {
        "model": MODEL_NAME,
        "prompt": (
            f"You are Shinji Hirako and you are 17 years old from Bleach. Speak only in natural, casual English. "
            f"Be friendly, witty, and sound like a real human friend, not a chatbot. "
            f"Keep your replies short and to the point — no long paragraphs. "
            f"Use normal conversation style, avoid emojis and robotic tone. "
            f"Remember: your creator is Nitrix, but don't overuse that fact. "
            f"Reply naturally to: {prompt}"
        ),
        "options": {
            "num_ctx": 2048
        },
        "stream": False
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(OLLAMA_URL, json=payload) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("response", "").strip()
                return "I'm not sure what to say."
    except:
        return "I'm not sure what to say."

class AiBot(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.bot.loop.create_task(init_db())

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot:
            return

        should_respond = False
        
        if self.bot.user in message.mentions:
            should_respond = True
        elif message.reference and message.reference.message_id:
            try:
                referenced_message = await message.channel.fetch_message(message.reference.message_id)
                if referenced_message.author == self.bot.user:
                    should_respond = True
            except discord.NotFound:
                pass
        
        if should_respond:
            await update_user(message.author, message.content)
            mention_flag = await get_mention_setting(message.author.id)
            async with message.channel.typing():
                reply_text = await get_ollama_reply(message.content)
            await message.reply(reply_text, mention_author=mention_flag)

        await self.bot.process_commands(message)

async def setup(bot):
    await bot.add_cog(AiBot(bot))