"""Her Discord module: text chat through her own bot account (off by default; discord.enabled).

    DMs           she always replies. She isn't given the earlier DM messages: what's said in a DM is
                  already part of her own conversation and memory.
    Server chats  she replies only when she's @mentioned herself (or someone replies to her message with
                  the ping on). @everyone, @here and role mentions don't count. Then she reads the last
                  few messages there (discord.history_messages, 10), pictures included.

Commands (DMs only, from discord.owners, else dm_users): /help lists them. Z-Waif's /allow_newlines,
/disallow_newlines and /cut_newlines, plus /newline, /reset, /rebake, /wake, /stop and /status.
(Z-Waif's /regen, /reroll and /redo aren't here: her history is never rewritten.) Any other /command from
an owner gets the list, as in Z-Waif. Commands from anyone else go to her as ordinary messages.

Every message tells her who it's from. Pictures are shrunk to fit her limits (discord.image_max_side,
at most discord.max_images per reply) and seen for that one reply, like the camera: never saved.

She only answers while "Talk to her" is open in Z-Arc (one conversation at a time, in order, the same
as typing and voice). While she's resting she doesn't answer. Her Discord replies are never spoken out loud. Only Discord itself is contacted, and
only while this module is on. Like Z-Waif's Discord module (utils/z_waif_discord.py), which this
follows: a typing indicator while she writes, and her reply sent back to the same place.
"""

from ..term import _w
import asyncio
import re
import threading

from ..sight.images import shrink

TAG = re.compile(r"\[[^\[\]\n]{1,80}\]")
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
MAX_DOWNLOAD = 12 * 1024 * 1024

# Her commands over Discord (a DM from an owner). Run by her chat, one thing at a time, like everything else.
COMMANDS = {
    "help": "this list",
    "allow_newlines": "she can write new lines (saved, like Settings -> New lines)",
    "disallow_newlines": "she stops at the end of her first line (saved)",
    "cut_newlines": "the same as /disallow_newlines",
    "newline": "new lines on/off",
    "reset": "soft reset: she writes a memory of this stretch, then starts fresh without re-reading it",
    "rebake": "she writes a memory now and starts a fresh epoch",
    "wake": "wake her when she's resting",
    "stop": "stop her talking and writing (what she'd said so far is kept)",
    "status": "how she is: resting, new lines, voice, context",
}


def help_text() -> str:
    return ("Here are the commands you can use (DMs only):\n"
            + "\n".join(f"/{name} = {what}" for name, what in COMMANDS.items()))


class DiscordLink:
    def __init__(self, cfg: dict, get_chat):
        self.cfg = cfg
        self.get_chat = get_chat          # -> the Chat while "Talk to her" is open, else None
        self.loop = None
        self.client = None
        self.thread = None
        self.problem = ""
        self.me_name = ""                 # her bot account's name, once logged in
        self.notes: list = []             # things to say in the chat window

    @property
    def dc(self) -> dict:
        return self.cfg.get("discord") or {}

    def available(self) -> tuple:
        if not self.dc.get("enabled"):
            return False, "off (discord.enabled)"
        if not str(self.dc.get("token") or "").strip():
            return False, "no bot token yet (put it in discord.token in config.json)"
        try:
            import discord  # noqa: F401
        except Exception:
            return False, "the Discord package isn't installed (run install.bat once)"
        return True, ""

    # ------------------------------------------------------------ running

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        import discord
        intents = discord.Intents.default()
        intents.message_content = True            # a privileged intent: switch it on in the Developer Portal
        intents.dm_messages = True
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        client = discord.Client(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.client = client

        @client.event
        async def on_ready():
            self.me_name = str(client.user.display_name if client.user else "")
            self.notes.append(f"Discord: logged in as {client.user}.")

        @client.event
        async def on_message(message):
            try:
                await self.on_message(message)
            except Exception as e:
                self.notes.append(f"Discord: a message couldn't be handled ({e}).")

        try:
            self.loop.run_until_complete(client.start(str(self.dc.get("token")).strip()))
        except discord.LoginFailure:
            self.problem = "Discord refused her bot token (check discord.token)"
            self.notes.append("Discord: " + self.problem + ".")
        except discord.PrivilegedIntentsRequired:
            self.problem = ("Discord needs the Message Content intent switched on: Developer Portal -> her app -> "
                            "Bot -> Privileged Gateway Intents -> Message Content Intent")
            self.notes.append("Discord: " + self.problem + ".")
        except Exception as e:
            self.problem = f"Discord stopped: {e}"
            self.notes.append(self.problem)

    def stop(self) -> None:
        if self.client and self.loop and self.loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(self.client.close(), self.loop).result(timeout=5)
            except Exception:
                pass

    # ------------------------------------------------------------ deciding

    @staticmethod
    def who(user) -> str:
        return str(getattr(user, "display_name", None) or getattr(user, "name", "someone"))

    def called(self, message) -> bool:
        """In a server: only an @mention of her own account. message.mentions holds the people pinged by
        name, so @everyone, @here and role mentions never land here."""
        me = self.client.user
        return bool(me and any(getattr(u, "id", None) == me.id for u in message.mentions))

    def owner(self, user) -> bool | None:
        """May this person run her commands? By username or id only. None: nobody's set (commands off)."""
        names = self.dc.get("owners") or self.dc.get("dm_users") or []
        wanted = {str(x).strip().lower().lstrip("@") for x in names if str(x).strip()}
        if not wanted:
            return None
        return str(getattr(user, "name", "")).lower() in wanted or str(getattr(user, "id", "")) in wanted

    async def command(self, message) -> None:
        """A /command in a DM from an owner. /help (and any command that isn't one) is answered here;
        the rest go to her chat, which runs them in turn and says what happened."""
        line = (message.content or "").strip()
        cmd = line[1:].split(None, 1)[0].lower() if len(line) > 1 else ""
        if cmd not in COMMANDS or cmd == "help":
            await message.channel.send(_w(help_text()))
            return
        chat = self.get_chat()
        if not chat:
            await message.channel.send(_w("Talk to her isn't open in Z-Arc, so that can't reach her right now."))
            return
        done = self.loop.create_future()
        chat.events.put(("discord_cmd", {"author": self.who(message.author), "cmd": cmd, "text": line,
                                         "reply": lambda text: self.loop.call_soon_threadsafe(
                                             lambda: done.done() or done.set_result(text))}))
        try:
            async with message.channel.typing():
                text = await asyncio.wait_for(done, timeout=600)
        except asyncio.TimeoutError:
            text = "That's taking too long; check Z-Arc's window."
        for i in range(0, len(text or ""), 1900):
            await message.channel.send(_w(text[i:i + 1900]))   # (a command's answer: Z-Arc's own wording)

    @staticmethod
    def listed(items, *candidates) -> bool:
        wanted = {str(x).strip().lower().lstrip("#@") for x in (items or []) if str(x).strip()}
        return not wanted or any(str(c).lower() in wanted for c in candidates if c)

    async def on_message(self, message) -> None:
        import discord
        client = self.client
        if message.author == client.user or message.author.bot:
            return
        dm = isinstance(message.channel, discord.DMChannel)
        if dm:
            if not self.listed(self.dc.get("dm_users"), message.author.name, self.who(message.author), message.author.id):
                return
            if (message.content or "").strip()[:1] in ("/", "\\"):
                ok = self.owner(message.author)
                if ok:
                    return await self.command(message)
                if ok is None:
                    self.notes.append(f"Discord: {self.who(message.author)} sent a command ({message.content.strip()[:40]}); "
                                      "commands are off until discord.owners (or dm_users) has your Discord username.")
                # (not an owner: it goes to her as a message)
        else:
            ch = message.channel
            if not self.listed(self.dc.get("channels"), getattr(ch, "name", ""), ch.id):
                return
            if not self.called(message):
                return
        chat = self.get_chat()
        if not chat:
            self.notes.append(f"Discord: {self.who(message.author)} wrote to her, but Talk to her isn't open, so she "
                              "didn't see it.")
            return
        if chat.me.resting:
            self.notes.append(f"Discord: {self.who(message.author)} wrote to her while she's resting; she'll stay quiet.")
            return

        payload = await self.gather(message, dm)
        done = self.loop.create_future()
        payload["reply"] = lambda text: self.loop.call_soon_threadsafe(
            lambda: done.done() or done.set_result(text))
        chat.events.put(("discord", payload))
        try:
            async with message.channel.typing():
                text = await asyncio.wait_for(done, timeout=600)
        except asyncio.TimeoutError:
            return
        text = self.for_discord(text or "", dm)
        if not text:
            return
        chunks = [text[i:i + 1900] for i in range(0, len(text), 1900)]
        for k, part in enumerate(chunks):
            if k == 0 and not dm:
                await message.reply(part, mention_author=False)
            else:
                await message.channel.send(part)

    # ------------------------------------------------------------ what she's given

    async def pictures(self, message, budget: list) -> tuple:
        """Shrunk pictures attached to a message (within the reply's budget) and names of any she can't see."""
        out, skipped = [], []
        if not self.dc.get("images", True):
            return out, [a.filename for a in message.attachments]
        for a in message.attachments:
            is_image = (a.content_type or "").startswith("image/") or a.filename.lower().endswith(IMAGE_TYPES)
            if not is_image:
                skipped.append(a.filename)
                continue
            if budget[0] <= 0 or (a.size or 0) > MAX_DOWNLOAD:
                skipped.append(a.filename)
                continue
            try:
                small = shrink(await a.read(), int(self.dc.get("image_max_side", 768)))
            except Exception:
                small = None
            if small is None:
                skipped.append(a.filename)
                continue
            out.append(small)
            budget[0] -= 1
        return out, skipped

    async def gather(self, message, dm: bool) -> dict:
        """Everything she's given for one Discord message. In a server: the earlier messages there too,
        oldest first (DMs: none). Pictures go newest first into the budget, so the message she's
        answering gets its pictures before older ones do."""
        import discord
        budget = [int(self.dc.get("max_images", 3))]
        pics, skipped = await self.pictures(message, budget)
        where = "DM" if dm else f"#{getattr(message.channel, 'name', 'chat')} on {getattr(message.guild, 'name', 'a server')}"
        history = []
        n = int(self.dc.get("history_messages", 10))
        if not dm and n > 0:
            earlier = [m async for m in message.channel.history(limit=n, before=message)]   # newest first
            for m in earlier:
                hp, hs = await self.pictures(m, budget)
                mine = m.author == self.client.user
                history.append({"who": "you" if mine else self.who(m.author), "mine": mine,
                                "text": m.clean_content or "", "images": hp, "skipped": hs,
                                "when": m.created_at.astimezone().strftime("%H:%M") if m.created_at else ""})
            history.reverse()
        return {"author": self.who(message.author), "author_id": message.author.id, "dm": dm, "where": where,
                "text": message.clean_content or "", "images": pics, "skipped": skipped, "history": history,
                "channel_id": message.channel.id, "message_id": message.id,
                "embed_titles": [e.title for e in message.embeds if isinstance(e, discord.Embed) and e.title]}

    @staticmethod
    def for_discord(text: str, dm: bool = False) -> str:
        """Her reply as Discord gets it.
        DMs: exactly as she wrote it, her *narration* and [tags] included.
        Servers: just her words: *narration* and [tags] are taken out (a lone * left over is dropped too)."""
        text = (text or "").strip()
        if dm:
            return text
        text = re.sub(r"\*[^*\n]*\*", " ", text)          # *narration* (on one line)
        text = TAG.sub(" ", text)                           # [tags]
        text = text.replace("*", "")
        text = re.sub(r"[ \t]{2,}", " ", text)
        text = re.sub(r" +([!?.,;:])", r"\1", text)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return "\n".join(line.strip() for line in text.split("\n")).strip()
