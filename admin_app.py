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
                self._set_status("The server created a room without a join code.", error=True)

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
            self._set_status(
                f"Connection lost: {detail}. Close and reopen the admin client to reconnect.",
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
