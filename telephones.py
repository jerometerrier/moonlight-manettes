"""Petit serveur web : transforme les téléphones en manettes.

Tourne sans droits root, dans interface.py. Il transmet l'état de chaque
téléphone au programme principal, une ligne de texte par changement.
"""
import asyncio
import hmac
import json
import os
import re
import socket
import threading

from aiohttp import WSMsgType, web

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "telephone.html")
PORT = 8770
MAX_PHONES = 4
GRACE = 30 * 60  # place gardée (secondes) pour un téléphone en veille
NEUTRAL = "0 0 0 0 0 0 0 0 0"
NAME_MAX = 14
STATE = re.compile(r"-?\d{1,5}(?: -?\d{1,5}){8}")


def local_address():
    """Adresse du Pi sur le réseau de la maison (n'envoie rien)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return socket.gethostname() + ".local"


def clean(name):
    """Prénom saisi sur le téléphone : texte simple et court."""
    return " ".join("".join(c if c.isprintable() else " "
                            for c in name).split())[:NAME_MAX].strip()


def device_name(address, agent):
    """Nom donné par la box s'il existe, sinon le type d'appareil."""
    try:
        host = socket.gethostbyaddr(address)[0].split(".")[0]
    except OSError:
        host = ""
    if host and not host.isdigit() and host != "localhost":
        return clean(host)
    for kind in ("iPhone", "iPad", "Android"):
        if kind in agent:
            return kind
    return "Téléphone"


class PhoneServer:
    def __init__(self, token, send, port=PORT):
        self.token, self.send, self.port = token, send, port
        self.slots = {}    # identifiant du téléphone -> numéro
        self.sockets = {}  # numéro -> connexion en cours
        self.timers = {}   # numéro -> suppression programmée
        self.players = {}  # numéro -> numéro de joueur
        self.names = {}    # numéro -> prénom saisi sur le téléphone
        self.devices = {}  # numéro -> nom de l'appareil
        self.loop = asyncio.new_event_loop()
        self.ready, self.error = threading.Event(), None

    @property
    def url(self):
        return "http://%s:%d/%s" % (local_address(), self.port, self.token)

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        self.ready.wait(10)
        return self.error

    def _run(self):
        asyncio.set_event_loop(self.loop)
        app = web.Application()
        app.router.add_get("/{token}", self.page)
        app.router.add_get("/{token}/ws", self.socket)
        runner = web.AppRunner(app, access_log=None)
        try:
            self.loop.run_until_complete(runner.setup())
            self.loop.run_until_complete(
                web.TCPSite(runner, "0.0.0.0", self.port).start())
        except OSError as err:
            self.error = err
            self.ready.set()
            return
        self.ready.set()
        self.loop.run_forever()

    def check(self, request):
        if not hmac.compare_digest(request.match_info["token"].encode(),
                                   self.token.encode()):
            raise web.HTTPNotFound()

    async def page(self, request):
        self.check(request)
        return web.FileResponse(PAGE, headers={"Cache-Control": "no-cache"})

    def slot_for(self, phone):
        if phone not in self.slots:
            free = set(range(1, MAX_PHONES + 1)) - set(self.slots.values())
            if free:
                self.slots[phone] = min(free)
            elif self.timers:
                # Complet : prend la place du téléphone en veille
                # depuis le plus longtemps
                slot = next(iter(self.timers))
                del self.slots[self.phone_in(slot)]
                self.slots[phone] = slot
            else:
                return None
        return self.slots[phone]

    def phone_in(self, slot):
        return next((p for p, s in self.slots.items() if s == slot), None)

    def disconnect(self, slot):
        """Appelé par la fenêtre : libère la place tout de suite."""
        async def apply():
            phone = self.phone_in(slot)
            if phone is None:
                return
            if slot in self.timers:
                self.timers[slot].cancel()
            ws = self.sockets.pop(slot, None)
            self.forget(phone, slot)
            if ws is not None:
                try:
                    await ws.send_str(json.dumps({"deconnecte": True}))
                    await ws.close()
                except (ConnectionError, RuntimeError):
                    pass
        asyncio.run_coroutine_threadsafe(apply(), self.loop)

    def label(self, slot):
        return self.names.get(slot) or self.devices.get(slot) or "Téléphone"

    def buzz(self, slot):
        """Appelé par la fenêtre : fait vibrer et clignoter le téléphone."""
        async def apply():
            ws = self.sockets.get(slot)
            if ws is not None:
                try:
                    await ws.send_str(json.dumps({"vibre": True}))
                except (ConnectionError, RuntimeError):
                    pass
        asyncio.run_coroutine_threadsafe(apply(), self.loop)

    async def find_device(self, slot, ws, request):
        name = await self.loop.run_in_executor(
            None, device_name, request.remote or "",
            request.headers.get("User-Agent", ""))
        if self.sockets.get(slot) is ws:
            self.devices[slot] = name

    def asleep(self, slot):
        return slot in self.timers

    async def socket(self, request):
        self.check(request)
        ws = web.WebSocketResponse(heartbeat=5, max_msg_size=1024)
        await ws.prepare(request)
        phone = request.query.get("id", "")[:40]
        slot = self.slot_for(phone) if phone else None
        if slot is None:
            await ws.send_str(json.dumps({"plein": True}))
            await ws.close()
            return ws
        if slot in self.timers:
            self.timers.pop(slot).cancel()
        old, self.sockets[slot] = self.sockets.get(slot), ws
        if old is not None:
            await old.close()
        self.names[slot] = clean(request.query.get("nom", "")[:100])
        self.devices.pop(slot, None)
        search = self.loop.create_task(self.find_device(slot, ws, request))
        self.send("tel %d on" % slot)
        await self.tell(slot)
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT \
                        or self.sockets.get(slot) is not ws:
                    continue
                if STATE.fullmatch(msg.data):
                    self.send("tel %d %s" % (slot, msg.data))
                elif msg.data.startswith("nom "):
                    self.names[slot] = clean(msg.data[4:])
        finally:
            search.cancel()
            if self.sockets.get(slot) is ws:
                del self.sockets[slot]
                self.send("tel %d %s" % (slot, NEUTRAL))  # relâche tout
                self.timers[slot] = self.loop.call_later(
                    GRACE, self.forget, phone, slot)
        return ws

    def forget(self, phone, slot):
        self.timers.pop(slot, None)
        self.slots.pop(phone, None)
        self.players.pop(slot, None)
        self.names.pop(slot, None)
        self.devices.pop(slot, None)
        self.send("tel %d off" % slot)

    async def tell(self, slot):
        ws = self.sockets.get(slot)
        if ws is not None and slot in self.players:
            try:
                await ws.send_str(json.dumps({"joueur": self.players[slot]}))
            except (ConnectionError, RuntimeError):
                pass

    def update_players(self, players):
        """Appelé par la fenêtre quand la liste des joueurs change."""
        async def apply():
            self.players = {int(k): v for k, v in players.items()}
            for slot in list(self.sockets):
                await self.tell(slot)
        asyncio.run_coroutine_threadsafe(apply(), self.loop)
