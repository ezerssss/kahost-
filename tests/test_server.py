import os
import socket
import tempfile
import threading
import time
import unittest

import game
import quizzes
import server
from protocol import checksum, decode, receive, send

MATH = {
    "title": "Math",
    "questions": [
        {"text": "1 + 1", "options": ["1", "2", "3", "4"], "answer": 1},
        {"text": "2 + 2", "options": ["2", "3", "4", "5"], "answer": 2},
    ],
}

port = None


def setUpModule():
    global port
    quizzes.FOLDER = tempfile.mkdtemp()
    quizzes.save_quiz(MATH)
    game.QUESTION_SECONDS = 2
    game.RESULT_SECONDS = 0.2

    listener = socket.create_server(("localhost", 0))
    port = listener.getsockname()[1]
    threading.Thread(target=accept, args=(listener,), daemon=True).start()


def accept(listener):
    while True:
        sock, address = listener.accept()
        threading.Thread(target=server.serve, args=(sock, address), daemon=True).start()


class Client:
    def __init__(self):
        self.sock = socket.create_connection(("localhost", port))
        self.sock.settimeout(5)
        self.lines = receive(self.sock)
        self.unread = []

    def send(self, message, corrupt=False):
        send(self.sock, message, corrupt)

    def wait(self, key, value):
        for message in self.unread:
            if message.get(key) == value:
                self.unread.remove(message)
                return message

        for line in self.lines:
            message = decode(line)

            if message.get(key) == value:
                return message

            self.unread.append(message)

        raise ConnectionError(f"closed while waiting for {key} {value}")

    def next(self, kind):
        return self.wait("type", kind)

    def call(self, message):
        self.send(message)
        return self.wait("request", message["type"])

    def close(self):
        self.sock.close()


class ServerTest(unittest.TestCase):
    def connect(self):
        client = Client()
        self.addCleanup(client.close)
        return client

    def login(self):
        admin = self.connect()
        self.assertEqual(admin.call({"type": "ADMIN_LOGIN", "password": "kahost"})["type"], "OK")
        return admin

    def open_room(self, admin, quiz="math"):
        return admin.call({"type": "CREATE_ROOM", "quiz": quiz})["code"]

    def join(self, code, name):
        student = self.connect()
        self.assertEqual(student.call({"type": "JOIN", "code": code, "name": name})["type"], "OK")
        return student

    def assertRefused(self, reply, reason):
        self.assertEqual((reply["type"], reply["reason"]), ("ERROR", reason))


class LoginTest(ServerTest):
    def test_login(self):
        client = self.connect()
        self.assertRefused(client.call({"type": "LIST_QUIZZES"}), "not_admin")
        self.assertRefused(client.call({"type": "ADMIN_LOGIN", "password": "nope"}), "wrong_password")
        self.assertEqual(client.call({"type": "ADMIN_LOGIN", "password": "kahost"})["type"], "OK")
        self.assertEqual(client.call({"type": "LIST_QUIZZES"})["type"], "QUIZ_LIST")


class MessageTest(ServerTest):
    def test_bad_crc(self):
        client = self.connect()
        client.send({"type": "ADMIN_LOGIN", "password": "kahost"}, corrupt=True)
        reply = client.next("ERROR")
        self.assertEqual((reply["reason"], reply["request"]), ("bad_crc", None))

    def test_unreadable_messages(self):
        client = self.connect()
        self.assertRefused(client.call({"type": "NOPE"}), "unknown_type")
        self.assertRefused(client.call({"type": "JOIN"}), "bad_message")

        client.sock.sendall(f"{checksum('hi')} hi\n".encode())
        reply = client.next("ERROR")
        self.assertEqual((reply["reason"], reply["request"]), ("bad_message", None))

        client.send([1])
        reply = client.next("ERROR")
        self.assertEqual((reply["reason"], reply["request"]), ("unknown_type", None))


class QuizTest(ServerTest):
    def test_save_and_list(self):
        admin = self.login()
        quiz = {
            "title": "Science Facts!",
            "questions": [{"text": "Water?", "options": ["H2O", "CO2", "O2", "N2"], "answer": 0}],
        }

        self.assertEqual(admin.call({"type": "SAVE_QUIZ", "quiz": quiz})["type"], "OK")
        self.assertTrue(os.path.exists(os.path.join(quizzes.FOLDER, "science-facts.json")))
        self.assertRefused(admin.call({"type": "SAVE_QUIZ", "quiz": quiz}), "quiz_exists")

        listed = admin.call({"type": "LIST_QUIZZES"})["quizzes"]
        self.assertIn({"id": "science-facts", "title": "Science Facts!", "questions": 1}, listed)

    def test_invalid_quizzes(self):
        admin = self.login()
        good = {"text": "Q", "options": ["a", "b", "c", "d"], "answer": 0}
        three = {"text": "Q", "options": ["a", "b", "c"], "answer": 0}
        blank = {"text": "Q", "options": ["a", "b", "c", " "], "answer": 0}
        far = {"text": "Q", "options": ["a", "b", "c", "d"], "answer": 4}
        bad = [
            {"title": "", "questions": [good]},
            {"title": "Empty", "questions": []},
            {"title": "Three", "questions": [three]},
            {"title": "Blank", "questions": [blank]},
            {"title": "Far", "questions": [far]},
        ]

        for quiz in bad:
            self.assertRefused(admin.call({"type": "SAVE_QUIZ", "quiz": quiz}), "bad_quiz")

    def test_path_traversal(self):
        admin = self.login()
        self.assertRefused(admin.call({"type": "CREATE_ROOM", "quiz": "../server"}), "no_quiz")
        self.assertRefused(admin.call({"type": "CREATE_ROOM", "quiz": "Math"}), "no_quiz")


class RoomTest(ServerTest):
    def test_two_rooms_and_join(self):
        admin = self.login()
        first = self.open_room(admin)
        second = self.open_room(admin)
        self.assertNotEqual(first, second)

        ana = self.join(first, "  Ana ")
        update = admin.next("LOBBY_UPDATE")
        self.assertEqual((update["code"], update["quiz"], update["players"]), (first, "Math", ["Ana"]))
        self.assertEqual(ana.next("LOBBY_UPDATE")["players"], ["Ana"])

        other = self.connect()
        self.assertRefused(other.call({"type": "JOIN", "code": first, "name": "Ana"}), "name_taken")
        self.assertRefused(other.call({"type": "JOIN", "code": first, "name": "  "}), "bad_name")
        self.assertRefused(other.call({"type": "JOIN", "code": "nope", "name": "Ben"}), "no_room")
        self.assertRefused(ana.call({"type": "JOIN", "code": second, "name": "Ana"}), "already_in_room")

    def test_kick_and_rejoin(self):
        admin = self.login()
        code = self.open_room(admin)
        ana = self.join(code, "Ana")
        admin.next("LOBBY_UPDATE")

        self.assertEqual(admin.call({"type": "KICK", "code": code, "name": "Ana"})["type"], "OK")
        self.assertEqual(ana.next("KICKED")["code"], code)
        self.assertEqual(admin.next("LOBBY_UPDATE")["players"], [])
        self.assertRefused(admin.call({"type": "KICK", "code": code, "name": "Ana"}), "no_player")

        self.assertEqual(ana.call({"type": "JOIN", "code": code, "name": "Ana"})["type"], "OK")

    def test_start_rules(self):
        admin = self.login()
        code = self.open_room(admin)
        self.assertRefused(admin.call({"type": "START_QUIZ", "code": code}), "no_players")
        self.assertRefused(admin.call({"type": "START_QUIZ", "code": "nope"}), "no_room")

        self.join(code, "Ana")
        self.assertEqual(admin.call({"type": "START_QUIZ", "code": code})["type"], "OK")
        self.assertRefused(admin.call({"type": "START_QUIZ", "code": code}), "already_started")

        late = self.connect()
        self.assertRefused(late.call({"type": "JOIN", "code": code, "name": "Ben"}), "room_locked")

    def test_answer_outside_question(self):
        admin = self.login()
        loner = self.connect()
        self.assertRefused(loner.call({"type": "ANSWER", "choice": 0}), "not_in_room")

        ana = self.join(self.open_room(admin), "Ana")
        self.assertRefused(ana.call({"type": "ANSWER", "choice": 0}), "no_question")

    def test_end_in_lobby(self):
        admin = self.login()
        code = self.open_room(admin)
        ana = self.join(code, "Ana")

        self.assertEqual(admin.call({"type": "END_QUIZ", "code": code})["type"], "OK")
        self.assertEqual(ana.next("ROOM_CLOSED")["code"], code)
        self.assertEqual(ana.call({"type": "JOIN", "code": self.open_room(admin), "name": "Ana"})["type"], "OK")

    def test_admin_disconnect_closes_lobby(self):
        admin = self.login()
        code = self.open_room(admin)
        ana = self.join(code, "Ana")

        admin.close()
        self.assertEqual(ana.next("ROOM_CLOSED")["code"], code)


class GameTest(ServerTest):
    def test_full_game(self):
        admin = self.login()
        code = self.open_room(admin)
        ana = self.join(code, "Ana")
        ben = self.join(code, "Ben")
        admin.call({"type": "START_QUIZ", "code": code})

        question = ana.next("QUESTION")
        self.assertEqual(question["code"], code)
        self.assertEqual((question["number"], question["total"], question["seconds"]), (1, 2, 2))
        self.assertNotIn("answer", question)
        self.assertEqual(admin.next("QUESTION")["code"], code)
        ben.next("QUESTION")

        asked = time.monotonic()
        self.assertEqual(ana.call({"type": "ANSWER", "choice": 1})["type"], "OK")
        self.assertRefused(ana.call({"type": "ANSWER", "choice": 1}), "already_answered")
        self.assertRefused(ben.call({"type": "ANSWER", "choice": 7}), "bad_choice")
        ben.call({"type": "ANSWER", "choice": 0})

        right = ana.next("RESULT")
        wrong = ben.next("RESULT")
        self.assertLess(time.monotonic() - asked, 1.5)
        self.assertTrue(right["correct"])
        self.assertTrue(850 <= right["points"] <= 1000)
        self.assertEqual(right["score"], right["points"])
        self.assertEqual((wrong["correct"], wrong["points"], wrong["answer"]), (False, 0, 1))

        ben.next("QUESTION")
        ana.close()
        timeout = ben.next("RESULT")
        self.assertEqual((timeout["correct"], timeout["points"]), (False, 0))

        board = admin.next("LEADERBOARD")
        self.assertEqual(ben.next("LEADERBOARD"), board)
        self.assertEqual(board["code"], code)
        self.assertEqual([p["name"] for p in board["ranking"]], ["Ana", "Ben"])
        self.assertEqual(board["ranking"][0]["score"], right["score"])
        self.assertEqual([a["percent"] for a in board["accuracy"]], [50, 0])
        self.assertEqual(board["accuracy"][0]["question"], "1 + 1")

        self.assertEqual(ben.call({"type": "JOIN", "code": self.open_room(admin), "name": "Ben"})["type"], "OK")

    def test_end_during_quiz(self):
        admin = self.login()
        code = self.open_room(admin)
        ana = self.join(code, "Ana")
        admin.call({"type": "START_QUIZ", "code": code})
        ana.next("QUESTION")

        self.assertEqual(admin.call({"type": "END_QUIZ", "code": code})["type"], "OK")
        self.assertEqual(ana.next("RESULT")["points"], 0)

        board = ana.next("LEADERBOARD")
        self.assertEqual(len(board["accuracy"]), 1)
        self.assertNotIn("QUESTION", [m["type"] for m in ana.unread])

    def test_admin_disconnect_keeps_running_game(self):
        admin = self.login()
        code = self.open_room(admin)
        ana = self.join(code, "Ana")
        admin.call({"type": "START_QUIZ", "code": code})
        ana.next("QUESTION")

        admin.close()
        ana.call({"type": "ANSWER", "choice": 1})
        self.assertTrue(ana.next("RESULT")["correct"])
        ana.next("QUESTION")


if __name__ == "__main__":
    unittest.main()
