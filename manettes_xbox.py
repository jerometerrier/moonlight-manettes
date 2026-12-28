#!/usr/bin/env python3
"""Présente chaque Wiimote (+ Nunchuk) et chaque SideWinder Freestyle Pro
comme une manette Xbox 360 virtuelle, pour Moonlight sur Raspberry Pi OS.

Tant qu'il tourne, les manettes d'origine sont masquées aux autres
programmes ; elles redeviennent visibles quand il s'arrête.

À lancer en root, avant Moonlight : sudo python3 manettes_xbox.py

Options : --profil ab|xy   profil de la Wiimote à l'horizontale
          --interface      piloté par interface.py (entrée/sortie standard)
"""
import argparse
import json
import os
import select
import signal
import socket
import stat
import subprocess
import sys
import time

from evdev import AbsInfo, InputDevice, UInput, ecodes as e, list_devices

KEY, ABS = e.EV_KEY, e.EV_ABS

# ---- Correspondances des boutons (à modifier selon les goûts) ----
WII_BUTTONS = {
    e.BTN_A: (KEY, e.BTN_SOUTH),          # A -> A
    e.BTN_B: (KEY, e.BTN_EAST),           # B -> B
    e.BTN_1: (KEY, e.BTN_NORTH),          # 1 -> X
    e.BTN_2: (KEY, e.BTN_WEST),           # 2 -> Y
    e.BTN_C: (KEY, e.BTN_TL),             # C -> LB
    e.BTN_Z: (KEY, e.BTN_TR),             # Z -> RB
    e.KEY_PREVIOUS: (KEY, e.BTN_SELECT),  # - -> Select
    e.KEY_NEXT: (KEY, e.BTN_START),       # + -> Start
    e.BTN_MODE: (KEY, e.BTN_MODE),        # Home -> bouton Xbox
}
WII_DPAD = {
    e.KEY_LEFT: (e.ABS_HAT0X, -1), e.KEY_RIGHT: (e.ABS_HAT0X, 1),
    e.KEY_UP: (e.ABS_HAT0Y, -1), e.KEY_DOWN: (e.ABS_HAT0Y, 1),
}
# Wiimote seule, tenue à l'horizontale (croix à gauche).
# Pour ajouter un profil, copier un bloc : l'interface le proposera.
WII_H_COMMON = {
    e.KEY_PREVIOUS: (KEY, e.BTN_SELECT),  # - -> Select
    e.KEY_NEXT: (KEY, e.BTN_START),       # + -> Start
    e.BTN_MODE: (KEY, e.BTN_MODE),        # Home -> bouton Xbox
}
WII_H_PROFILES = {
    "ab": ("1 = A, 2 = B  (A = X, B = Y)", {
        e.BTN_1: (KEY, e.BTN_SOUTH), e.BTN_2: (KEY, e.BTN_EAST),
        e.BTN_A: (KEY, e.BTN_NORTH), e.BTN_B: (KEY, e.BTN_WEST),
        **WII_H_COMMON}),
    "xy": ("1 = X, 2 = Y  (A = A, B = B)", {
        e.BTN_1: (KEY, e.BTN_NORTH), e.BTN_2: (KEY, e.BTN_WEST),
        e.BTN_A: (KEY, e.BTN_SOUTH), e.BTN_B: (KEY, e.BTN_EAST),
        **WII_H_COMMON}),
}
WII_H_DPAD = {
    e.KEY_UP: (e.ABS_HAT0X, -1), e.KEY_DOWN: (e.ABS_HAT0X, 1),
    e.KEY_RIGHT: (e.ABS_HAT0Y, -1), e.KEY_LEFT: (e.ABS_HAT0Y, 1),
}
# À l'horizontale il n'y a pas de LB/RB : ces trois touches ensemble
# envoient Start+Select+LB+RB, le raccourci Moonlight pour quitter.
WII_H_QUIT = {e.KEY_PREVIOUS, e.KEY_NEXT, e.BTN_MODE}
# SideWinder : par numéro de bouton, comme dans jstest
SIDEWINDER_BUTTONS = {
    0: (KEY, e.BTN_SOUTH),   # A
    1: (KEY, e.BTN_EAST),    # B
    2: (ABS, e.ABS_Z),       # C -> LT
    3: (KEY, e.BTN_NORTH),   # X
    4: (KEY, e.BTN_WEST),    # Y
    5: (ABS, e.ABS_RZ),      # Z -> RT
    6: (KEY, e.BTN_TL),      # gâchette gauche -> LB
    7: (KEY, e.BTN_TR),      # gâchette droite -> RB
    8: (KEY, e.BTN_START),   # Start
    9: (KEY, e.BTN_SELECT),  # 10e bouton -> Select
}
NUNCHUK_MAX = 95
NUNCHUK_DEADZONE = 8


def press(target, value):
    kind, code = target
    return kind, code, (value if kind == KEY else 255 * value)


class Wiimote:
    label = "Wiimote"
    profile = "ab"  # commun à toutes les Wiimotes

    def describe(self):
        return "Wiimote + Nunchuk" if self.nunchuk else "Wiimote horizontale"

    def __init__(self):
        self.nunchuk = False
        self.reset()

    def add(self, dev):
        if dev.name.endswith("Nunchuk"):
            self.nunchuk = True
            self.reset()
            print("  Nunchuk branché : mode normal", flush=True)

    def remove(self, dev):
        if dev.name.endswith("Nunchuk"):
            self.nunchuk = False
            print("  Nunchuk retiré : mode horizontal", flush=True)

    def reset(self):
        self.held = set()
        self.quitting = False

    @staticmethod
    def scale(value):
        if abs(value) < NUNCHUK_DEADZONE:
            return 0
        return int(max(-1.0, min(1.0, value / NUNCHUK_MAX)) * 32767)

    def translate(self, ev):
        if ev.type == KEY and ev.value in (0, 1):
            buttons = (WII_BUTTONS if self.nunchuk
                       else WII_H_PROFILES[self.profile][1])
            dpad = WII_DPAD if self.nunchuk else WII_H_DPAD
            (self.held.add if ev.value else self.held.discard)(ev.code)
            if ev.code in dpad:
                axis = dpad[ev.code][0]
                return [(ABS, axis, sum(d for k, (a, d) in dpad.items()
                                        if a == axis and k in self.held))]
            out = []
            if ev.code in buttons:
                out.append(press(buttons[ev.code], ev.value))
            quitting = not self.nunchuk and WII_H_QUIT <= self.held
            if quitting != self.quitting:
                self.quitting = quitting
                if quitting:
                    out.append((KEY, e.BTN_MODE, 0))
                out += [(KEY, e.BTN_TL, int(quitting)),
                        (KEY, e.BTN_TR, int(quitting))]
            return out
        elif ev.type == ABS:
            # Le pilote Linux range le stick du Nunchuk dans HAT0X / HAT0Y
            if ev.code == e.ABS_HAT0X:
                return [(ABS, e.ABS_X, self.scale(ev.value))]
            if ev.code == e.ABS_HAT0Y:
                return [(ABS, e.ABS_Y, -self.scale(ev.value))]
        return []


class SideWinder:
    """Capteur coupé : la croix arrive en X/Y, à fond ou au centre.
    Capteur actif : la croix arrive en HAT0, l'inclinaison en X/Y."""
    label = "SideWinder"

    def describe(self):
        return self.label

    HATS = {e.ABS_X: e.ABS_HAT0X, e.ABS_Y: e.ABS_HAT0Y}

    def __init__(self):
        self.buttons, self.ranges = {}, {}
        self.reset()

    def reset(self):
        self.tilt = False
        self.pos = {e.ABS_X: 0.0, e.ABS_Y: 0.0}

    def remove(self, dev):
        pass

    def add(self, dev):
        caps = dev.capabilities()
        keys = sorted(c for c in caps.get(KEY, []) if c >= e.BTN_JOYSTICK)
        self.buttons = {c: SIDEWINDER_BUTTONS[i] for i, c in enumerate(keys)
                        if i in SIDEWINDER_BUTTONS}
        self.ranges = {c: (i.min, i.max) for c, i in caps.get(ABS, [])
                       if c in self.HATS}

    def translate(self, ev):
        if ev.type == KEY and ev.value in (0, 1) and ev.code in self.buttons:
            return [press(self.buttons[ev.code], ev.value)]
        if ev.type != ABS:
            return []
        if ev.code in (e.ABS_HAT0X, e.ABS_HAT0Y):
            return [(ABS, ev.code, ev.value)]
        if ev.code not in self.ranges:
            return []
        low, high = self.ranges[ev.code]
        pos = (ev.value - low) / (high - low) * 2 - 1
        snapped = next((s for s in (-1, 0, 1) if abs(pos - s) < 0.03), None)
        self.pos[ev.code] = pos if snapped is None else float(snapped)
        out = []
        if snapped is None and not self.tilt:
            self.tilt = True
            out += [(ABS, h, 0) for h in self.HATS.values()]
        elif self.tilt and not any(self.pos.values()):
            self.tilt = False
            out += [(ABS, a, 0) for a in self.HATS]
        if self.tilt:
            out.append((ABS, ev.code, int(self.pos[ev.code] * 32767)))
        else:
            out.append((ABS, self.HATS[ev.code], int(self.pos[ev.code])))
        return out


class Phone:
    """Téléphone : l'état complet arrive de interface.py à chaque changement.

    Valeurs : boutons (masque), croix x y, stick gauche x y,
    stick droit x y, LT, RT."""
    BUTTONS = (e.BTN_SOUTH, e.BTN_EAST, e.BTN_NORTH, e.BTN_WEST,
               e.BTN_TL, e.BTN_TR, e.BTN_SELECT, e.BTN_START, e.BTN_MODE,
               e.BTN_THUMBL, e.BTN_THUMBR)
    AXES = ((e.ABS_HAT0X, -1, 1), (e.ABS_HAT0Y, -1, 1),
            (e.ABS_X, -32767, 32767), (e.ABS_Y, -32767, 32767),
            (e.ABS_RX, -32767, 32767), (e.ABS_RY, -32767, 32767),
            (e.ABS_Z, 0, 255), (e.ABS_RZ, 0, 255))

    def describe(self):
        return "Téléphone"

    def translate_state(self, values):
        mask, *axes = values
        if len(axes) != len(self.AXES):
            raise ValueError("état incomplet")
        return ([(KEY, c, mask >> i & 1) for i, c in enumerate(self.BUTTONS)]
                + [(ABS, c, max(low, min(high, v)))
                   for (c, low, high), v in zip(self.AXES, axes)])


def identify(dev):
    if dev.name in ("Nintendo Wii Remote", "Nintendo Wii Remote Nunchuk"):
        return Wiimote
    if (dev.info.vendor, dev.info.product) == (0x045E, 0x000E):
        return SideWinder
    return None


def physical_id(path):
    """Même valeur pour une Wiimote et le Nunchuk branché dessus."""
    node = os.path.realpath(
        "/sys/class/input/%s/device" % os.path.basename(path))
    return os.path.dirname(os.path.dirname(node))


NEUTRAL = ([(KEY, c, 0) for c in (
    e.BTN_SOUTH, e.BTN_EAST, e.BTN_NORTH, e.BTN_WEST, e.BTN_TL, e.BTN_TR,
    e.BTN_SELECT, e.BTN_START, e.BTN_MODE, e.BTN_THUMBL, e.BTN_THUMBR)]
    + [(ABS, c, 0) for c in (
        e.ABS_X, e.ABS_Y, e.ABS_Z, e.ABS_RX, e.ABS_RY, e.ABS_RZ,
        e.ABS_HAT0X, e.ABS_HAT0Y)])


def make_pad():
    stick = AbsInfo(0, -32768, 32767, 16, 128, 0)
    trigger = AbsInfo(0, 0, 255, 0, 0, 0)
    hat = AbsInfo(0, -1, 1, 0, 0, 0)
    shape = {e.ABS_Z: trigger, e.ABS_RZ: trigger,
             e.ABS_HAT0X: hat, e.ABS_HAT0Y: hat}
    return UInput({
        KEY: [c for t, c, _ in NEUTRAL if t == KEY],
        ABS: [(c, shape.get(c, stick)) for t, c, _ in NEUTRAL if t == ABS],
    }, name="Microsoft X-Box 360 pad", vendor=0x045E, product=0x028E,
        version=0x0114, bustype=e.BUS_USB)


class Player:
    def __init__(self, model):
        self.model, self.pad, self.fds = model, make_pad(), set()

    def send(self, events):
        for ev in events:
            self.pad.write(*ev)
        self.pad.syn()


HIDDEN = {}  # chemin -> (numéro de périphérique, droits d'origine)


def hide(path):
    """Réserve le périphérique à root : Moonlight ne peut plus l'ouvrir."""
    try:
        st = os.stat(path)
        HIDDEN[path] = (st.st_rdev, stat.S_IMODE(st.st_mode))
        os.chmod(path, 0o600)
    except OSError:
        HIDDEN.pop(path, None)


def unhide(path):
    rdev, mode = HIDDEN.pop(path, (None, None))
    try:
        if rdev is not None and os.stat(path).st_rdev == rdev:
            os.chmod(path, mode)
    except OSError:
        pass  # manette débranchée : rien à rétablir


IGNORED = {}  # périphériques déjà examinés, qui ne sont pas des manettes


def fingerprint(path):
    try:
        return os.stat(path).st_ctime_ns
    except OSError:
        return None


def scan(devices, players):
    known = {d.path for d in devices.values()}
    for path in list_devices():
        mark = fingerprint(path)
        if path in known or (mark and IGNORED.get(path) == mark):
            continue
        try:
            dev = InputDevice(path)
        except OSError:
            continue
        kind = identify(dev)
        if kind is None:
            IGNORED[path] = mark
            dev.close()
            continue
        try:
            dev.grab()  # sinon la croix de la Wiimote sert aussi de clavier
        except OSError:
            dev.close()
            continue
        hide(path)
        pid = physical_id(path)
        if pid not in players:
            players[pid] = Player(kind())
            print("Nouvelle manette :", kind.label,
                  "(%d au total)" % len(players), flush=True)
        players[pid].model.add(dev)
        players[pid].send(NEUTRAL)  # repart de zéro si le mode change
        players[pid].fds.add(dev.fd)
        devices[dev.fd] = dev
        print("  détecté :", dev.name, flush=True)


def drop(fd, devices, players):
    dev = devices.pop(fd)
    unhide(dev.path)
    print("Déconnecté :", dev.name, flush=True)
    pid = next(p for p, pl in players.items() if fd in pl.fds)
    player = players[pid]
    player.fds.discard(fd)
    player.model.remove(dev)
    player.model.reset()
    player.send(NEUTRAL)  # évite une touche ou un stick bloqué
    if not player.fds:
        player.pad.close()
        del players[pid]
    dev.close()


def set_profile(name, players):
    if name not in WII_H_PROFILES or name == Wiimote.profile:
        return
    Wiimote.profile = name
    for player in players.values():
        if isinstance(player.model, Wiimote):
            player.model.reset()
            player.send(NEUTRAL)  # évite un bouton resté enfoncé
    print("Profil :", WII_H_PROFILES[name][0], flush=True)


def handle_line(line, players):
    """Commandes de interface.py : « profil xy », « tel 1 on|off|<état> »."""
    words = line.split()
    if len(words) == 2 and words[0] == "profil":
        set_profile(words[1], players)
    elif len(words) >= 3 and words[0] == "tel":
        key = ("tel", words[1])
        if words[2] == "on":
            if key not in players:
                players[key] = Player(Phone())
                players[key].send(NEUTRAL)
        elif key not in players:
            return
        elif words[2] == "off":
            players[key].send(NEUTRAL)
            players.pop(key).pad.close()
        else:
            try:
                events = players[key].model.translate_state(
                    [int(w) for w in words[2:]])
            except ValueError:
                return
            players[key].send(events)


def main(interface=False):
    devices, players, last, shown = {}, {}, None, None
    stdin = sys.stdin.fileno() if interface else None
    pending = b""
    print("En attente de manettes...", flush=True)
    while True:
        if last is None or time.monotonic() - last > 2:
            scan(devices, players)
            last = time.monotonic()
        if interface:
            state = {"manettes": [p.model.describe()
                                  for p in players.values()],
                     "telephones": {k[1]: i for i, k in enumerate(players, 1)
                                    if k[0] == "tel"},
                     "profil": Wiimote.profile}
            if state != shown:
                shown = state
                print("@" + json.dumps(state), flush=True)
        watched = list(devices) + ([stdin] if interface else [])
        for fd in select.select(watched, [], [], 1)[0]:
            if fd == stdin:
                data = os.read(stdin, 4096)
                if not data:
                    return  # interface fermée
                *lines, pending = (pending + data).split(b"\n")
                for line in lines:
                    handle_line(line.decode(errors="ignore"), players)
                continue
            player = next(p for p in players.values() if fd in p.fds)
            try:
                events = list(devices[fd].read())
            except BlockingIOError:
                continue
            except OSError:
                drop(fd, devices, players)
                continue
            for ev in events:
                out = player.model.translate(ev)
                if out:
                    player.send(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--profil", choices=WII_H_PROFILES, default="ab")
    parser.add_argument("--interface", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0:
        sys.exit("À lancer avec sudo : sudo python3 manettes_xbox.py")
    lock = socket.socket(socket.AF_UNIX)
    try:
        lock.bind("\0manettes_xbox")
    except OSError:
        sys.exit("Le programme tourne déjà : ferme l'autre d'abord.")
    try:
        subprocess.run(["modprobe", "uinput"], check=False)
    except FileNotFoundError:
        pass
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    Wiimote.profile = args.profil
    try:
        main(args.interface)
    except KeyboardInterrupt:
        pass
    finally:
        for hidden in list(HIDDEN):
            unhide(hidden)
