#!/usr/bin/env python3
"""Fenêtre pour manettes_xbox.py : démarre le programme, montre les manettes
et change de profil à la volée. À lancer sans sudo : python3 interface.py"""
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk

from manettes_xbox import WII_H_PROFILES

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.expanduser("~/.config/manettes_xbox.json")
BG, PANEL, FG, DIM = "#1d2129", "#2b313c", "#f2f4f7", "#aab2bf"
ACCENT, HOVER, ERROR = "#2f6fdb", "#3a4250", "#ff9b8f"


def load_profile():
    try:
        with open(CONFIG) as f:
            name = json.load(f)["profil"]
        return name if name in WII_H_PROFILES else "ab"
    except (OSError, ValueError, KeyError, TypeError):
        return "ab"


def save_profile(name):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump({"profil": name}, f)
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
        self.profile = tk.StringVar(value=load_profile())

        self.heading("Manettes connectées")
        self.pads = tk.Label(self, bg=PANEL, fg=FG, font=("Sans", 13),
                             justify="left", anchor="nw", padx=14, pady=12,
                             width=38, height=4)
        self.pads.pack(fill="x", pady=(6, 18))

        self.heading("Wiimote à l'horizontale")
        self.choices = {}
        for name, (label, _) in WII_H_PROFILES.items():
            self.choices[name] = tk.Radiobutton(
                self, text=label, value=name, variable=self.profile,
                command=self.change_profile, indicatoron=False, bg=PANEL,
                fg=FG, selectcolor=ACCENT,
                activeforeground=FG, font=("Sans", 14), pady=12,
                relief="flat", bd=0, highlightthickness=2,
                highlightbackground=BG, highlightcolor=FG)
            self.choices[name].pack(fill="x", pady=(6, 0))
        self.color_choices()

        self.button = tk.Button(
            self, text="Ouvrir Moonlight", command=self.open_moonlight,
            font=("Sans", 14, "bold"), bg=FG, fg=BG, pady=10, relief="flat",
            highlightthickness=2, highlightbackground=BG,
            highlightcolor=ACCENT)
        self.button.pack(fill="x", pady=(20, 8))
        self.status = tk.Label(self, bg=BG, fg=DIM, font=("Sans", 11),
                               wraplength=400, justify="left", anchor="w")
        self.status.pack(fill="x")
        self.show_pads([])
        self.start()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)

    def color_choices(self):
        """Au survol, seul le profil actif reste bleu."""
        for name, choice in self.choices.items():
            choice.config(activebackground=ACCENT
                          if name == self.profile.get() else HOVER)

    def heading(self, text):
        tk.Label(self, text=text, bg=BG, fg=DIM, font=("Sans", 12),
                 anchor="w").pack(fill="x")

    def say(self, text, error=False):
        self.status.config(text=text, fg=ERROR if error else DIM)

    def show_pads(self, pads):
        self.pads.config(
            text="\n".join("Joueur %d : %s" % (i, p)
                           for i, p in enumerate(pads, 1))
            or "Aucune manette.\nAllume ou branche-en une.",
            height=max(4, len(pads)))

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
                self.show_pads([])
                self.say("Le programme s'est arrêté. " + self.last_text,
                         error=True)
            elif line.startswith("@"):
                self.show_pads(json.loads(line[1:])["manettes"])
            elif line:
                self.last_text = line
        self.after(100, self.poll)

    def change_profile(self):
        self.color_choices()
        save_profile(self.profile.get())
        try:
            self.proc.stdin.write(self.profile.get() + "\n")
            self.proc.stdin.flush()
        except (AttributeError, OSError, ValueError):
            pass  # programme arrêté : déjà signalé à l'écran

    def open_moonlight(self):
        command = moonlight_command()
        if command is None:
            self.say("Moonlight est introuvable sur ce Pi.", error=True)
            return
        subprocess.Popen(command, start_new_session=True)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()  # demande l'arrêt propre
                self.proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
