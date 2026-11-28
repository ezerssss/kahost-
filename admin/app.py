"""Application controller for the Kahost admin client."""

import tkinter as tk
from tkinter import ttk

from admin.connection import AdminConnection
from admin.dashboard_view import DashboardView
from admin.login_view import LoginView
from admin.quiz_editor import QuizEditor
from protocol import PORT


class AdminApp:
    def __init__(self, root):
        self.root = root
        self.connection = None
        self.connected = False
        self.logged_in = False
        self.pending_request = None
        self.password = ""
        self.login_view = None
        self.dashboard = None
        self.editor = None

        root.title("Kahost Admin")
        root.geometry("500x540")
        root.minsize(430, 440)
        root.protocol("WM_DELETE_WINDOW", self.close)
        ttk.Style(root).configure("Error.TLabel", foreground="#a12d2d")
        self.login_view = LoginView(root, self._connect)

    def _connect(self, host, password):
        self.password = password
        if self.connected:
            self._send_login()
            return
        self.connection = AdminConnection(host, PORT)
        self.connection.start_polling(self.root, self._handle_message)
        self.login_view.set_busy(True)
        self.login_view.set_status(f"Connecting to {host}…")
        try:
            self.connection.connect()
        except RuntimeError as error:
            self._connection_failed(str(error))

    def _send_login(self):
        self.login_view.set_busy(True)
        self.login_view.set_status("Connected. Signing in…")
        try:
            self.connection.send({"type": "ADMIN_LOGIN", "password": self.password})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _handle_message(self, message):
        kind = message.get("type")
        if kind == "CONNECTION_STATUS" and message.get("status") == "connected":
            self.connected = True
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
            self._handle_error(message)
        elif kind == "OK" and message.get("request") == "ADMIN_LOGIN":
            if not self.logged_in:
                self.logged_in = True
                self._show_dashboard()
        elif (
            kind == "QUIZ_LIST"
            and message.get("request") == "LIST_QUIZZES"
            and self.pending_request == "LIST_QUIZZES"
        ):
            self.pending_request = None
            self.dashboard.set_busy(False)
            self.dashboard.set_quizzes(self._valid_quizzes(message.get("quizzes")))
        elif (
            kind == "ROOM_CREATED"
            and message.get("request") == "CREATE_ROOM"
            and self.pending_request == "CREATE_ROOM"
        ):
            self.pending_request = None
            self.dashboard.set_busy(False)
            code = message.get("code")
            if code:
                self.dashboard.show_join_code(code)
                self.dashboard.set_status(
                    "Room created. Share this code with students."
                )
            else:
                self.dashboard.set_status(
                    "The server created a room without a join code.", error=True
                )
        elif (
            kind == "OK"
            and message.get("request") == "SAVE_QUIZ"
            and self.pending_request == "SAVE_QUIZ"
        ):
            self._quiz_saved()

    def _handle_error(self, message):
        request = message.get("request")
        if request == "ADMIN_LOGIN" and not self.logged_in:
            self.login_view.show_retry()
            reason = message.get("reason")
            detail = (
                "The password was not accepted."
                if reason == "wrong_password"
                else f"Sign-in failed: {reason or 'server error'}."
            )
            self.login_view.set_status(detail, error=True)
            return

        if self.pending_request is None or request != self.pending_request:
            return
        failed_request = self.pending_request
        self.pending_request = None
        self.dashboard.set_busy(False)
        reason = message.get("reason", "server error")

        if failed_request == "LIST_QUIZZES":
            self.dashboard.set_status(f"Could not load quizzes: {reason}.", error=True)
        elif failed_request == "CREATE_ROOM":
            self.dashboard.set_status(
                f"Could not create the room: {reason}.", error=True
            )
        elif failed_request == "SAVE_QUIZ":
            self._show_save_error(reason)

    def _show_save_error(self, reason):
        messages = {
            "bad_quiz": "The server rejected the quiz. Check its title and questions.",
            "quiz_exists": "A quiz with that title already exists. Change the title.",
        }
        detail = messages.get(reason, f"Could not save the quiz: {reason}.")
        if self.editor is not None:
            self.editor.set_saving(False)
            self.editor.set_status(detail, error=True)
        else:
            self.dashboard.set_status(detail, error=True)

    @staticmethod
    def _valid_quizzes(quizzes):
        if not isinstance(quizzes, list):
            return []
        return [
            quiz
            for quiz in quizzes
            if isinstance(quiz, dict) and isinstance(quiz.get("id"), str)
        ]

    def _show_dashboard(self):
        self.login_view.frame.destroy()
        self.login_view = None
        self.dashboard = DashboardView(
            self.root,
            on_refresh=self._request_quizzes,
            on_new_quiz=self._open_quiz_editor,
            on_create_room=self._create_room,
        )
        self.dashboard.set_status("Loading quizzes…")
        self._request_quizzes()

    def _request_quizzes(self):
        if not self.connected or self.pending_request is not None:
            return
        self.pending_request = "LIST_QUIZZES"
        self.dashboard.set_busy(True)
        self.dashboard.set_status("Loading quizzes…")
        try:
            self.connection.send({"type": "LIST_QUIZZES"})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _create_room(self, quiz_id):
        if not self.connected or self.pending_request is not None:
            self.dashboard.set_status("Wait for the current request to finish.")
            return
        self.pending_request = "CREATE_ROOM"
        self.dashboard.set_busy(True)
        self.dashboard.clear_join_code()
        self.dashboard.set_status("Creating room…")
        try:
            self.connection.send({"type": "CREATE_ROOM", "quiz": quiz_id})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _open_quiz_editor(self):
        if not self.connected or self.pending_request is not None:
            self.dashboard.set_status("Wait for the current request to finish.")
            return
        if self.editor is not None:
            self.editor.lift()
            return
        self.editor = QuizEditor(
            self.root, on_save=self._save_quiz, on_close=self._editor_closed
        )

    def _editor_closed(self):
        self.editor = None

    def _save_quiz(self, quiz):
        if not self.connected or self.pending_request is not None:
            if self.editor is not None:
                self.editor.set_status("Wait for the current request to finish.")
            return
        self.pending_request = "SAVE_QUIZ"
        self.dashboard.set_busy(True)
        self.editor.set_saving(True)
        self.editor.set_status("Saving quiz…")
        try:
            self.connection.send({"type": "SAVE_QUIZ", "quiz": quiz})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _quiz_saved(self):
        self.pending_request = None
        if self.editor is not None:
            self.editor.close(force=True)
        self.dashboard.set_status("Quiz saved. Refreshing the quiz list…")
        self._request_quizzes()

    def _connection_failed(self, detail):
        self.connected = False
        connection = self.connection
        self.connection = None
        if connection is not None:
            connection.stop_polling()
            connection.disconnect()
        if not self.logged_in:
            self.login_view.set_busy(False)
            self.login_view.set_status(f"Could not sign in: {detail}", error=True)
            return

        self.pending_request = None
        self.dashboard.set_available(False)
        self.dashboard.set_busy(False)
        self.dashboard.set_status(
            f"Connection lost: {detail}. "
            "Close and reopen the admin client to reconnect.",
            error=True,
        )
        if self.editor is not None:
            self.editor.set_connected(False)

    def _set_status(self, message, error=False):
        if self.dashboard is not None:
            self.dashboard.set_status(message, error)
        elif self.login_view is not None:
            self.login_view.set_status(message, error)

    def close(self):
        if self.editor is not None:
            self.editor.close(force=True)
        if self.connection is not None:
            self.connection.stop_polling()
            self.connection.disconnect()
        self.root.destroy()


def main():
    root = tk.Tk()
    AdminApp(root)
    root.mainloop()

