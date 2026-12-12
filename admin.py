import tkinter as tk

from client import Connection

STATES = {
    "lobby": "Lobby open",
    "running": "Quiz in progress",
    "ended": "Quiz ended",
    "closed": "Room closed",
}

ERRORS = {
    "wrong_password": "Wrong password.",
    "bad_crc": "The server rejected the message because its CRC did not match.",
    "quiz_exists": "A quiz with that title already exists.",
    "bad_quiz": "The server rejected the quiz.",
    "no_quiz": "That quiz no longer exists.",
    "no_room": "The server no longer has this room.",
    "no_players": "Wait for at least one student to join.",
    "already_started": "The quiz has already started.",
    "no_player": "That student is no longer in the room.",
}

DONE = {
    "START_QUIZ": "Quiz started.",
    "END_QUIZ": "Quiz ended.",
    "KICK": "Student removed.",
}


def heading(parent, text):
    label = tk.Label(parent, text=text, font=("Arial", 12, "bold"))
    label.pack(anchor="w", pady=(12, 4))
    return label


def field(parent, text, show=""):
    heading(parent, text)
    entry = tk.Entry(parent, show=show)
    entry.pack(fill="x", ipady=3)
    return entry


class Admin:
    def __init__(self, root):
        self.root = root
        self.conn = None
        self.sent = []
        self.quizzes = {}
        self.rooms = {}
        self.screen = None
        self.corrupt = tk.BooleanVar()

        root.title("Kahost - Admin")
        root.geometry("520x620")

        self.status = tk.Label(root, wraplength=480, justify="left")
        self.status.pack(side="bottom", anchor="w", padx=24, pady=12)
        self.login_screen = self.build_login()
        self.dashboard = self.build_dashboard()
        self.builder = Builder(self)

        self.handlers = {
            "LOBBY_UPDATE": self.on_lobby,
            "QUESTION": self.on_question,
            "LEADERBOARD": self.on_leaderboard,
            "DISCONNECTED": self.on_disconnected,
        }

        self.show(self.login_screen)
        self.poll()

    def build_login(self):
        frame = tk.Frame(self.root, padx=24, pady=16)
        tk.Label(frame, text="Kahost", font=("Arial", 24, "bold")).pack(anchor="w")
        self.host = field(frame, "Server address")
        self.host.insert(0, "localhost")
        self.password = field(frame, "Admin password", show="*")
        self.password.bind("<Return>", self.login)
        tk.Button(frame, text="Log in", command=self.login).pack(fill="x", pady=16)
        return frame

    def build_dashboard(self):
        frame = tk.Frame(self.root, padx=24, pady=8)
        heading(frame, "Quizzes")
        self.quiz_list = tk.Listbox(frame, height=8)
        self.quiz_list.pack(fill="x")

        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=8)
        tk.Button(buttons, text="Refresh", command=self.list_quizzes).pack(side="left")
        tk.Button(buttons, text="New quiz", command=self.new_quiz).pack(side="left", padx=8)
        tk.Button(buttons, text="Create room", command=self.create_room).pack(side="right")

        heading(frame, "Rooms (double-click to open)")
        self.room_list = tk.Listbox(frame, height=6)
        self.room_list.pack(fill="x")
        self.room_list.bind("<Double-Button-1>", self.open_room)

        tk.Checkbutton(frame, text="Corrupt the next message (CRC test)", variable=self.corrupt).pack(anchor="w", pady=12)
        return frame

    def show(self, frame):
        if self.screen is not None:
            self.screen.pack_forget()

        frame.pack(fill="both", expand=True)
        self.screen = frame

    def say(self, text):
        self.status.config(text=text)

    def poll(self):
        while self.conn is not None and not self.conn.inbox.empty():
            self.handle(self.conn.inbox.get())

        self.root.after(100, self.poll)

    def send(self, message, window):
        self.conn.send(message, self.corrupt.get())
        self.corrupt.set(False)
        self.sent.append((message["type"], window))

    def login(self, event=None):
        if self.conn is None:
            try:
                self.conn = Connection(self.host.get().strip())
            except OSError:
                self.say("Could not reach the server.")
                return

        self.say("Logging in...")
        self.send({"type": "ADMIN_LOGIN", "password": self.password.get()}, self)

    def list_quizzes(self):
        self.send({"type": "LIST_QUIZZES"}, self)

    def new_quiz(self):
        self.builder.window.deiconify()
        self.builder.window.lift()

    def create_room(self):
        selected = self.quiz_list.curselection()

        if not selected:
            self.say("Select a quiz first.")
            return

        quiz = list(self.quizzes)[selected[0]]
        self.send({"type": "CREATE_ROOM", "quiz": quiz}, self)

    def open_room(self, event):
        selected = self.room_list.curselection()

        if selected:
            room = list(self.rooms.values())[selected[0]]
            room.window.deiconify()
            room.window.lift()

    def show_quizzes(self, quizzes):
        self.quizzes = {}
        self.quiz_list.delete(0, "end")

        for quiz in quizzes:
            self.quizzes[quiz["id"]] = quiz
            self.quiz_list.insert("end", f"{quiz['title']} ({quiz['questions']} questions)")

    def show_rooms(self):
        self.room_list.delete(0, "end")

        for room in self.rooms.values():
            self.room_list.insert("end", f"{room.code}   {room.title}   ({STATES[room.state]})")

    def handle(self, message):
        if "request" in message:
            kind, window = self.sent.pop(0)
            self.on_reply(kind, window, message)
        else:
            self.handlers[message["type"]](message)

    def on_reply(self, kind, window, message):
        if message["type"] == "ERROR":
            window.say(ERRORS.get(message["reason"], message["reason"]))
        elif kind == "ADMIN_LOGIN":
            self.say("Logged in.")
            self.show(self.dashboard)
            self.list_quizzes()
        elif kind == "LIST_QUIZZES":
            self.show_quizzes(message["quizzes"])
        elif kind == "SAVE_QUIZ":
            self.builder.clear()
            self.say("Quiz saved.")
            self.list_quizzes()
        elif kind == "CREATE_ROOM":
            room = Room(self, message["code"], self.quizzes[message["quiz"]]["title"])
            self.rooms[room.code] = room
            self.show_rooms()
            self.say(f"Room {room.code} created. Share the code with the students.")
        elif kind == "END_QUIZ" and window.state == "lobby":
            window.set_state("closed")
            window.say("Room closed.")
        else:
            window.say(DONE[kind])

    def on_lobby(self, message):
        room = self.rooms[message["code"]]
        room.players.delete(0, "end")

        for name in message["players"]:
            room.players.insert("end", name)

    def on_question(self, message):
        room = self.rooms[message["code"]]
        room.set_state("running")
        room.question.config(text=f"Question {message['number']} of {message['total']}: {message['text']}")

    def on_leaderboard(self, message):
        room = self.rooms[message["code"]]
        room.set_state("ended")
        room.question.config(text="The quiz is over.")
        room.say("")
        room.results.delete(0, "end")

        for place, player in enumerate(message["ranking"], start=1):
            room.results.insert("end", f"{place}. {player['name']}   {player['score']} points   ({player['time']} s)")

        room.results.insert("end", "")

        for question in message["accuracy"]:
            room.results.insert("end", f"{question['percent']}% got it right: {question['question']}")

    def on_disconnected(self, message):
        self.conn = None
        self.sent = []

        for room in self.rooms.values():
            room.window.destroy()

        self.rooms = {}
        self.show_rooms()
        self.builder.window.withdraw()
        self.say("Lost the connection to the server.")
        self.show(self.login_screen)


class Builder:
    def __init__(self, admin):
        self.admin = admin
        self.questions = []
        self.window = tk.Toplevel(admin.root)
        self.window.title("New quiz")
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)
        self.window.withdraw()

        frame = tk.Frame(self.window, padx=20, pady=12)
        frame.pack(fill="both", expand=True)
        self.title = field(frame, "Quiz title")
        self.text = field(frame, "Question")

        heading(frame, "Options (pick the right one)")
        self.answer = tk.IntVar(value=-1)
        self.options = []

        for i in range(4):
            row = tk.Frame(frame)
            row.pack(fill="x", pady=2)
            tk.Radiobutton(row, variable=self.answer, value=i).pack(side="left")
            option = tk.Entry(row)
            option.pack(side="left", fill="x", expand=True, ipady=3)
            self.options.append(option)

        tk.Button(frame, text="Add question", command=self.add).pack(anchor="e", pady=8)
        self.list = tk.Listbox(frame, height=6)
        self.list.pack(fill="both", expand=True)

        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=8)
        tk.Button(buttons, text="Remove selected", command=self.remove).pack(side="left")
        tk.Button(buttons, text="Save quiz", command=self.save).pack(side="right")

        self.status = tk.Label(frame, wraplength=400, justify="left")
        self.status.pack(anchor="w")

    def say(self, text):
        self.status.config(text=text)

    def add(self):
        text = self.text.get().strip()
        options = [option.get().strip() for option in self.options]

        if text == "" or "" in options or self.answer.get() == -1:
            self.say("Fill in the question and all four options, and pick the right one.")
            return

        self.questions.append({"text": text, "options": options, "answer": self.answer.get()})
        self.list.insert("end", text)
        self.text.delete(0, "end")

        for option in self.options:
            option.delete(0, "end")

        self.answer.set(-1)
        self.say(f"{len(self.questions)} question(s) so far.")

    def remove(self):
        selected = self.list.curselection()

        if selected:
            self.questions.pop(selected[0])
            self.list.delete(selected[0])

    def save(self):
        title = self.title.get().strip()

        if title == "" or not self.questions:
            self.say("Give the quiz a title and at least one question.")
            return

        self.say("Saving...")
        self.admin.send({"type": "SAVE_QUIZ", "quiz": {"title": title, "questions": self.questions}}, self)

    def clear(self):
        self.questions = []
        self.title.delete(0, "end")
        self.list.delete(0, "end")
        self.say("")
        self.window.withdraw()


class Room:
    def __init__(self, admin, code, title):
        self.admin = admin
        self.code = code
        self.title = title
        self.state = "lobby"
        self.window = tk.Toplevel(admin.root)
        self.window.title(f"Room {code}")
        self.window.protocol("WM_DELETE_WINDOW", self.window.withdraw)

        frame = tk.Frame(self.window, padx=20, pady=12)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=title, font=("Arial", 16, "bold")).pack(anchor="w")
        tk.Label(frame, text=f"Join code: {code}", font=("Arial", 20, "bold")).pack(anchor="w")
        self.state_label = tk.Label(frame, text=STATES["lobby"])
        self.state_label.pack(anchor="w")

        heading(frame, "Students")
        self.players = tk.Listbox(frame, height=6)
        self.players.pack(fill="x")

        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=8)
        tk.Button(buttons, text="Start quiz", command=self.start).pack(side="left")
        tk.Button(buttons, text="End quiz", command=self.end).pack(side="left", padx=8)
        tk.Button(buttons, text="Kick selected", command=self.kick).pack(side="right")

        heading(frame, "Current question")
        self.question = tk.Label(frame, text="No question yet.", wraplength=440, justify="left")
        self.question.pack(anchor="w")

        heading(frame, "Results")
        self.results = tk.Listbox(frame, width=60, height=8)
        self.results.pack(fill="both", expand=True)

        self.status = tk.Label(frame, wraplength=440, justify="left")
        self.status.pack(anchor="w", pady=(8, 0))

    def say(self, text):
        self.status.config(text=text)

    def set_state(self, state):
        self.state = state
        self.state_label.config(text=STATES[state])
        self.admin.show_rooms()

    def start(self):
        self.say("Starting the quiz...")
        self.admin.send({"type": "START_QUIZ", "code": self.code}, self)

    def end(self):
        self.say("Ending the quiz...")
        self.admin.send({"type": "END_QUIZ", "code": self.code}, self)

    def kick(self):
        selected = self.players.curselection()

        if not selected:
            self.say("Select a student to kick.")
            return

        name = self.players.get(selected[0])
        self.admin.send({"type": "KICK", "code": self.code, "name": name}, self)


if __name__ == "__main__":
    root = tk.Tk()
    Admin(root)
    root.mainloop()
