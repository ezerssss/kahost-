"""Repeatable checks for the admin controller and server message contract."""

import tempfile
import socket
import threading
import time
import unittest
import queue
from unittest.mock import Mock, patch

import game
import quizzes
import server
from admin.app import AdminApp
from admin.connection import AdminConnection
from admin.quiz_editor import QuizEditor
from protocol import decode, encode


class RecordingSocket:
    def __init__(self):
        self.messages = []

    def sendall(self, data):
        line = data.decode().rstrip("\n")
        message = decode(line)
        self.messages.append(message)

    def latest(self, kind, request=None):
        return next(
            (
                message
                for message in reversed(self.messages)
                if message.get("type") == kind
                and (request is None or message.get("request") == request)
            ),
            None,
        )

    def wait_for(self, kind, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            message = self.latest(kind)
            if message is not None:
                return message
            time.sleep(0.01)
        raise AssertionError(f"Timed out waiting for {kind}")


class FakeDashboard:
    def __init__(self):
        self.status = ""
        self.status_error = False
        self.available = True
        self.busy = False
        self.rooms = []
        self.join_code = ""

    def set_status(self, message, error=False):
        self.status = message
        self.status_error = error

    def set_rooms(self, rooms):
        self.rooms = list(rooms)

    def set_available(self, value):
        self.available = value

    def set_busy(self, value):
        self.busy = value

    def show_join_code(self, code):
        self.join_code = code


def make_room(code, state="lobby"):
    return {
        "code": code,
        "title": f"Quiz {code}",
        "players": [],
        "state": state,
        "available": True,
        "pending": set(),
        "results": [],
        "status": "",
    }


def make_app(*rooms):
    app = AdminApp.__new__(AdminApp)
    app.root = None
    app.connection = Mock()
    app.connected = True
    app.logged_in = True
    app.pending_request = None
    app.room_actions = {}
    app.rooms = {room["code"]: room for room in rooms}
    app.room_views = {}
    app.quiz_by_id = {}
    app.pending_create_quiz = None
    app.password = ""
    app.crc_test_var = Mock(get=Mock(return_value=False))
    app.crc_test_feedback = Mock()
    app.crc_test_requests = []
    app.login_view = None
    app.dashboard = FakeDashboard()
    app.editor = None
    return app


class AdminControllerTests(unittest.TestCase):
    def test_question_starts_room_and_leaderboard_ends_matching_room(self):
        first = make_room("1234", state="starting")
        second = make_room("5678")
        app = make_app(first, second)

        app._handle_message(
            {"type": "QUESTION", "code": "1234", "number": 1, "total": 1, "text": "Q"}
        )

        self.assertEqual(first["state"], "running")
        self.assertEqual(second["state"], "lobby")
        app._handle_message(
            {
                "type": "LEADERBOARD",
                "code": "1234",
                "ranking": [{"name": "Ana", "score": 900, "time": 2.0}],
                "accuracy": [],
            }
        )
        self.assertEqual(first["state"], "ended")
        self.assertEqual(second["state"], "lobby")

    def test_start_ack_keeps_starting_until_question_arrives(self):
        room = make_room("1234", state="starting")
        room["pending"].add("START_QUIZ")
        app = make_app(room)
        app.room_actions["START_QUIZ"] = {"code": "1234", "name": None}

        app._handle_message({"type": "OK", "request": "START_QUIZ"})

        self.assertEqual(room["state"], "starting")
        app._handle_message(
            {"type": "QUESTION", "code": "1234", "number": 1, "total": 1, "text": "Q"}
        )
        self.assertEqual(room["state"], "running")

    def test_room_created_message_builds_code_scoped_lobby(self):
        room = make_room("placeholder")
        app = make_app(room)
        app.pending_request = "CREATE_ROOM"
        app.pending_create_quiz = "history"
        app.quiz_by_id = {"history": {"id": "history", "title": "History"}}
        app._open_room = Mock()

        app._handle_message(
            {"type": "ROOM_CREATED", "request": "CREATE_ROOM", "code": "2468", "quiz": "history"}
        )

        created = app.rooms["2468"]
        self.assertEqual(app.dashboard.join_code, "2468")
        self.assertEqual(created["title"], "History")
        self.assertEqual(created["state"], "lobby")
        self.assertIn(created, app.dashboard.rooms)

    def test_lobby_end_closes_room_on_ack_and_server_error_is_room_scoped(self):
        first = make_room("1234")
        second = make_room("5678")
        first["pending"].add("END_QUIZ")
        app = make_app(first, second)
        app.room_actions["END_QUIZ"] = {"code": "1234", "name": None}

        app._handle_message({"type": "OK", "request": "END_QUIZ"})

        self.assertEqual(first["state"], "closed")
        self.assertEqual(second["state"], "lobby")

        second["pending"].add("KICK")
        app.room_actions["KICK"] = {"code": "5678", "name": "Ana"}
        app._handle_message(
            {"type": "ERROR", "request": "KICK", "reason": "no_player"}
        )
        self.assertIn("Ana", second["status"])
        self.assertEqual(first["status"], "Room closed.")

        second["pending"].add("END_QUIZ")
        app.room_actions["END_QUIZ"] = {"code": "5678", "name": None}
        app._handle_message(
            {"type": "ERROR", "request": "END_QUIZ", "reason": "no_room"}
        )
        self.assertEqual(second["state"], "closed")

    def test_two_rooms_run_at_once_and_questions_go_to_their_own_room(self):
        first = make_room("1234", state="running")
        second = make_room("5678")
        app = make_app(first, second)

        app._room_action("START_QUIZ", "5678")
        app.connection.send.assert_called_once()
        self.assertEqual(second["state"], "starting")

        app._handle_message(
            {"type": "QUESTION", "code": "5678", "number": 1, "total": 2, "text": "B"}
        )
        app._handle_message(
            {"type": "QUESTION", "code": "1234", "number": 2, "total": 2, "text": "A"}
        )
        self.assertEqual(second["state"], "running")
        self.assertEqual(first["question"]["text"], "A")
        self.assertEqual(second["question"]["text"], "B")

    def test_wrong_password_feedback_and_disconnect_disable_rooms(self):
        login = Mock()
        app = make_app(make_room("1234"))
        app.logged_in = False
        app.login_view = login
        app._handle_error(
            {"type": "ERROR", "request": "ADMIN_LOGIN", "reason": "wrong_password"}
        )
        login.show_retry.assert_called_once()
        self.assertIn("password", login.set_status.call_args.args[0].lower())

        app._show_dashboard = Mock()
        app._handle_message({"type": "OK", "request": "ADMIN_LOGIN"})
        self.assertTrue(app.logged_in)
        app._show_dashboard.assert_called_once()

        app.logged_in = True
        app.login_view = None
        connection = app.connection
        app._connection_failed("server closed the connection")
        self.assertFalse(app.dashboard.available)
        self.assertFalse(app.rooms["1234"]["available"])
        self.assertIn("Connection lost", app.rooms["1234"]["status"])
        connection.stop_polling.assert_called_once()
        connection.disconnect.assert_called_once()

    def test_save_errors_are_shown_in_editor_and_clear_busy_state(self):
        app = make_app(make_room("1234"))
        editor = Mock()
        app.editor = editor
        app.pending_request = "SAVE_QUIZ"

        app._handle_message(
            {"type": "ERROR", "request": "SAVE_QUIZ", "reason": "bad_quiz"}
        )

        self.assertIsNone(app.pending_request)
        editor.set_saving.assert_called_with(False)
        self.assertIn("rejected", editor.set_status.call_args.args[0].lower())
        app.pending_request = "SAVE_QUIZ"
        app._handle_message(
            {"type": "ERROR", "request": "SAVE_QUIZ", "reason": "quiz_exists"}
        )
        self.assertIn("already exists", editor.set_status.call_args.args[0].lower())


class QuizEditorValidationTests(unittest.TestCase):
    class Value:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    def editor(self):
        editor = QuizEditor.__new__(QuizEditor)
        editor.title_var = self.Value("A quiz")
        editor.question_var = self.Value("Pick A")
        editor.option_vars = [self.Value(value) for value in ("A", "B", "C", "D")]
        editor.answer_var = self.Value(0)
        editor.questions = []
        editor.connected = True
        editor.on_save = Mock()
        editor.set_status = Mock()
        editor._refresh_questions = Mock()
        editor.question_entry = Mock()
        editor.title_entry = Mock()
        return editor

    def test_question_and_quiz_validation_before_save(self):
        editor = self.editor()
        editor.question_var.set(" ")
        editor._add_question()
        self.assertFalse(editor.questions)
        self.assertIn("question", editor.set_status.call_args.args[0].lower())

        editor.question_var.set("Pick A")
        editor.option_vars[2].set(" ")
        editor._add_question()
        self.assertFalse(editor.questions)
        self.assertIn("four", editor.set_status.call_args.args[0].lower())

        editor.option_vars[2].set("C")
        editor.answer_var.set(-1)
        editor._add_question()
        self.assertFalse(editor.questions)
        self.assertIn("correct", editor.set_status.call_args.args[0].lower())

        editor.answer_var.set(0)
        editor._add_question()
        self.assertEqual(len(editor.questions), 1)
        editor.title_var.set(" ")
        editor._save()
        editor.on_save.assert_not_called()
        self.assertIn("title", editor.set_status.call_args.args[0].lower())
        editor.title_var.set("A quiz")
        editor._save()
        editor.on_save.assert_called_once_with(
            {
                "title": "A quiz",
                "questions": [
                    {"text": "Pick A", "options": ["A", "B", "C", "D"], "answer": 0}
                ],
            }
        )


class AdminConnectionTests(unittest.TestCase):
    def test_messages_and_remote_close_are_delivered_to_queue(self):
        client_socket, server_socket = socket.socketpair()
        connection = AdminConnection("unused", 1)
        try:
            with patch(
                "admin.connection.socket.create_connection",
                return_value=client_socket,
            ):
                connection.connect()
            self.assertEqual(
                connection.messages.get(timeout=2)["type"], "CONNECTION_STATUS"
            )
            server_socket.sendall(encode({"type": "OK", "request": "JOIN"}))
            self.assertEqual(
                connection.messages.get(timeout=2),
                {"type": "OK", "request": "JOIN"},
            )
            server_socket.close()
            server_socket = None
            self.assertEqual(
                connection.messages.get(timeout=2)["type"], "CONNECTION_CLOSED"
            )
        finally:
            connection.disconnect()
            if server_socket is not None:
                server_socket.close()


class TcpAdminFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.folder_patch = patch.object(quizzes, "FOLDER", self.temp_dir.name)
        self.folder_patch.start()
        game.rooms.clear()
        self.stop_server = threading.Event()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.accept_thread = threading.Thread(target=self.accept_clients, daemon=True)
        self.accept_thread.start()
        self.connections = []

    def accept_clients(self):
        while not self.stop_server.is_set():
            try:
                client_socket, address = self.listener.accept()
            except OSError:
                return
            threading.Thread(
                target=server.serve,
                args=(client_socket, address),
                daemon=True,
            ).start()

    def tearDown(self):
        for connection in self.connections:
            connection.disconnect()
        self.stop_server.set()
        self.listener.close()
        self.accept_thread.join(timeout=1)
        game.rooms.clear()
        self.folder_patch.stop()
        self.temp_dir.cleanup()

    def connect(self):
        connection = AdminConnection("127.0.0.1", self.port)
        connection.pending = []
        self.connections.append(connection)
        connection.connect()
        self.wait_for(connection, "CONNECTION_STATUS")
        return connection

    @staticmethod
    def wait_for(connection, kind, request=None, timeout=7):
        def matches(message):
            return message.get("type") == kind and (
                request is None or message.get("request") == request
            )

        for index, message in enumerate(connection.pending):
            if matches(message):
                return connection.pending.pop(index)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                message = connection.messages.get(timeout=0.1)
            except queue.Empty:
                continue
            if matches(message):
                return message
            connection.pending.append(message)
        raise AssertionError(f"Timed out waiting for {kind} ({request})")

    def test_admin_and_student_flow_over_tcp(self):
        admin = self.connect()
        admin.send({"type": "ADMIN_LOGIN", "password": "wrong"})
        self.assertEqual(
            self.wait_for(admin, "ERROR", "ADMIN_LOGIN")["reason"], "wrong_password"
        )
        admin.send({"type": "ADMIN_LOGIN", "password": server.ADMIN_PASSWORD})
        self.wait_for(admin, "OK", "ADMIN_LOGIN")

        quiz = {
            "title": "TCP Flow",
            "questions": [
                {"text": "Choose A", "options": ["A", "B", "C", "D"], "answer": 0},
                {"text": "Choose B", "options": ["A", "B", "C", "D"], "answer": 1},
            ],
        }
        admin.send({"type": "SAVE_QUIZ", "quiz": {"title": "", "questions": []}})
        self.assertEqual(self.wait_for(admin, "ERROR", "SAVE_QUIZ")["reason"], "bad_quiz")
        admin.send({"type": "SAVE_QUIZ", "quiz": quiz})
        self.wait_for(admin, "OK", "SAVE_QUIZ")
        admin.send({"type": "SAVE_QUIZ", "quiz": quiz})
        self.assertEqual(self.wait_for(admin, "ERROR", "SAVE_QUIZ")["reason"], "quiz_exists")
        admin.send({"type": "LIST_QUIZZES"})
        listing = self.wait_for(admin, "QUIZ_LIST", "LIST_QUIZZES")
        self.assertEqual(listing["quizzes"][0]["title"], "TCP Flow")

        admin.send({"type": "CREATE_ROOM", "quiz": "tcp-flow"})
        created = self.wait_for(admin, "ROOM_CREATED", "CREATE_ROOM")
        code = created["code"]
        self.assertEqual(created["quiz"], "tcp-flow")
        admin.send({"type": "START_QUIZ", "code": code})
        self.assertEqual(
            self.wait_for(admin, "ERROR", "START_QUIZ")["reason"], "no_players"
        )

        student = self.connect()
        student.send({"type": "JOIN", "code": code, "name": "Lee"})
        self.wait_for(student, "OK", "JOIN")
        lobby = self.wait_for(admin, "LOBBY_UPDATE")
        self.assertEqual(
            (lobby["code"], lobby["quiz"], lobby["players"]),
            (code, "TCP Flow", ["Lee"]),
        )

        admin.send({"type": "KICK", "code": code, "name": "Lee"})
        self.wait_for(admin, "OK", "KICK")
        self.assertEqual(self.wait_for(student, "KICKED")["code"], code)
        self.assertEqual(self.wait_for(admin, "LOBBY_UPDATE")["players"], [])

        student.send({"type": "JOIN", "code": code, "name": "Lee"})
        self.wait_for(student, "OK", "JOIN")
        self.wait_for(admin, "LOBBY_UPDATE")
        admin.send({"type": "START_QUIZ", "code": code})
        self.wait_for(admin, "OK", "START_QUIZ")
        question = self.wait_for(admin, "QUESTION")
        self.assertEqual(question["code"], code)
        self.wait_for(student, "QUESTION")
        student.send({"type": "ANSWER", "choice": 0})
        self.wait_for(student, "OK", "ANSWER")
        self.assertTrue(self.wait_for(student, "RESULT")["correct"])
        admin.send({"type": "END_QUIZ", "code": code})
        self.wait_for(admin, "OK", "END_QUIZ")
        self.assertEqual(self.wait_for(admin, "LEADERBOARD")["code"], code)

        admin.send({"type": "CREATE_ROOM", "quiz": "tcp-flow"})
        lobby_room = self.wait_for(admin, "ROOM_CREATED", "CREATE_ROOM")["code"]
        student.send({"type": "JOIN", "code": lobby_room, "name": "Lee"})
        self.wait_for(student, "OK", "JOIN")
        self.wait_for(admin, "LOBBY_UPDATE")
        admin.send({"type": "END_QUIZ", "code": lobby_room})
        self.wait_for(admin, "OK", "END_QUIZ")
        self.assertEqual(self.wait_for(student, "ROOM_CLOSED")["code"], lobby_room)
        admin.send({"type": "KICK", "code": lobby_room, "name": "Lee"})
        self.assertEqual(self.wait_for(admin, "ERROR", "KICK")["reason"], "no_room")

        admin.send({"type": "CREATE_ROOM", "quiz": "tcp-flow"})
        drop_room = self.wait_for(admin, "ROOM_CREATED", "CREATE_ROOM")["code"]
        student.send({"type": "JOIN", "code": drop_room, "name": "Lee"})
        self.wait_for(student, "OK", "JOIN")
        self.wait_for(admin, "LOBBY_UPDATE")
        admin.disconnect()
        self.assertEqual(self.wait_for(student, "ROOM_CLOSED")["code"], drop_room)


class ServerFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.folder_patch = unittest.mock.patch.object(quizzes, "FOLDER", self.temp_dir.name)
        self.folder_patch.start()
        game.rooms.clear()
        self.admin_socket = RecordingSocket()
        self.admin = {
            "sock": self.admin_socket,
            "admin": False,
            "room": None,
            "name": None,
        }
        server.handle(self.admin, encode({"type": "ADMIN_LOGIN", "password": "wrong"}).decode().rstrip())
        self.assertEqual(self.admin_socket.latest("ERROR")["reason"], "wrong_password")
        self.request(self.admin, {"type": "ADMIN_LOGIN", "password": server.ADMIN_PASSWORD})
        self.assertEqual(self.admin_socket.latest("OK", "ADMIN_LOGIN")["request"], "ADMIN_LOGIN")

    def tearDown(self):
        for room in list(game.rooms.values()):
            if room["state"] == "lobby":
                game.close_room(room)
        game.rooms.clear()
        self.folder_patch.stop()
        self.temp_dir.cleanup()

    @staticmethod
    def request(client, message):
        with game.lock:
            server.handle(client, encode(message).decode().rstrip())

    def create_quiz(self):
        invalid = {"title": "", "questions": []}
        self.request(self.admin, {"type": "SAVE_QUIZ", "quiz": invalid})
        self.assertEqual(self.admin_socket.latest("ERROR")["reason"], "bad_quiz")

        quiz = {
            "title": "Flow Check",
            "questions": [
                {"text": "Pick A", "options": ["A", "B", "C", "D"], "answer": 0}
            ],
        }
        self.request(self.admin, {"type": "SAVE_QUIZ", "quiz": quiz})
        self.assertEqual(self.admin_socket.latest("OK", "SAVE_QUIZ")["request"], "SAVE_QUIZ")
        self.request(self.admin, {"type": "SAVE_QUIZ", "quiz": quiz})
        self.assertEqual(self.admin_socket.latest("ERROR", "SAVE_QUIZ")["reason"], "quiz_exists")
        self.request(self.admin, {"type": "CREATE_ROOM", "quiz": "missing"})
        self.assertEqual(
            self.admin_socket.latest("ERROR", "CREATE_ROOM")["reason"], "no_quiz"
        )
        self.request(self.admin, {"type": "LIST_QUIZZES"})
        listing = self.admin_socket.latest("QUIZ_LIST", "LIST_QUIZZES")
        self.assertEqual(listing["quizzes"][0]["title"], "Flow Check")

    def create_room(self):
        self.request(self.admin, {"type": "CREATE_ROOM", "quiz": "flow-check"})
        reply = self.admin_socket.latest("ROOM_CREATED", "CREATE_ROOM")
        self.assertIsNotNone(reply)
        return reply["code"]

    def test_quiz_room_lobby_kick_start_and_leaderboard(self):
        self.create_quiz()
        code = self.create_room()
        self.assertEqual(game.rooms[code]["quiz"]["title"], "Flow Check")

        student_socket = RecordingSocket()
        student = {"sock": student_socket, "admin": False, "room": None, "name": None}
        self.request(student, {"type": "JOIN", "code": code, "name": "Ana"})
        lobby = self.admin_socket.latest("LOBBY_UPDATE")
        self.assertEqual(lobby["code"], code)
        self.assertEqual(lobby["players"], ["Ana"])

        self.request(self.admin, {"type": "KICK", "code": code, "name": "Ana"})
        self.assertEqual(student_socket.latest("KICKED")["code"], code)
        self.assertEqual(self.admin_socket.latest("LOBBY_UPDATE")["players"], [])
        self.request(self.admin, {"type": "KICK", "code": code, "name": "Ana"})
        self.assertEqual(self.admin_socket.latest("ERROR", "KICK")["reason"], "no_player")

        self.request(student, {"type": "JOIN", "code": code, "name": "Ana"})
        self.request(self.admin, {"type": "START_QUIZ", "code": code})
        self.assertEqual(self.admin_socket.latest("OK", "START_QUIZ")["request"], "START_QUIZ")
        question = self.admin_socket.wait_for("QUESTION")
        self.assertEqual(question["code"], code)
        self.request(student, {"type": "ANSWER", "choice": 0})
        result = student_socket.wait_for("RESULT")
        self.assertTrue(result["correct"])
        leaderboard = self.admin_socket.wait_for("LEADERBOARD", timeout=7)
        self.assertEqual(leaderboard["code"], code)

    def test_lobby_end_notifies_student_but_not_admin(self):
        self.create_quiz()
        code = self.create_room()
        student_socket = RecordingSocket()
        student = {"sock": student_socket, "admin": False, "room": None, "name": None}
        self.request(student, {"type": "JOIN", "code": code, "name": "Ana"})
        self.request(self.admin, {"type": "END_QUIZ", "code": code})
        self.assertEqual(self.admin_socket.latest("OK", "END_QUIZ")["request"], "END_QUIZ")
        self.assertEqual(student_socket.latest("ROOM_CLOSED")["code"], code)
        self.assertIsNone(self.admin_socket.latest("ROOM_CLOSED"))


if __name__ == "__main__":
    unittest.main()
