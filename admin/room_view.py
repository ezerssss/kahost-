"""Window for monitoring and controlling one Kahost room."""

import tkinter as tk
from tkinter import ttk


class RoomView:
    def __init__(self, parent, room, on_action, on_close):
        self.room = room
        self.on_action = on_action
        self.on_close = on_close

        self.window = tk.Toplevel(parent)
        self.window.title(f"Room {room['code']}")
        self.window.geometry("560x590")
        self.window.minsize(460, 500)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)

        frame = ttk.Frame(self.window, padding=(28, 24, 28, 22))
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=room.get("title", "Quiz"),
            font=("TkDefaultFont", 18, "bold"),
        ).pack(anchor="w")
        self.code_var = tk.StringVar(value=f"Join code: {room['code']}")
        ttk.Label(
            frame, textvariable=self.code_var, font=("TkDefaultFont", 16, "bold")
        ).pack(anchor="w", pady=(5, 10))
        self.state_var = tk.StringVar()
        ttk.Label(frame, textvariable=self.state_var).pack(anchor="w", pady=(0, 12))

        ttk.Label(frame, text="Students").pack(anchor="w", pady=(0, 5))
        players_frame = ttk.Frame(frame)
        players_frame.pack(fill="x")
        self.players = tk.Listbox(players_frame, height=6, exportselection=False)
        scrollbar = ttk.Scrollbar(
            players_frame, orient="vertical", command=self.players.yview
        )
        self.players.configure(yscrollcommand=scrollbar.set)
        self.players.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.players.bind("<<ListboxSelect>>", self._update_controls)

        controls = ttk.Frame(frame)
        controls.pack(fill="x", pady=(9, 15))
        self.start_button = ttk.Button(
            controls,
            text="Start quiz",
            command=lambda: self.on_action("START_QUIZ", self.room["code"]),
        )
        self.start_button.pack(side="left")
        self.end_button = ttk.Button(
            controls,
            text="End quiz",
            command=lambda: self.on_action("END_QUIZ", self.room["code"]),
        )
        self.end_button.pack(side="left", padx=7)
        self.kick_button = ttk.Button(
            controls, text="Kick selected", command=self._kick_selected
        )
        self.kick_button.pack(side="right")

        ttk.Label(frame, text="Current question").pack(anchor="w", pady=(0, 4))
        self.question_var = tk.StringVar(value="No question has started.")
        ttk.Label(frame, textvariable=self.question_var, wraplength=490).pack(anchor="w")
        ttk.Label(frame, text="Results").pack(anchor="w", pady=(14, 4))
        result_frame = ttk.Frame(frame)
        result_frame.pack(fill="both", expand=True)
        self.results = tk.Listbox(result_frame, height=7, exportselection=False)
        result_scrollbar = ttk.Scrollbar(
            result_frame, orient="vertical", command=self.results.yview
        )
        self.results.configure(yscrollcommand=result_scrollbar.set)
        self.results.pack(side="left", fill="both", expand=True)
        result_scrollbar.pack(side="right", fill="y")
        self.status_var = tk.StringVar(value="Waiting for students to join.")
        self.status_label = ttk.Label(
            frame, textvariable=self.status_var, wraplength=490
        )
        self.status_label.pack(anchor="w", pady=(12, 0))

        self.refresh(room)

    def refresh(self, room):
        self.room = room
        self._set_list(self.players, room.get("players", []))
        state = room.get("state", "lobby")
        self.state_var.set(
            {
                "lobby": "Lobby open",
                "starting": "Starting quiz...",
                "running": "Quiz in progress",
                "ending": "Ending after the current question...",
                "ended": "Quiz ended",
                "closed": "Room closed",
            }.get(state, state.title())
        )
        question = room.get("question")
        if question:
            self.question_var.set(
                f"Question {question.get('number', '?')} of {question.get('total', '?')}: "
                f"{question.get('text', '')}"
            )
        elif state in ("ended", "closed"):
            self.question_var.set("No active question.")
        self._set_list(self.results, room.get("results", []))
        self.set_status(room.get("status", ""), error=room.get("status_error", False))
        self._update_controls()

    @staticmethod
    def _set_list(widget, values):
        widget.delete(0, tk.END)
        for value in values:
            widget.insert(tk.END, value)

    def _kick_selected(self):
        selection = self.players.curselection()
        if selection:
            name = self.players.get(selection[0])
            self.on_action("KICK", self.room["code"], name)

    def _update_controls(self, _event=None):
        state = self.room.get("state", "lobby")
        online = self.room.get("available", True)
        pending = self.room.get("pending", set())
        self.start_button.configure(
            state=(
                tk.NORMAL
                if online and state == "lobby" and "START_QUIZ" not in pending
                else tk.DISABLED
            )
        )
        self.end_button.configure(
            state=(
                tk.NORMAL
                if online
                and state in ("lobby", "running")
                and "END_QUIZ" not in pending
                else tk.DISABLED
            )
        )
        self.kick_button.configure(
            state=(
                tk.NORMAL
                if online
                and state in ("lobby", "running")
                and self.players.curselection()
                and "KICK" not in pending
                else tk.DISABLED
            )
        )

    def set_status(self, message, error=False):
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "TLabel")

    def lift(self):
        self.window.deiconify()
        self.window.lift()

    def close(self):
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        self.on_close(self.room["code"])
