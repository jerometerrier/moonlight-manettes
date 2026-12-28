#!/usr/bin/env python3
"""Fenêtre pour manettes_xbox.py : démarre le programme, montre les manettes
et change de profil à la volée. À lancer sans sudo : python3 interface.py"""
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import tkinter as tk

from manettes_xbox import WII_H_PROFILES

try:
    import qrcode
    from telephones import PhoneServer
except ImportError:
    PhoneServer = None  # les téléphones sont facultatifs

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.expanduser("~/.config/manettes_xbox.json")
BG, PANEL, FG, DIM = "#1d2129", "#2b313c", "#f2f4f7", "#aab2bf"
ACCENT, HOVER, ERROR = "#2f6fdb", "#3a4250", "#ff9b8f"


def load_config():
    """Profil choisi, et code secret de l'adresse pour les téléphones."""
    try:
        with open(CONFIG) as f:
            saved = json.load(f)
        profile, code = saved.get("profil"), saved.get("code")
    except (OSError, ValueError, AttributeError):
        profile = code = None
    return {"profil": profile if profile in WII_H_PROFILES else "ab",
            "code": code if isinstance(code, str) and len(code) >= 8
            and code.isalnum() else secrets.token_hex(5)}


def save_config(config):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                          0o600), "w") as f:
            json.dump(config, f)
    except OSError:
        pass


def root_prefix():
    """sudo s'il ne demande pas de mot de passe, sinon fenêtre pkexec."""
    if os.geteuid() == 0:
        return []
    if shutil.which("sudo") and subprocess.run(
            ["sudo", "-n", "true"], capture_output=True).returncode == 0:
        return ["sudo", "-n"]
    return ["pkexec"]


def moonlight_command():
    if shutil.which("moonlight-qt"):
        return ["moonlight-qt"]
    if shutil.which("flatpak"):
        return ["flatpak", "run", "com.moonlight_stream.Moonlight"]
    return None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Manettes Moonlight")
        self.configure(bg=BG, padx=24, pady=20)
        self.resizable(False, False)
        self.lines, self.proc, self.last_text = queue.Queue(), None, ""
        self.write_lock, self.phones = threading.Lock(), None
        self.config_data = load_config()
        save_config(self.config_data)
        self.profile = tk.StringVar(value=self.config_data["profil"])
        self.left = tk.Frame(self, bg=BG)
        self.left.pack(side="left", fill="y")
        self.right = tk.Frame(self, bg=BG)
        self.right.pack(side="left", fill="y", padx=(24, 0))

        self.heading(self.left, "Manettes connectées")
        self.pads = tk.Frame(self.left, bg=PANEL, padx=14, pady=8)
        self.shown, self.state = None, {"manettes": [], "telephones": {}}
        self.pads.pack(fill="x", pady=(6, 18))

        self.heading(self.left, "Wiimote à l'horizontale")
        self.choices = {}
        for name, (label, _) in WII_H_PROFILES.items():
            self.choices[name] = tk.Radiobutton(
                self.left, text=label, value=name, variable=self.profile,
                command=self.change_profile, indicatoron=False, bg=PANEL,
                fg=FG, selectcolor=ACCENT,
                activeforeground=FG, font=("Sans", 14), pady=12,
                relief="flat", bd=0, highlightthickness=2,
                highlightbackground=BG, highlightcolor=FG)
            self.choices[name].pack(fill="x", pady=(6, 0))
        self.color_choices()

        self.button = tk.Button(
            self.left, text="Ouvrir Moonlight", command=self.open_moonlight,
            font=("Sans", 14, "bold"), bg=FG, fg=BG, pady=10, relief="flat",
            highlightthickness=2, highlightbackground=BG,
            highlightcolor=ACCENT)
        self.button.pack(fill="x", pady=(20, 8))
        self.status = tk.Label(self.left, bg=BG, fg=DIM, font=("Sans", 11),
                               wraplength=400, justify="left", anchor="w")
        self.status.pack(fill="x")
        self.show_pads()
        self.start()
        self.start_phones()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)

    def color_choices(self):
        """Au survol, seul le profil actif reste bleu."""
        for name, choice in self.choices.items():
            choice.config(activebackground=ACCENT
                          if name == self.profile.get() else HOVER)

    def start_phones(self):
        self.heading(self.right, "Téléphones")
        error = None
        if PhoneServer is None:
            error = "Relance ./installer.sh pour les activer."
        else:
            self.phones = PhoneServer(self.config_data["code"], self.send)
            if self.phones.start():
                self.phones = None
                error = "Indisponibles : le port 8770 est déjà utilisé."
        if error:
            tk.Label(self.right, text=error, bg=BG, fg=ERROR, justify="left",
                     font=("Sans", 11), wraplength=230).pack(pady=(6, 0))
            return
        url = self.phones.url
        code = qrcode.QRCode(border=4)
        code.add_data(url)
        code.make()
        grid = code.get_matrix()
        size = max(3, 230 // len(grid))
        canvas = tk.Canvas(self.right, width=size * len(grid),
                           height=size * len(grid), bg="white",
                           highlightthickness=0)
        for y, row in enumerate(grid):
            for x, dark in enumerate(row):
                if dark:
                    canvas.create_rectangle(
                        x * size, y * size, (x + 1) * size, (y + 1) * size,
                        fill="black", width=0)
        canvas.pack(pady=(6, 10), anchor="w")
        tk.Label(self.right, text="Scanne avec l'appareil photo.\n"
                 "Même réseau que le Pi.", bg=BG, fg=FG, font=("Sans", 12),
                 justify="left", anchor="w").pack(fill="x")
        tk.Label(self.right, text=url.replace("http://", ""), bg=BG, fg=DIM,
                 font=("Sans", 10), justify="left", anchor="w",
                 wraplength=230).pack(fill="x", pady=(8, 0))

    def send(self, line):
        """Une ligne de commande vers le programme (plusieurs fils)."""
        with self.write_lock:
            try:
                self.proc.stdin.write(line + "\n")
                self.proc.stdin.flush()
            except (AttributeError, OSError, ValueError):
                pass  # programme arrêté : déjà signalé à l'écran

    def heading(self, parent, text):
        tk.Label(parent, text=text, bg=BG, fg=DIM, font=("Sans", 12),
                 anchor="w").pack(fill="x")

    def say(self, text, error=False):
        self.status.config(text=text, fg=ERROR if error else DIM)

    def show_pads(self):
        """Une ligne par joueur, avec un bouton pour les téléphones."""
        slots = {n: int(k) for k, n in self.state["telephones"].items()}
        rows = []
        for number, pad in enumerate(self.state["manettes"], 1):
            slot = slots.get(number)
            asleep = False
            if slot and self.phones:
                asleep = self.phones.asleep(slot)
                pad = self.phones.label(slot) + (
                    " (en veille)" if asleep else "")
            rows.append(("Joueur %d : %s" % (number, pad), slot, asleep))
        if not rows:
            rows = [("Aucune manette.", None, False),
                    ("Allume ou branche-en une.", None, False)]
        if rows == self.shown:
            return
        self.shown = rows
        for child in self.pads.winfo_children():
            child.destroy()
        self.pads.columnconfigure(0, weight=1)
        for i in range(max(4, len(rows))):
            text, slot, asleep = (rows[i] if i < len(rows)
                                  else ("", None, False))
            self.pads.rowconfigure(i, minsize=34)
            tk.Label(self.pads, text=text, bg=PANEL, fg=FG, width=30,
                     font=("Sans", 13), anchor="w").grid(
                         row=i, column=0, sticky="w")
            if slot:
                if not asleep:
                    self.row_button("Faire vibrer", self.phones.buzz, slot,
                                    i, 1)
                self.row_button("Déconnecter", self.phones.disconnect, slot,
                                i, 2)

    def row_button(self, text, action, slot, row, column):
        tk.Button(self.pads, text=text, bg=HOVER, fg=FG,
                  activebackground=ACCENT, activeforeground=FG,
                  font=("Sans", 10), relief="flat", bd=0, padx=8, pady=2,
                  highlightthickness=2, highlightbackground=PANEL,
                  highlightcolor=FG, command=lambda: action(slot),
                  ).grid(row=row, column=column, sticky="e", padx=(4, 0))

    def start(self):
        command = root_prefix() + [
            sys.executable, os.path.join(HERE, "manettes_xbox.py"),
            "--interface", "--profil", self.profile.get()]
        try:
            self.proc = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError as err:
            self.say("Impossible de démarrer : %s" % err, error=True)
            return
        self.say("Laisse cette fenêtre ouverte pendant que tu joues.")
        threading.Thread(target=self.reader, daemon=True).start()

    def reader(self):
        for line in self.proc.stdout:
            self.lines.put(line.strip())
        self.lines.put(None)

    def poll(self):
        while not self.lines.empty():
            line = self.lines.get()
            if line is None:
                self.state = {"manettes": [], "telephones": {}}
                self.say("Le programme s'est arrêté. " + self.last_text,
                         error=True)
            elif line.startswith("@"):
                self.state = json.loads(line[1:])
                if self.phones:
                    self.phones.update_players(self.state["telephones"])
            elif line:
                self.last_text = line
        self.show_pads()
        self.after(100, self.poll)

    def change_profile(self):
        self.color_choices()
        self.config_data["profil"] = self.profile.get()
        save_config(self.config_data)
        self.send("profil " + self.profile.get())

    def open_moonlight(self):
        command = moonlight_command()
        if command is None:
            self.say("Moonlight est introuvable sur ce Pi.", error=True)
            return
        subprocess.Popen(command, start_new_session=True)

    def close(self):
        if self.proc:
            try:
                with self.write_lock:
                    self.proc.stdin.close()  # demande l'arrêt propre
                self.proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
