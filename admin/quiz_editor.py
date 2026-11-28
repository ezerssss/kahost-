"""Modal quiz builder for the Kahost admin client."""

import tkinter as tk
from tkinter import ttk


class QuizEditor:
    def __init__(
        self,
        parent,
        on_save,
        on_close,
        crc_test_var=None,
        on_crc_switch_changed=None,
    ):
        self.on_save = on_save
        self.on_close = on_close
        self.questions = []
        self.saving = False
        self.connected = True

        self.window = tk.Toplevel(parent)
        self.window.title("New quiz")
        self.window.geometry("620x700")
        self.window.minsize(540, 620)
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.grab_set()

        frame = ttk.Frame(self.window, padding=(28, 24, 28, 22))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="New quiz", font=("TkDefaultFont", 19, "bold")).pack(
            anchor="w"
        )
        if crc_test_var is not None:
            ttk.Checkbutton(
                frame,
                text="Corrupt next message (CRC test)",
                variable=crc_test_var,
                command=on_crc_switch_changed,
            ).pack(anchor="w", pady=(8, 0))

        ttk.Label(frame, text="Quiz title").pack(anchor="w", pady=(18, 5))
        self.title_var = tk.StringVar()
        self.title_entry = ttk.Entry(frame, textvariable=self.title_var)
        self.title_entry.pack(fill="x", ipady=4)

        ttk.Label(frame, text="Question").pack(anchor="w", pady=(16, 5))
        self.question_var = tk.StringVar()
        self.question_entry = ttk.Entry(frame, textvariable=self.question_var)
        self.question_entry.pack(fill="x", ipady=4)

        ttk.Label(
            frame, text="Answer options", font=("TkDefaultFont", 10, "bold")
        ).pack(anchor="w", pady=(16, 7))
        self.option_vars = [tk.StringVar() for _ in range(4)]
        self.option_entries = []
        self.correct_buttons = []
        self.answer_var = tk.IntVar(value=-1)
        for index, option_var in enumerate(self.option_vars):
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=3)
            correct = ttk.Radiobutton(
                row, text="Correct", variable=self.answer_var, value=index
            )
            correct.pack(side="left", padx=(0, 10))
            self.correct_buttons.append(correct)
            ttk.Label(row, text=f"Option {index + 1}", width=10).pack(side="left")
            entry = ttk.Entry(row, textvariable=option_var)
            entry.pack(side="left", fill="x", expand=True, ipady=3)
            self.option_entries.append(entry)

        self.add_button = ttk.Button(
            frame, text="Add question", command=self._add_question
        )
        self.add_button.pack(anchor="e", pady=(12, 10))
        ttk.Label(frame, text="Questions in this quiz").pack(
            anchor="w", pady=(4, 5)
        )
        question_frame = ttk.Frame(frame)
        question_frame.pack(fill="both", expand=True)
        self.question_tree = ttk.Treeview(
            question_frame,
            columns=("number", "question", "answer"),
            show="headings",
            selectmode="browse",
            height=7,
        )
        self.question_tree.heading("number", text="#")
        self.question_tree.heading("question", text="Question")
        self.question_tree.heading("answer", text="Correct option")
        self.question_tree.column("number", width=38, anchor="center")
        self.question_tree.column("question", width=300, anchor="w")
        self.question_tree.column("answer", width=105, anchor="center")
        scrollbar = ttk.Scrollbar(
            question_frame, orient="vertical", command=self.question_tree.yview
        )
        self.question_tree.configure(yscrollcommand=scrollbar.set)
        self.question_tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self.question_tree.bind("<<TreeviewSelect>>", self._selection_changed)

        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(10, 6))
        self.remove_button = ttk.Button(
            actions,
            text="Remove selected",
            command=self._remove_question,
            state=tk.DISABLED,
        )
        self.remove_button.pack(side="left")
        self.save_button = ttk.Button(
            actions, text="Save quiz", command=self._save
        )
        self.save_button.pack(side="right")
        self.status_var = tk.StringVar(value="Add at least one question to save.")
        self.status_label = ttk.Label(
            frame, textvariable=self.status_var, wraplength=550
        )
        self.status_label.pack(anchor="w", pady=(4, 0))
        self.title_entry.focus_set()

    def set_status(self, message, error=False):
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "TLabel")

    def _add_question(self):
        text = self.question_var.get().strip()
        options = [variable.get().strip() for variable in self.option_vars]
        answer = self.answer_var.get()
        if not text:
            self.set_status("Enter the question text.", error=True)
            self.question_entry.focus_set()
            return
        if any(not option for option in options):
            self.set_status("Fill in all four answer options.", error=True)
            return
        if answer not in range(4):
            self.set_status("Choose which option is correct.", error=True)
            return

        self.questions.append({"text": text, "options": options, "answer": answer})
        self._refresh_questions()
        self.question_var.set("")
        for variable in self.option_vars:
            variable.set("")
        self.answer_var.set(-1)
        self.set_status(
            f"Question added. {len(self.questions)} question(s) in this quiz."
        )
        self.question_entry.focus_set()

    def _refresh_questions(self):
        for item in self.question_tree.get_children():
            self.question_tree.delete(item)
        for index, question in enumerate(self.questions):
            self.question_tree.insert(
                "",
                "end",
                iid=f"question-{index}",
                values=(
                    index + 1,
                    question["text"],
                    f"Option {question['answer'] + 1}",
                ),
            )
        self._selection_changed()

    def _selection_changed(self, _event=None):
        selected = bool(self.question_tree.selection())
        can_remove = selected and not self.saving
        self.remove_button.configure(
            state=tk.NORMAL if can_remove else tk.DISABLED
        )

    def _remove_question(self):
        selection = self.question_tree.selection()
        if not selection:
            return
        index = int(selection[0].split("-", 1)[1])
        self.questions.pop(index)
        self._refresh_questions()
        self.set_status(
            f"Question removed. {len(self.questions)} question(s) remain."
        )

    def _save(self):
        title = self.title_var.get().strip()
        if not title:
            self.set_status("Enter a title for the quiz.", error=True)
            self.title_entry.focus_set()
            return
        if not self.questions:
            self.set_status(
                "Add at least one complete question before saving.", error=True
            )
            return
        if not self.connected:
            self.set_status(
                "The server connection is unavailable. "
                "Reopen the admin client to reconnect.",
                error=True,
            )
            return
        self.on_save({"title": title, "questions": list(self.questions)})

    def set_saving(self, saving):
        self.saving = saving
        state = tk.DISABLED if saving or not self.connected else tk.NORMAL
        self.title_entry.configure(state=state)
        self.question_entry.configure(state=state)
        self.add_button.configure(state=state)
        self.save_button.configure(state=state)
        for entry in self.option_entries:
            entry.configure(state=state)
        for button in self.correct_buttons:
            button.configure(state=state)
        self._selection_changed()

    def set_connected(self, connected):
        self.connected = connected
        if not connected:
            self.set_saving(False)
            self.set_status(
                "Connection lost. This draft cannot be saved until you reconnect.",
                error=True,
            )
            self.save_button.configure(state=tk.DISABLED)

    def close(self, force=False):
        if self.saving and not force:
            self.set_status("Wait for the save to finish before closing.")
            return
        try:
            self.window.grab_release()
            self.window.destroy()
        except tk.TclError:
            pass
        self.on_close()

    def lift(self):
        self.window.lift()

