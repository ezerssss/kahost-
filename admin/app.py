"""Application controller for the Kahost admin client."""

import tkinter as tk
from tkinter import ttk

from admin.connection import AdminConnection
from admin.dashboard_view import DashboardView
from admin.login_view import LoginView
from admin.quiz_editor import QuizEditor
from admin.room_view import RoomView
from protocol import PORT


class AdminApp:
    def __init__(self, root):
        self.root = root
        self.connection = None
        self.connected = False
        self.logged_in = False
        self.pending_request = None
        self.room_actions = {}
        self.rooms = {}
        self.room_views = {}
        self.quiz_by_id = {}
        self.pending_create_quiz = None
        self.active_room_code = None
        self.password = ""
        self.crc_test_var = tk.BooleanVar(value=False)
        self.crc_test_feedback = tk.StringVar(value="")
        self.crc_test_requests = []
        self.login_view = None
        self.dashboard = None
        self.editor = None

        root.title("Kahost Admin")
        root.geometry("620x720")
        root.minsize(520, 600)
        root.protocol("WM_DELETE_WINDOW", self.close)
        ttk.Style(root).configure("Error.TLabel", foreground="#a12d2d")
        crc_bar = ttk.Frame(root, padding=(14, 8, 14, 0))
        crc_bar.pack(fill="x", side="top")
        ttk.Checkbutton(
            crc_bar,
            text="Corrupt next message (CRC test)",
            variable=self.crc_test_var,
            command=self._crc_switch_changed,
        ).pack(anchor="w")
        ttk.Label(
            crc_bar, textvariable=self.crc_test_feedback, wraplength=520
        ).pack(anchor="w", padx=(22, 0))
        self.login_view = LoginView(root, self._connect)

    def _crc_switch_changed(self):
        self.crc_test_feedback.set(
            "Next outgoing message will have an invalid CRC."
            if self.crc_test_var.get()
            else (
                "Waiting for the server to reject the CRC test message."
                if self.crc_test_requests
                else ""
            )
        )

    def _send_message(self, message):
        corrupt = self.crc_test_var.get()
        self.connection.send(message, corrupt=corrupt)
        if corrupt:
            self.crc_test_var.set(False)
            request = message.get("type")
            code = message.get("code")
            self.crc_test_requests.append({"request": request, "code": code})
            self.crc_test_feedback.set(
                f"Sent {request or 'message'} with invalid CRC; waiting for server."
            )
            status = "Sent with invalid CRC; waiting for the server's rejection."
            if request == "ADMIN_LOGIN" and self.login_view is not None:
                self.login_view.set_status(status)
            elif request in ("LIST_QUIZZES", "CREATE_ROOM"):
                if self.dashboard is not None:
                    self.dashboard.set_status(status)
            elif request == "SAVE_QUIZ" and self.editor is not None:
                self.editor.set_status(status)
            elif code in self.rooms:
                self.rooms[code]["status"] = status
                self.rooms[code]["status_error"] = False
                self._refresh_room(code)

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
            self._send_message({"type": "ADMIN_LOGIN", "password": self.password})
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
            quizzes = self._valid_quizzes(message.get("quizzes"))
            self.quiz_by_id = {quiz["id"]: quiz for quiz in quizzes}
            self.dashboard.set_quizzes(quizzes)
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
                quiz = self.quiz_by_id.get(self.pending_create_quiz, {})
                room = {
                    "code": code,
                    "quiz_id": self.pending_create_quiz,
                    "title": quiz.get("title", self.pending_create_quiz or "Quiz"),
                    "players": [],
                    "state": "lobby",
                    "available": True,
                    "pending": set(),
                    "results": [],
                    "status": "Waiting for students to join.",
                }
                self.rooms[code] = room
                self._refresh_room_list()
                self.dashboard.set_status("Room created. Share its code with students.")
                self._open_room(code)
            else:
                self.dashboard.set_status(
                    "The server created a room without a join code.", error=True
                )
            self.pending_create_quiz = None
        elif (
            kind == "OK"
            and message.get("request") == "SAVE_QUIZ"
            and self.pending_request == "SAVE_QUIZ"
        ):
            self._quiz_saved()
        elif kind == "OK" and message.get("request") in self.room_actions:
            self._room_action_succeeded(message.get("request"))
        elif kind == "LOBBY_UPDATE":
            self._lobby_updated(message)
        elif kind == "QUESTION":
            self._question_received(message)
        elif kind == "LEADERBOARD":
            self._leaderboard_received(message)
        elif kind == "ROOM_CLOSED":
            self._room_closed(message)

    def _handle_error(self, message):
        request = message.get("request")
        if message.get("reason") == "bad_crc" and request is None:
            self._crc_test_rejected()
            return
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

        if request in self.room_actions:
            self._room_action_failed(request, message.get("reason", "server error"))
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

    def _crc_test_rejected(self):
        sent = self.crc_test_requests.pop(0) if self.crc_test_requests else None
        request = sent.get("request") if sent else None
        self.crc_test_feedback.set("Server rejected the test message: invalid CRC.")

        if request == "ADMIN_LOGIN" and not self.logged_in:
            self.login_view.show_retry()
            self.login_view.set_status(
                "The server rejected the test message because its CRC was invalid.",
                error=True,
            )
            return

        if request in ("LIST_QUIZZES", "CREATE_ROOM", "SAVE_QUIZ"):
            if self.pending_request == request:
                self.pending_request = None
            if self.dashboard is not None:
                self.dashboard.set_busy(False)
                self.dashboard.set_status(
                    "The server rejected this message because its CRC was invalid.",
                    error=True,
                )
            if request == "SAVE_QUIZ" and self.editor is not None:
                self.editor.set_saving(False)
                self.editor.set_status(
                    "The server rejected this save because its CRC was invalid.",
                    error=True,
                )
            if request == "CREATE_ROOM":
                self.pending_create_quiz = None
            return

        if request in ("START_QUIZ", "END_QUIZ", "KICK"):
            action = self.room_actions.pop(request, None)
            if action is not None:
                room = self.rooms.get(action["code"])
                if room is not None:
                    room["pending"].discard(request)
                    if request == "START_QUIZ" and room["state"] == "starting":
                        room["state"] = "lobby"
                        if self.active_room_code == room["code"]:
                            self.active_room_code = None
                    room["status"] = "Server rejected this action: invalid CRC."
                    room["status_error"] = True
                    self._refresh_room(room["code"])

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
            on_open_room=self._open_room,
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
            self._send_message({"type": "LIST_QUIZZES"})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _create_room(self, quiz_id):
        if not self.connected or self.pending_request is not None:
            self.dashboard.set_status("Wait for the current request to finish.")
            return
        self.pending_request = "CREATE_ROOM"
        self.pending_create_quiz = quiz_id
        self.dashboard.set_busy(True)
        self.dashboard.clear_join_code()
        self.dashboard.set_status("Creating room…")
        try:
            self._send_message({"type": "CREATE_ROOM", "quiz": quiz_id})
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
            self.root,
            on_save=self._save_quiz,
            on_close=self._editor_closed,
            crc_test_var=self.crc_test_var,
            on_crc_switch_changed=self._crc_switch_changed,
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
            self._send_message({"type": "SAVE_QUIZ", "quiz": quiz})
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _quiz_saved(self):
        self.pending_request = None
        if self.editor is not None:
            self.editor.close(force=True)
        self.dashboard.set_status("Quiz saved. Refreshing the quiz list…")
        self._request_quizzes()

    def _open_room(self, code):
        room = self.rooms.get(code)
        if room is None:
            return
        view = self.room_views.get(code)
        if view is not None:
            view.lift()
            return
        self.room_views[code] = RoomView(
            self.root, room, self._room_action, self._room_view_closed
        )

    def _room_view_closed(self, code):
        self.room_views.pop(code, None)

    def _room_action(self, request, code, name=None):
        room = self.rooms.get(code)
        if room is None or not room.get("available"):
            return
        if request in self.room_actions:
            room["status"] = f"Wait for the current {request.lower()} request to finish."
            room["status_error"] = False
            self._refresh_room(code)
            return
        if request == "START_QUIZ":
            active = next(
                (
                    other
                    for other in self.rooms.values()
                    if other["code"] != code
                    and other["state"] in ("starting", "running", "ending")
                ),
                None,
            )
            if active is not None:
                phase = "starting" if active["state"] == "starting" else "running"
                room["status"] = (
                    f"Room {active['code']} is already {phase}. The server's QUESTION "
                    "messages do not include a room code, so only one quiz can run "
                    "at a time in this client."
                )
                room["status_error"] = True
                self._refresh_room(code)
                return
            room["state"] = "starting"
            room["status"] = "Starting quiz…"
        elif request == "END_QUIZ":
            room["status"] = "Ending quiz…"
        elif request == "KICK":
            room["status"] = f"Removing {name}…"
        payload = {"type": request, "code": code}
        if request == "KICK":
            payload["name"] = name
        self.room_actions[request] = {"code": code, "name": name}
        room["pending"].add(request)
        self._refresh_room(code)
        try:
            self._send_message(payload)
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _room_action_succeeded(self, request):
        action = self.room_actions.pop(request)
        room = self.rooms.get(action["code"])
        if room is None:
            return
        room["pending"].discard(request)
        room["status_error"] = False
        if request == "START_QUIZ":
            room["state"] = "starting"
            room["status"] = "Start accepted. Waiting for the first question."
            self.active_room_code = room["code"]
        elif request == "END_QUIZ":
            if room["state"] == "lobby":
                room["state"] = "closed"
                room["status"] = "Room closed."
            else:
                room["state"] = "ending"
                room["status"] = "The quiz will end after the current question."
        elif request == "KICK":
            room["status"] = f"Removed {action['name']}. Updating the lobby…"
        self._refresh_room(room["code"])

    def _room_action_failed(self, request, reason):
        action = self.room_actions.pop(request)
        room = self.rooms.get(action["code"])
        if room is None:
            return
        room["pending"].discard(request)
        if request == "START_QUIZ":
            if reason == "already_started":
                room["state"] = "starting"
                room["status"] = "Quiz is starting. Waiting for its first question."
                self.active_room_code = room["code"]
            else:
                room["state"] = "lobby"
        if reason == "no_room":
            room["state"] = "closed"
            if self.active_room_code == room["code"]:
                self.active_room_code = None
        messages = {
            "no_room": "The server no longer has this room.",
            "already_started": "Quiz already started. Waiting for its next question.",
            "no_players": "At least one student must join before starting.",
            "no_player": f"{action['name']} is no longer in this room.",
        }
        room["status"] = messages.get(
            reason, f"{request.replace('_', ' ').title()} failed: {reason}."
        )
        room["status_error"] = True
        self._refresh_room(room["code"])

    def _lobby_updated(self, message):
        room = self.rooms.get(message.get("code"))
        if room is None:
            return
        room["title"] = message.get("quiz", room["title"])
        players = message.get("players", [])
        room["players"] = [name for name in players if isinstance(name, str)]
        if room["state"] == "lobby":
            room["status"] = (
                "Waiting for students to join."
                if not room["players"]
                else f"{len(room['players'])} student(s) in the lobby."
            )
            room["status_error"] = False
        self._refresh_room(room["code"])

    def _question_received(self, message):
        # QUESTION has no room code in the current protocol. The client limits
        # active quizzes to one so this event can be assigned without guessing.
        room = self.rooms.get(self.active_room_code)
        if room is None or room["state"] not in ("starting", "running", "ending"):
            return
        if room["state"] in ("starting", "lobby"):
            room["state"] = "running"
        room["question"] = {
            "number": message.get("number"),
            "total": message.get("total"),
            "text": message.get("text", ""),
        }
        room["status"] = (
            "Question in progress. This will be the final question."
            if room["state"] == "ending"
            else "Question in progress."
        )
        room["status_error"] = False
        self._refresh_room(room["code"])

    def _leaderboard_received(self, message):
        room = self.rooms.get(message.get("code"))
        if room is None:
            return
        room["state"] = "ended"
        room["question"] = None
        ranking = [
            f"{entry.get('name', 'Student')}: {entry.get('score', 0)} points "
            f"({entry.get('time', 0)} s)"
            for entry in message.get("ranking", [])
            if isinstance(entry, dict)
        ]
        accuracy = [
            f"{entry.get('percent', 0)}% correct: {entry.get('question', '')}"
            for entry in message.get("accuracy", [])
            if isinstance(entry, dict)
        ]
        room["results"] = ranking
        if accuracy:
            room["results"].extend(["Question accuracy", *accuracy])
        room["status"] = "Quiz ended. Final leaderboard received."
        room["status_error"] = False
        if self.active_room_code == room["code"]:
            self.active_room_code = None
        self._refresh_room(room["code"])

    def _room_closed(self, message):
        room = self.rooms.get(message.get("code"))
        if room is None:
            return
        room["state"] = "closed"
        room["status"] = "Room closed."
        if self.active_room_code == room["code"]:
            self.active_room_code = None
        self._refresh_room(room["code"])

    def _refresh_room(self, code):
        view = self.room_views.get(code)
        if view is not None:
            view.refresh(self.rooms[code])
        self._refresh_room_list()

    def _refresh_room_list(self):
        if self.dashboard is not None:
            self.dashboard.set_rooms(list(self.rooms.values()))

    def _refresh_rooms_and_views(self):
        for code, view in list(self.room_views.items()):
            view.refresh(self.rooms[code])
        self._refresh_room_list()

    def _connection_failed(self, detail):
        self.connected = False
        if self.crc_test_requests:
            self.crc_test_requests.clear()
            self.crc_test_feedback.set(
                "Connection ended before the CRC test result arrived."
            )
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
        self.room_actions.clear()
        self.dashboard.set_available(False)
        self.dashboard.set_busy(False)
        self.dashboard.set_status(
            f"Connection lost: {detail}. "
            "Close and reopen the admin client to reconnect.",
            error=True,
        )
        if self.editor is not None:
            self.editor.set_connected(False)
        for room in self.rooms.values():
            room["available"] = False
            room["status"] = "Connection lost. Room controls are unavailable."
            room["status_error"] = True
            room["pending"].clear()
        self._refresh_rooms_and_views()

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

