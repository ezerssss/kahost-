import os
import socket
import threading

from game import (
    add_player,
    close_room,
    create_room,
    lock,
    record_answer,
    remove_player,
    rooms,
    send_to,
    start_quiz,
)
from protocol import PORT, decode, receive
from quizzes import (
    FOLDER,
    id_of,
    is_valid_quiz,
    list_quizzes,
    load_quiz,
    quiz_exists,
    save_quiz,
)

ADMIN_PASSWORD = "kahost"


def ok():
    return {"type": "OK"}


def refuse(reason):
    return {"type": "ERROR", "reason": reason}


def admin_login(client, message):
    if message["password"] != ADMIN_PASSWORD:
        return refuse("wrong_password")

    client["admin"] = True
    return ok()


def save_quiz_request(client, message):
    if not is_valid_quiz(message["quiz"]):
        return refuse("bad_quiz")

    if quiz_exists(id_of(message["quiz"]["title"])):
        return refuse("quiz_exists")

    quiz_id = save_quiz(message["quiz"])
    print(f"Saved quiz {quiz_id}")
    return ok()


def list_quizzes_request(client, message):
    return {"type": "QUIZ_LIST", "quizzes": list_quizzes()}


def create_room_request(client, message):
    if not quiz_exists(message["quiz"]):
        return refuse("no_quiz")

    code = create_room(client, load_quiz(message["quiz"]))
    print(f"Room {code} opened for {message['quiz']}")
    return {"type": "ROOM_CREATED", "code": code, "quiz": message["quiz"]}


def room_of(message):
    return rooms.get(message["code"])


def start_quiz_request(client, message):
    room = room_of(message)

    if room is None:
        return refuse("no_room")

    if room["state"] != "lobby":
        return refuse("already_started")

    if not room["players"]:
        return refuse("no_players")

    start_quiz(room)
    print(f"Room {room['code']} started")
    return ok()


def end_quiz_request(client, message):
    room = room_of(message)

    if room is None:
        return refuse("no_room")

    if room["state"] == "lobby":
        close_room(room)
    else:
        room["ending"] = True
        room["all_answered"].set()

    return ok()


def kick(client, message):
    room = room_of(message)

    if room is None:
        return refuse("no_room")

    player = room["players"].get(message["name"])

    if player is None or not player["connected"]:
        return refuse("no_player")

    remove_player(room, message["name"])
    send_to(player["client"], {"type": "KICKED", "code": room["code"]})
    return ok()


def join(client, message):
    room = room_of(message)
    name = message["name"].strip()

    if client["room"] is not None:
        return refuse("already_in_room")

    if room is None:
        return refuse("no_room")

    if room["state"] != "lobby":
        return refuse("room_locked")

    if name == "":
        return refuse("bad_name")

    if name in room["players"]:
        return refuse("name_taken")

    send_to(client, {"type": "OK", "request": "JOIN"})
    add_player(room, client, name)
    print(f"{name} joined room {room['code']}")


def answer(client, message):
    room = rooms.get(client["room"])

    if room is None:
        return refuse("not_in_room")

    player = room["players"][client["name"]]

    if not room["open"]:
        return refuse("no_question")

    if player["answer"] is not None:
        return refuse("already_answered")

    if message["choice"] not in [0, 1, 2, 3]:
        return refuse("bad_choice")

    record_answer(room, player, message["choice"])
    return ok()


HANDLERS = {
    "ADMIN_LOGIN": admin_login,
    "SAVE_QUIZ": save_quiz_request,
    "LIST_QUIZZES": list_quizzes_request,
    "CREATE_ROOM": create_room_request,
    "START_QUIZ": start_quiz_request,
    "END_QUIZ": end_quiz_request,
    "KICK": kick,
    "JOIN": join,
    "ANSWER": answer,
}

ADMIN_ONLY = [
    "SAVE_QUIZ",
    "LIST_QUIZZES",
    "CREATE_ROOM",
    "START_QUIZ",
    "END_QUIZ",
    "KICK",
]


def request_type(message):
    if isinstance(message, dict) and isinstance(message.get("type"), str):
        return message["type"]

    return None


def reply_to(client, kind, message):
    if kind not in HANDLERS:
        return refuse("unknown_type")

    if kind in ADMIN_ONLY and not client["admin"]:
        return refuse("not_admin")

    try:
        return HANDLERS[kind](client, message)
    except (KeyError, TypeError, ValueError, AttributeError):
        return refuse("bad_message")


def handle(client, line):
    try:
        message = decode(line)
    except ValueError:
        send_to(client, {"type": "ERROR", "reason": "bad_message", "request": None})
        return

    if message is None:
        print(f"Rejected a message with a bad CRC: {line}")
        send_to(client, {"type": "ERROR", "reason": "bad_crc", "request": None})
        return

    kind = request_type(message)
    reply = reply_to(client, kind, message)

    if reply is not None:
        reply["request"] = kind
        send_to(client, reply)


def leave(client):
    if client["room"] in rooms:
        remove_player(rooms[client["room"]], client["name"])

    for room in list(rooms.values()):
        if room["admin"] is client and room["state"] == "lobby":
            close_room(room)


def serve(sock, address):
    client = {"sock": sock, "admin": False, "room": None, "name": None}

    try:
        for line in receive(sock):
            with lock:
                handle(client, line)
    except OSError:
        pass

    with lock:
        leave(client)

    sock.close()
    print(f"Disconnected: {address[0]}")


def main():
    os.makedirs(FOLDER, exist_ok=True)
    server = socket.create_server(("", PORT))
    print(f"Kahost server listening on port {PORT}")

    try:
        while True:
            sock, address = server.accept()
            print(f"Connected: {address[0]}")
            threading.Thread(target=serve, args=(sock, address), daemon=True).start()
    except KeyboardInterrupt:
        print("Server stopped")


if __name__ == "__main__":
    main()
