"""Quiz list and room creation controls for the admin client."""

import tkinter as tk
from tkinter import ttk


class DashboardView:
    def __init__(self, parent, on_refresh, on_new_quiz, on_create_room):
        self.on_create_room = on_create_room
        self.frame = ttk.Frame(parent, padding=(42, 32, 42, 28))
        self.frame.pack(fill="both", expand=True)
        self._busy = True
        self._available = True
        self._quiz_by_item = {}

        ttk.Label(
            self.frame, text="Kahost", font=("TkDefaultFont", 23, "bold")
        ).pack(anchor="w")
        ttk.Label(
            self.frame, text="Quiz dashboard", font=("TkDefaultFont", 15)
        ).pack(anchor="w", pady=(12, 16))

        toolbar = ttk.Frame(self.frame)
        toolbar.pack(fill="x", pady=(0, 7))
        ttk.Label(toolbar, text="Your quizzes").pack(side="left")
        self.refresh_button = ttk.Button(
            toolbar, text="Refresh", command=on_refresh
        )
        self.refresh_button.pack(side="right")
        self.new_quiz_button = ttk.Button(
            toolbar, text="New quiz", command=on_new_quiz
        )
        self.new_quiz_button.pack(side="right", padx=(0, 8))

        list_frame = ttk.Frame(self.frame)
        list_frame.pack(fill="both", expand=True)
        self.quiz_tree = ttk.Treeview(
            list_frame,
            columns=("title", "questions"),
            show="headings",
            selectmode="browse",
            height=7,
        )
        self.quiz_tree.heading("title", text="Quiz")
        self.quiz_tree.heading("questions", text="Questions")
        self.quiz_tree.column("title", anchor="w", width=250)
        self.quiz_tree.column("questions", anchor="center", width=90, stretch=False)
        scrollbar = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.quiz_tree.yview
        )
        self.quiz_tree.configure(yscrollcommand=scrollbar.set)
        self.quiz_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.quiz_tree.bind("<<TreeviewSelect>>", self._selection_changed)

        self.create_room_button = ttk.Button(
            self.frame,
            text="Create room",
            command=self._create_selected_room,
            state=tk.DISABLED,
        )
        self.create_room_button.pack(fill="x", pady=(12, 8), ipady=4)
        self.join_code_var = tk.StringVar(value="")
        ttk.Label(
            self.frame,
            textvariable=self.join_code_var,
            font=("TkDefaultFont", 21, "bold"),
        ).pack(anchor="center", pady=(0, 8))
        self.status_var = tk.StringVar(value="Loading quizzes…")
        self.status_label = ttk.Label(
            self.frame, textvariable=self.status_var, wraplength=360
        )
        self.status_label.pack(anchor="w", pady=(4, 0))
        ttk.Label(
            self.frame, text="Quiz editor and room controls are coming next."
        ).pack(anchor="w", pady=(10, 0))
        self._update_controls()

    def _create_selected_room(self):
        selection = self.quiz_tree.selection()
        if not selection:
            self.set_status("Select a quiz before creating a room.", error=True)
            return
        quiz = self._quiz_by_item.get(selection[0])
        if quiz is None:
            self.set_status("Refresh the list and select a quiz again.", error=True)
            return
        self.on_create_room(quiz["id"])

    def _selection_changed(self, _event=None):
        self._update_controls()

    def _update_controls(self):
        enabled = self._available and not self._busy
        state = tk.NORMAL if enabled else tk.DISABLED
        self.refresh_button.configure(state=state)
        self.new_quiz_button.configure(state=state)
        can_create = enabled and bool(self.quiz_tree.selection())
        self.create_room_button.configure(
            state=tk.NORMAL if can_create else tk.DISABLED
        )

    def set_busy(self, busy):
        self._busy = busy
        self._update_controls()

    def set_available(self, available):
        self._available = available
        self._update_controls()

    def set_quizzes(self, quizzes):
        self._quiz_by_item.clear()
        for item in self.quiz_tree.get_children():
            self.quiz_tree.delete(item)
        for index, quiz in enumerate(quizzes):
            item = f"quiz-{index}"
            self._quiz_by_item[item] = quiz
            self.quiz_tree.insert(
                "",
                "end",
                iid=item,
                values=(quiz.get("title", quiz["id"]), quiz.get("questions", 0)),
            )
        self._update_controls()
        if self._quiz_by_item:
            self.set_status("Select a quiz to open a room.")
        else:
            self.set_status("No saved quizzes yet. Create one to get started.")

    def clear_join_code(self):
        self.join_code_var.set("")

    def show_join_code(self, code):
        self.join_code_var.set(f"Join code: {code}")

    def set_status(self, message, error=False):
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "TLabel")

