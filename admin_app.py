"""Tkinter entry point for the Kahost admin client."""

import tkinter as tk
from tkinter import ttk

from admin_connection import AdminConnection
from protocol import PORT


class AdminLoginApp:
    def __init__(self, root):
        self.root = root
        self.connection = None
        self.connected = False
        self.authenticating = False
        self.logged_in = False
        self.pending_request = None
        self.quiz_by_item = {}
        self.editor_window = None
        self.editor_questions = []

        root.title("Kahost Admin")
        root.geometry("500x540")
        root.minsize(430, 440)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Return>", self._submit)

        self.content = ttk.Frame(root, padding=(42, 38, 42, 32))
        self.content.pack(fill="both", expand=True)
        ttk.Style(root).configure("Error.TLabel", foreground="#a12d2d")

        ttk.Label(self.content, text="Kahost", font=("TkDefaultFont", 23, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            self.content,
            text="Sign in to host a quiz",
            font=("TkDefaultFont", 13),
        ).pack(anchor="w", pady=(18, 5))
        ttk.Label(
            self.content,
            text="Connect to the Kahost server on your local network.",
            wraplength=360,
        ).pack(anchor="w", pady=(0, 24))

        ttk.Label(self.content, text="Server address").pack(anchor="w", pady=(0, 5))
        self.host_var = tk.StringVar(value="localhost")
        self.host_entry = ttk.Entry(self.content, textvariable=self.host_var)
        self.host_entry.pack(fill="x", ipady=5)

        ttk.Label(self.content, text="Admin password").pack(
            anchor="w", pady=(17, 5)
        )
        self.password_var = tk.StringVar()
        self.password_entry = ttk.Entry(
            self.content, textvariable=self.password_var, show="•"
        )
        self.password_entry.pack(fill="x", ipady=5)

        self.status_var = tk.StringVar(value=f"Port {PORT}")
        self.status_label = ttk.Label(
            self.content,
            textvariable=self.status_var,
            wraplength=360,
        )
        self.status_label.pack(anchor="w", pady=(16, 12))

        self.submit_button = ttk.Button(
            self.content,
            text="Connect and sign in",
            command=self._submit,
            default="active",
        )
        self.submit_button.pack(fill="x", ipady=5)
        self.host_entry.focus_set()

    def _submit(self, _event=None):
        if self.authenticating:
            return "break"

        if not self.host_var.get().strip():
            self._set_status("Enter the server address.", error=True)
            self.host_entry.focus_set()
            return "break"

        if not self.password_var.get():
            self._set_status("Enter the admin password.", error=True)
            self.password_entry.focus_set()
            return "break"

        if self.connected:
            self._send_login()
            return "break"

        self._connect()
        return "break"

    def _connect(self):
        self.connection = AdminConnection(self.host_var.get().strip(), PORT)
        self.connection.start_polling(self.root, self._handle_message)
        self.authenticating = True
        self._set_form_state(tk.DISABLED)
        self.submit_button.configure(state=tk.DISABLED)
        self._set_status(f"Connecting to {self.host_var.get().strip()}…")
        try:
            self.connection.connect()
        except RuntimeError as error:
            self._connection_failed(str(error))

    def _send_login(self):
        self.authenticating = True
        self.password_entry.configure(state=tk.DISABLED)
        self.submit_button.configure(state=tk.DISABLED)
        self._set_status("Signing in…")
        try:
            self.connection.send(
                {"type": "ADMIN_LOGIN", "password": self.password_var.get()}
            )
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _handle_message(self, message):
        kind = message.get("type")

        if kind == "CONNECTION_STATUS" and message.get("status") == "connected":
            self.connected = True
            self._set_status("Connected. Signing in…")
            self._send_login()
        elif kind == "CONNECTION_ERROR":
            self._connection_failed(message.get("message", "Connection failed."))
        elif kind == "CONNECTION_CLOSED":
            self._connection_failed("The server closed the connection.")
        elif kind == "PROTOCOL_ERROR":
            self._set_status(
                message.get("message", "Invalid server response."), error=True
            )
        elif kind == "ERROR":
            request = message.get("request")
            if request == "ADMIN_LOGIN" and not self.logged_in:
                self._handle_login_error(message)
            elif self.pending_request is not None and request == self.pending_request:
                self._handle_request_error(message)
        elif kind == "OK" and message.get("request") == "ADMIN_LOGIN":
            if not self.logged_in:
                self.logged_in = True
                self._show_dashboard()
        elif (
            kind == "QUIZ_LIST"
            and self.logged_in
            and message.get("request") == "LIST_QUIZZES"
            and self.pending_request == "LIST_QUIZZES"
        ):
            self._populate_quizzes(message.get("quizzes", []))
        elif (
            kind == "ROOM_CREATED"
            and self.logged_in
            and message.get("request") == "CREATE_ROOM"
            and self.pending_request == "CREATE_ROOM"
        ):
            self.pending_request = None
            code = message.get("code")
            self.join_code_var.set(f"Join code: {code}" if code else "")
            self._update_dashboard_controls()
            if code:
                self._set_status("Room created. Share this code with students.")
            else:
                self._set_status(
                    "The server created a room without a join code.", error=True
                )
        elif (
            kind == "OK"
            and self.logged_in
            and message.get("request") == "SAVE_QUIZ"
            and self.pending_request == "SAVE_QUIZ"
        ):
            self._quiz_saved()

    def _handle_login_error(self, message):
        self.authenticating = False
        reason = message.get("reason")
        if reason == "wrong_password":
            detail = "The password was not accepted."
        else:
            detail = f"Sign-in failed: {reason or 'server error'}."
        self._set_status(detail, error=True)
        self.password_entry.configure(state=tk.NORMAL)
        self.submit_button.configure(text="Try again", state=tk.NORMAL)
        self.password_entry.focus_set()

    def _handle_request_error(self, message):
        request = self.pending_request
        reason = message.get("reason", "server error")
        self.pending_request = None
        self._update_dashboard_controls()
        if request == "LIST_QUIZZES":
            self._set_status(f"Could not load quizzes: {reason}.", error=True)
        elif request == "CREATE_ROOM":
            self._set_status(f"Could not create the room: {reason}.", error=True)
        elif request == "SAVE_QUIZ":
            messages = {
                "bad_quiz": (
                    "The server rejected the quiz. Check its title and questions."
                ),
                "quiz_exists": (
                    "A quiz with that title already exists. Change the title."
                ),
            }
            detail = messages.get(reason, f"Could not save the quiz: {reason}.")
            if self.editor_window is not None and self.editor_window.winfo_exists():
                self.editor_status_var.set(detail)
                self.editor_status_label.configure(style="Error.TLabel")
                self.editor_save_button.configure(state=tk.NORMAL)
                self.editor_title_entry.configure(state=tk.NORMAL)
                self.editor_question_entry.configure(state=tk.NORMAL)
                self.editor_add_button.configure(state=tk.NORMAL)
                for entry in self.editor_option_entries:
                    entry.configure(state=tk.NORMAL)
                for button in self.editor_correct_buttons:
                    button.configure(state=tk.NORMAL)
                self._editor_question_selection_changed()
            else:
                self._set_status(detail, error=True)

    def _request_quizzes(self):
        if not self.connected or self.pending_request is not None:
            return
        self.pending_request = "LIST_QUIZZES"
        self._update_dashboard_controls()
        self._set_status("Loading quizzes…")
        try:
            self.connection.send({"type": "LIST_QUIZZES"})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _populate_quizzes(self, quizzes):
        self.pending_request = None
        self.quiz_by_item.clear()
        for item in self.quiz_tree.get_children():
            self.quiz_tree.delete(item)

        if not isinstance(quizzes, list):
            quizzes = []
        for index, quiz in enumerate(quizzes):
            if not isinstance(quiz, dict) or not isinstance(quiz.get("id"), str):
                continue
            item = f"quiz-{index}"
            self.quiz_by_item[item] = quiz
            self.quiz_tree.insert(
                "",
                "end",
                iid=item,
                values=(quiz.get("title", quiz["id"]), quiz.get("questions", 0)),
            )

        self._update_dashboard_controls()
        if self.quiz_by_item:
            self._set_status("Select a quiz to open a room.")
        else:
            self._set_status("No saved quizzes yet. The quiz builder is coming next.")

    def _selection_changed(self, _event=None):
        self._update_dashboard_controls()

    def _update_dashboard_controls(self):
        if not hasattr(self, "quiz_tree"):
            return
        available = self.connected and self.pending_request is None
        self.refresh_button.configure(state=tk.NORMAL if available else tk.DISABLED)
        self.new_quiz_button.configure(state=tk.NORMAL if available else tk.DISABLED)
        can_create = available and bool(self.quiz_tree.selection())
        self.create_room_button.configure(
            state=tk.NORMAL if can_create else tk.DISABLED
        )

    def _create_room(self):
        if self.pending_request == "LIST_QUIZZES":
            self._set_status("Wait for the quiz list to finish loading.")
            return
        if self.pending_request is not None:
            self._set_status("Wait for the current request to finish.")
            return

        selection = self.quiz_tree.selection()
        if not selection:
            self._set_status("Select a quiz before creating a room.", error=True)
            return
        quiz = self.quiz_by_item.get(selection[0])
        if quiz is None:
            self._set_status(
                "That quiz is no longer available. Refresh the list.", error=True
            )
            return

        self.pending_request = "CREATE_ROOM"
        self.join_code_var.set("")
        self._update_dashboard_controls()
        self._set_status("Creating room…")
        try:
            self.connection.send({"type": "CREATE_ROOM", "quiz": quiz["id"]})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _open_quiz_editor(self):
        if not self.connected or self.pending_request is not None:
            self._set_status("Wait for the current request to finish.")
            return
        if self.editor_window is not None and self.editor_window.winfo_exists():
            self.editor_window.lift()
            return

        self.editor_questions = []
        window = tk.Toplevel(self.root)
        self.editor_window = window
        window.title("New quiz")
        window.geometry("620x700")
        window.minsize(540, 620)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self._close_quiz_editor)
        window.grab_set()

        frame = ttk.Frame(window, padding=(28, 24, 28, 22))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="New quiz", font=("TkDefaultFont", 19, "bold")).pack(
            anchor="w"
        )

        ttk.Label(frame, text="Quiz title").pack(anchor="w", pady=(18, 5))
        self.editor_title_var = tk.StringVar()
        self.editor_title_entry = ttk.Entry(frame, textvariable=self.editor_title_var)
        self.editor_title_entry.pack(fill="x", ipady=4)

        ttk.Label(frame, text="Question").pack(anchor="w", pady=(16, 5))
        self.editor_question_var = tk.StringVar()
        self.editor_question_entry = ttk.Entry(
            frame, textvariable=self.editor_question_var
        )
        self.editor_question_entry.pack(fill="x", ipady=4)

        ttk.Label(
            frame, text="Answer options", font=("TkDefaultFont", 10, "bold")
        ).pack(
            anchor="w", pady=(16, 7)
        )
        self.editor_option_vars = [tk.StringVar() for _ in range(4)]
        self.editor_option_entries = []
        self.editor_correct_buttons = []
        self.editor_answer_var = tk.IntVar(value=-1)
        for index, option_var in enumerate(self.editor_option_vars):
            row = ttk.Frame(frame)
            row.pack(fill="x", pady=3)
            correct_button = ttk.Radiobutton(
                row,
                text="Correct",
                variable=self.editor_answer_var,
                value=index,
            )
            correct_button.pack(side="left", padx=(0, 10))
            self.editor_correct_buttons.append(correct_button)
            ttk.Label(row, text=f"Option {index + 1}", width=10).pack(side="left")
            option_entry = ttk.Entry(row, textvariable=option_var)
            option_entry.pack(
                side="left", fill="x", expand=True, ipady=3
            )
            self.editor_option_entries.append(option_entry)

        self.editor_add_button = ttk.Button(
            frame, text="Add question", command=self._add_editor_question
        )
        self.editor_add_button.pack(anchor="e", pady=(12, 10))
        ttk.Label(frame, text="Questions in this quiz").pack(anchor="w", pady=(4, 5))
        question_frame = ttk.Frame(frame)
        question_frame.pack(fill="both", expand=True)
        self.editor_question_tree = ttk.Treeview(
            question_frame,
            columns=("number", "question", "answer"),
            show="headings",
            selectmode="browse",
            height=7,
        )
        self.editor_question_tree.heading("number", text="#")
        self.editor_question_tree.heading("question", text="Question")
        self.editor_question_tree.heading("answer", text="Correct option")
        self.editor_question_tree.column("number", width=38, anchor="center")
        self.editor_question_tree.column("question", width=300, anchor="w")
        self.editor_question_tree.column("answer", width=105, anchor="center")
        question_scrollbar = ttk.Scrollbar(
            question_frame,
            orient="vertical",
            command=self.editor_question_tree.yview,
        )
        self.editor_question_tree.configure(yscrollcommand=question_scrollbar.set)
        self.editor_question_tree.pack(side="left", fill="both", expand=True)
        question_scrollbar.pack(side="right", fill="y")
        self.editor_question_tree.bind(
            "<<TreeviewSelect>>", self._editor_question_selection_changed
        )

        actions = ttk.Frame(frame)
        actions.pack(fill="x", pady=(10, 6))
        self.editor_remove_button = ttk.Button(
            actions,
            text="Remove selected",
            command=self._remove_editor_question,
            state=tk.DISABLED,
        )
        self.editor_remove_button.pack(side="left")
        self.editor_save_button = ttk.Button(
            actions, text="Save quiz", command=self._save_quiz
        )
        self.editor_save_button.pack(side="right")

        self.editor_status_var = tk.StringVar(
            value="Add at least one question to save."
        )
        self.editor_status_label = ttk.Label(
            frame, textvariable=self.editor_status_var, wraplength=550
        )
        self.editor_status_label.pack(anchor="w", pady=(4, 0))
        self.editor_title_entry.focus_set()

    def _set_editor_status(self, message, error=False):
        self.editor_status_var.set(message)
        self.editor_status_label.configure(
            style="Error.TLabel" if error else "TLabel"
        )

    def _add_editor_question(self):
        text = self.editor_question_var.get().strip()
        options = [variable.get().strip() for variable in self.editor_option_vars]
        answer = self.editor_answer_var.get()
        if not text:
            self._set_editor_status("Enter the question text.", error=True)
            self.editor_question_entry.focus_set()
            return
        if any(not option for option in options):
            self._set_editor_status("Fill in all four answer options.", error=True)
            return
        if answer not in range(4):
            self._set_editor_status("Choose which option is correct.", error=True)
            return

        self.editor_questions.append(
            {"text": text, "options": options, "answer": answer}
        )
        self._refresh_editor_questions()
        self.editor_question_var.set("")
        for variable in self.editor_option_vars:
            variable.set("")
        self.editor_answer_var.set(-1)
        self._set_editor_status(
            f"Question added. {len(self.editor_questions)} question(s) in this quiz."
        )
        self.editor_question_entry.focus_set()

    def _refresh_editor_questions(self):
        for item in self.editor_question_tree.get_children():
            self.editor_question_tree.delete(item)
        for index, question in enumerate(self.editor_questions):
            self.editor_question_tree.insert(
                "",
                "end",
                iid=f"question-{index}",
                values=(
                    index + 1,
                    question["text"],
                    f"Option {question['answer'] + 1}",
                ),
            )
        self._editor_question_selection_changed()

    def _editor_question_selection_changed(self, _event=None):
        if self.editor_window is None or not self.editor_window.winfo_exists():
            return
        selected = bool(self.editor_question_tree.selection())
        can_remove = selected and self.pending_request != "SAVE_QUIZ"
        state = tk.NORMAL if can_remove else tk.DISABLED
        self.editor_remove_button.configure(state=state)

    def _remove_editor_question(self):
        selection = self.editor_question_tree.selection()
        if not selection:
            return
        index = int(selection[0].split("-", 1)[1])
        self.editor_questions.pop(index)
        self._refresh_editor_questions()
        self._set_editor_status(
            f"Question removed. {len(self.editor_questions)} question(s) remain."
        )

    def _save_quiz(self):
        title = self.editor_title_var.get().strip()
        if not title:
            self._set_editor_status("Enter a title for the quiz.", error=True)
            self.editor_title_entry.focus_set()
            return
        if not self.editor_questions:
            self._set_editor_status(
                "Add at least one complete question before saving.", error=True
            )
            return
        if not self.connected or self.connection is None:
            self._set_editor_status(
                "The server connection is unavailable. "
                "Close and reopen the client to reconnect.",
                error=True,
            )
            return
        if self.pending_request is not None:
            self._set_editor_status("Wait for the current server request to finish.")
            return

        quiz = {"title": title, "questions": list(self.editor_questions)}
        self.pending_request = "SAVE_QUIZ"
        self._update_dashboard_controls()
        self.editor_save_button.configure(state=tk.DISABLED)
        self.editor_remove_button.configure(state=tk.DISABLED)
        self._set_editor_status("Saving quiz…")
        self.editor_title_entry.configure(state=tk.DISABLED)
        self.editor_question_entry.configure(state=tk.DISABLED)
        self.editor_add_button.configure(state=tk.DISABLED)
        for entry in self.editor_option_entries:
            entry.configure(state=tk.DISABLED)
        for button in self.editor_correct_buttons:
            button.configure(state=tk.DISABLED)
        try:
            self.connection.send({"type": "SAVE_QUIZ", "quiz": quiz})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _quiz_saved(self):
        self.pending_request = None
        self._close_quiz_editor(force=True)
        self._set_status("Quiz saved. Refreshing the quiz list…")
        self._request_quizzes()

    def _close_quiz_editor(self, force=False):
        if self.editor_window is None:
            return
        if self.pending_request == "SAVE_QUIZ" and not force:
            self._set_editor_status("Wait for the save to finish before closing.")
            return
        window = self.editor_window
        self.editor_window = None
        try:
            window.grab_release()
            window.destroy()
        except tk.TclError:
            pass

    def _connection_failed(self, detail):
        self.authenticating = False
        self.connected = False
        connection = self.connection
        self.connection = None
        if connection is not None:
            connection.stop_polling()
            connection.disconnect()
        if self.logged_in:
            self.pending_request = None
            self._update_dashboard_controls()
            if self.editor_window is not None and self.editor_window.winfo_exists():
                self._set_editor_status(
                    "Connection lost. This draft cannot be saved until you reconnect.",
                    error=True,
                )
                self.editor_save_button.configure(state=tk.DISABLED)
            self._set_status(
                f"Connection lost: {detail}. "
                "Close and reopen the admin client to reconnect.",
                error=True,
            )
            return
        self._set_form_state(tk.NORMAL)
        self.submit_button.configure(text="Connect and sign in", state=tk.NORMAL)
        self._set_status(f"Could not sign in: {detail}", error=True)

    def _set_form_state(self, state):
        self.host_entry.configure(state=state)
        self.password_entry.configure(state=state)

    def _set_status(self, message, error=False):
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "TLabel")

    def _show_dashboard(self):
        self.authenticating = False
        self.pending_request = None
        self.root.unbind("<Return>")
        for widget in self.content.winfo_children():
            widget.destroy()
        ttk.Label(self.content, text="Kahost", font=("TkDefaultFont", 23, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            self.content,
            text="Quiz dashboard",
            font=("TkDefaultFont", 15),
        ).pack(anchor="w", pady=(12, 16))

        toolbar = ttk.Frame(self.content)
        toolbar.pack(fill="x", pady=(0, 7))
        ttk.Label(toolbar, text="Your quizzes").pack(side="left")
        self.refresh_button = ttk.Button(
            toolbar, text="Refresh", command=self._request_quizzes
        )
        self.refresh_button.pack(side="right")
        self.new_quiz_button = ttk.Button(
            toolbar, text="New quiz", command=self._open_quiz_editor
        )
        self.new_quiz_button.pack(side="right", padx=(0, 8))

        list_frame = ttk.Frame(self.content)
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
            self.content,
            text="Create room",
            command=self._create_room,
            state=tk.DISABLED,
        )
        self.create_room_button.pack(fill="x", pady=(12, 8), ipady=4)
        self.join_code_var = tk.StringVar(value="")
        self.join_code_label = ttk.Label(
            self.content,
            textvariable=self.join_code_var,
            font=("TkDefaultFont", 21, "bold"),
        )
        self.join_code_label.pack(anchor="center", pady=(0, 8))

        self.status_var = tk.StringVar(value="Loading quizzes…")
        self.status_label = ttk.Label(
            self.content, textvariable=self.status_var, wraplength=360
        )
        self.status_label.pack(anchor="w", pady=(4, 0))
        ttk.Label(
            self.content,
            text="Quiz editor and room controls are coming next.",
        ).pack(anchor="w", pady=(10, 0))
        self._request_quizzes()

    def close(self):
        if self.connection is not None:
            self.connection.stop_polling()
            self.connection.disconnect()
        self.root.destroy()


def main():
    root = tk.Tk()
    AdminLoginApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
