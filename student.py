import math
import time
import tkinter as tk

from client import Connection

PURPLE = "#6a1b9a"
NAVY = "#1f1b4d"
LIGHT = "#f3f3f3"
RED = "#d01c38"
GREEN = "#26890c"

COLORS = ["#d01c38", "#1560bd", "#d99a00", "#2a8a14"]
BRIGHT = ["#ff3355", "#2f80ff", "#ffc21a", "#3ed01f"]
FADED = ["#e8a9b3", "#a9c3e6", "#ecd9a3", "#b3d6a9"]
SHAPES = ["▲", "◆", "●", "■"]

ERRORS = {
    "no_room": "No room has that code.",
    "room_locked": "That quiz has already started.",
    "name_taken": "That nickname is already taken.",
    "bad_name": "Please type a nickname.",
    "no_question": "Too late! That question already ended.",
}


def label(parent, size, bg=PURPLE, fg="white"):
    return tk.Label(parent, bg=bg, fg=fg, font=("Arial", size, "bold"))


class Student:
    def __init__(self, root):
        self.root = root
        self.conn = None
        self.name = ""
        self.open = False
        self.choice = None
        self.deadline = None
        self.seconds = 20
        self.screen = None

        root.title("Kahost - Student")
        root.geometry("720x540")
        root.resizable(False, False)

        self.join = self.build_join()
        self.lobby = self.build_lobby()
        self.question = self.build_question()
        self.end = self.build_end()
        self.notice = self.build_notice()

        self.handlers = {
            "OK": self.on_ok,
            "ERROR": self.on_error,
            "LOBBY_UPDATE": self.on_lobby,
            "QUESTION": self.on_question,
            "RESULT": self.on_result,
            "LEADERBOARD": self.on_leaderboard,
            "KICKED": self.on_kicked,
            "ROOM_CLOSED": self.on_closed,
            "DISCONNECTED": self.on_disconnected,
        }

        self.show(self.join)
        self.poll()

    def build_join(self):
        frame = tk.Frame(self.root, bg=PURPLE)
        card = tk.Frame(frame, bg="white", padx=24, pady=24)
        card.place(relx=0.5, rely=0.5, anchor="center")

        self.host = self.field(card, "Server address")
        self.host.insert(0, "localhost")
        self.code = self.field(card, "Room code")
        self.nickname = self.field(card, "Nickname")

        tk.Button(card, text="Join", font=("Arial", 12, "bold"), command=self.join_room).pack(fill="x")
        self.join_status = tk.Label(card, bg="white", fg=RED, wraplength=260)
        self.join_status.pack(pady=(10, 0))
        return frame

    def field(self, parent, text):
        tk.Label(parent, text=text, bg="white", font=("Arial", 10, "bold")).pack()
        entry = tk.Entry(parent, width=26, justify="center", font=("Arial", 12))
        entry.pack(ipady=4, pady=(4, 12))
        return entry

    def build_lobby(self):
        frame = tk.Frame(self.root, bg=PURPLE)
        self.lobby_code = label(frame, 16)
        self.lobby_code.pack(pady=(30, 10))
        self.lobby_quiz = label(frame, 13)
        self.lobby_quiz.pack()
        self.lobby_count = label(frame, 11)
        self.lobby_count.pack(pady=(14, 4))
        self.players = tk.Listbox(frame, width=30, height=10, font=("Arial", 11))
        self.players.pack()
        tk.Label(frame, text="Waiting for the admin to start the quiz...", bg=PURPLE, fg="white").pack(pady=10)
        return frame

    def build_question(self):
        frame = tk.Frame(self.root, bg=LIGHT)
        self.score = label(frame, 16, LIGHT, NAVY)
        self.score.pack(anchor="w", padx=30, pady=(14, 4))
        self.number = label(frame, 11, "white", "#7a7a8c")
        self.number.pack(fill="x", padx=20)
        self.prompt = label(frame, 18, "white", NAVY)
        self.prompt.config(wraplength=620, height=3)
        self.prompt.pack(fill="x", padx=20, pady=(0, 8))

        grid = tk.Frame(frame, bg=LIGHT)
        grid.pack()
        self.tiles = []

        for i in range(4):
            tile = label(grid, 14, COLORS[i])
            tile.config(width=26, height=3, wraplength=300, cursor="hand2")
            tile.grid(row=i // 2, column=i % 2, padx=6, pady=5)
            tile.bind("<Button-1>", self.answer)
            self.tiles.append(tile)

        self.status = label(frame, 13, LIGHT, NAVY)
        self.status.pack(pady=(6, 2))

        self.timer = tk.Canvas(frame, width=680, height=30, bg=LIGHT, highlightthickness=0)
        self.timer.pack()
        self.timer.create_rectangle(0, 9, 620, 21, fill="#dcdcdc", outline="")
        self.bar = self.timer.create_rectangle(0, 9, 620, 21, fill=PURPLE, outline="")
        self.clock = self.timer.create_text(676, 15, anchor="e", fill=NAVY, font=("Arial", 16, "bold"))
        return frame

    def build_end(self):
        frame = tk.Frame(self.root, bg=PURPLE)
        tk.Label(frame, text="Top scorers!", bg="white", font=("Arial", 24, "bold italic")).pack(fill="x")
        self.podium = tk.Canvas(frame, width=720, height=250, bg=PURPLE, highlightthickness=0)
        self.podium.pack()
        self.ranking = tk.Listbox(frame, width=40, height=6, font=("Arial", 12))
        self.ranking.pack()
        tk.Button(frame, text="Join a room", command=self.back).pack(pady=10)
        return frame

    def build_notice(self):
        frame = tk.Frame(self.root, bg=PURPLE)
        self.notice_text = label(frame, 22)
        self.notice_text.place(relx=0.5, rely=0.4, anchor="center")
        tk.Button(frame, text="Join a room", command=self.back).place(relx=0.5, rely=0.6, anchor="center")
        return frame

    def show(self, frame):
        if self.screen is not None:
            self.screen.pack_forget()

        frame.pack(fill="both", expand=True)
        self.screen = frame

    def poll(self):
        while self.conn is not None and not self.conn.inbox.empty():
            message = self.conn.inbox.get()
            self.handlers[message["type"]](message)

        self.tick()
        self.root.after(100, self.poll)

    def tick(self):
        if self.deadline is None:
            return

        left = max(0, self.deadline - time.monotonic())
        self.timer.coords(self.bar, 0, 9, 620 * left / self.seconds, 21)
        self.timer.itemconfig(self.clock, text=str(math.ceil(left)))

        if left <= 5:
            self.timer.itemconfig(self.bar, fill=RED)

        if left == 0:
            self.deadline = None

            if self.open:
                self.open = False
                self.status.config(text="Time's up! Waiting for the results...", fg=RED)

    def you(self, name):
        if name == self.name:
            return name + "  (you)"

        return name

    def join_room(self):
        host = self.host.get().strip()
        code = self.code.get().strip()
        name = self.nickname.get().strip()

        if host == "" or code == "" or name == "":
            self.join_status.config(text="Fill in all three boxes.")
            return

        if self.conn is None:
            try:
                self.conn = Connection(host)
            except OSError:
                self.join_status.config(text="Could not reach the server.")
                return

        self.name = name
        self.join_status.config(text="")
        self.conn.send({"type": "JOIN", "code": code, "name": name})

    def answer(self, event):
        if not self.open:
            return

        self.open = False
        self.choice = self.tiles.index(event.widget)
        self.conn.send({"type": "ANSWER", "choice": self.choice})

        for i in range(4):
            if i != self.choice:
                self.tiles[i].config(bg=FADED[i])

        self.status.config(text="Answer locked in. Waiting for the results...", fg=NAVY)

    def back(self):
        self.code.delete(0, "end")
        self.join_status.config(text="")
        self.show(self.join)

    def on_ok(self, message):
        if message["request"] == "JOIN":
            self.score.config(text="Score 0")
            self.show(self.lobby)

    def on_error(self, message):
        text = ERRORS.get(message["reason"], message["reason"])

        if message["request"] == "JOIN":
            self.join_status.config(text=text)
        else:
            self.choice = None
            self.status.config(text=text, fg=RED)

    def on_lobby(self, message):
        self.lobby_code.config(text=f"Room code: {message['code']}")
        self.lobby_quiz.config(text=message["quiz"])
        self.lobby_count.config(text=f"Players ({len(message['players'])})")
        self.players.delete(0, "end")

        for name in message["players"]:
            self.players.insert("end", self.you(name))

    def on_question(self, message):
        self.number.config(text=f"Question {message['number']} of {message['total']}")
        self.prompt.config(text=message["text"])

        for i in range(4):
            self.tiles[i].config(text=f"{SHAPES[i]}  {message['options'][i]}", bg=COLORS[i])

        self.status.config(text="Pick an answer!", fg=NAVY)
        self.timer.itemconfig(self.bar, fill=PURPLE)
        self.seconds = message["seconds"]
        self.deadline = time.monotonic() + self.seconds
        self.open = True
        self.choice = None
        self.show(self.question)

    def on_result(self, message):
        self.open = False
        self.deadline = None

        for i in range(4):
            if i == message["answer"]:
                self.tiles[i].config(text=self.tiles[i]["text"] + "  ✓", bg=BRIGHT[i])
            else:
                self.tiles[i].config(bg=FADED[i])

        if message["correct"]:
            text, color = "Correct!", GREEN
        elif self.choice is None:
            text, color = "Time's up!", RED
        else:
            text, color = "Wrong answer", RED

        self.status.config(text=f"{text}  +{message['points']} points", fg=color)
        self.score.config(text=f"Score {message['score']}")

    def on_leaderboard(self, message):
        ranking = message["ranking"]
        self.podium.delete("all")

        for place, x, height in [(0, 300, 150), (1, 160, 110), (2, 440, 70)]:
            if place < len(ranking):
                player = ranking[place]
                top = 240 - height
                self.podium.create_text(x + 60, top - 20, text=self.you(player["name"]), width=130, fill="white", font=("Arial", 13, "bold"))
                self.podium.create_rectangle(x, top, x + 120, 240, fill="#8f54b3", outline="")
                self.podium.create_text(x + 60, top + 22, text=str(place + 1), fill="white", font=("Arial", 22, "bold"))
                self.podium.create_text(x + 60, top + 52, text=f"{player['score']} points", fill="white", font=("Arial", 11, "bold"))

        self.ranking.delete(0, "end")

        for place, player in enumerate(ranking, start=1):
            self.ranking.insert("end", f"{place}. {self.you(player['name'])}   {player['score']} points")

        self.show(self.end)

    def on_kicked(self, message):
        self.notice_text.config(text="You have been removed from the room")
        self.show(self.notice)

    def on_closed(self, message):
        self.notice_text.config(text="The admin has closed the room")
        self.show(self.notice)

    def on_disconnected(self, message):
        self.conn = None
        self.join_status.config(text="Lost the connection to the server.")
        self.show(self.join)


if __name__ == "__main__":
    root = tk.Tk()
    Student(root)
    root.mainloop()
