import random
import threading
import time

from protocol import send

QUESTION_SECONDS = 20
RESULT_SECONDS = 3

rooms = {}
lock = threading.Lock()


def send_to(client, message):
    try:
        send(client["sock"], message)
    except OSError:
        pass


def connected_players(room):
    return {
        name: player for name, player in room["players"].items() if player["connected"]
    }


def broadcast(room, message):
    for player in connected_players(room).values():
        send_to(player["client"], message)

    send_to(room["admin"], message)


def new_code():
    while True:
        code = str(random.randint(1000, 9999))

        if code not in rooms:
            return code


def create_room(admin, quiz):
    code = new_code()

    rooms[code] = {
        "code": code,
        "quiz": quiz,
        "admin": admin,
        "state": "lobby",
        "players": {},
        "open": False,
        "asked_at": 0,
        "correct_counts": [],
        "ending": False,
        "all_answered": threading.Event(),
    }

    return code


def lobby_update(room):
    broadcast(
        room,
        {
            "type": "LOBBY_UPDATE",
            "code": room["code"],
            "quiz": room["quiz"]["title"],
            "players": list(connected_players(room)),
        },
    )


def add_player(room, client, name):
    room["players"][name] = {
        "client": client,
        "connected": True,
        "score": 0,
        "time": 0,
        "answer": None,
    }

    client["room"] = room["code"]
    client["name"] = name
    lobby_update(room)


def check_all_answered(room):
    if all(p["answer"] is not None for p in connected_players(room).values()):
        room["all_answered"].set()


def remove_player(room, name):
    player = room["players"][name]
    player["client"]["room"] = None

    if room["state"] == "lobby":
        del room["players"][name]
    else:
        player["connected"] = False

    lobby_update(room)

    if room["open"]:
        check_all_answered(room)


def detach_players(room):
    for player in connected_players(room).values():
        player["client"]["room"] = None

    del rooms[room["code"]]


def close_room(room):
    room["state"] = "ended"

    for player in connected_players(room).values():
        send_to(player["client"], {"type": "ROOM_CLOSED", "code": room["code"]})

    detach_players(room)


def points(seconds):
    return round(1000 * (1 - (seconds / QUESTION_SECONDS) / 2))


def ask(room, number):
    question = room["quiz"]["questions"][number]

    for player in room["players"].values():
        player["answer"] = None

    room["open"] = True
    room["asked_at"] = time.monotonic()
    room["all_answered"].clear()

    broadcast(
        room,
        {
            "type": "QUESTION",
            "code": room["code"],
            "number": number + 1,
            "total": len(room["quiz"]["questions"]),
            "text": question["text"],
            "options": question["options"],
            "seconds": QUESTION_SECONDS,
        },
    )

    check_all_answered(room)


def record_answer(room, player, choice):
    seconds = min(time.monotonic() - room["asked_at"], QUESTION_SECONDS)
    player["answer"] = (choice, seconds)
    check_all_answered(room)


def close_question(room, number):
    answer = room["quiz"]["questions"][number]["answer"]
    room["open"] = False
    correct_count = 0

    for player in room["players"].values():
        correct = False
        gained = 0

        if player["answer"] is None:
            player["time"] += QUESTION_SECONDS
        else:
            choice, seconds = player["answer"]
            player["time"] += seconds
            correct = choice == answer

        if correct:
            gained = points(seconds)
            correct_count += 1

        player["score"] += gained

        if player["connected"]:
            send_to(
                player["client"],
                {
                    "type": "RESULT",
                    "correct": correct,
                    "answer": answer,
                    "points": gained,
                    "score": player["score"],
                },
            )

    room["correct_counts"].append(correct_count)


def leaderboard(room):
    players = room["players"]

    ranking = sorted(
        players.items(), key=lambda item: (-item[1]["score"], item[1]["time"])
    )

    accuracy = [
        {
            "question": room["quiz"]["questions"][number]["text"],
            "percent": round(100 * count / len(players)) if players else 0,
        }
        for number, count in enumerate(room["correct_counts"])
    ]

    return {
        "type": "LEADERBOARD",
        "code": room["code"],
        "ranking": [
            {"name": name, "score": p["score"], "time": round(p["time"], 2)}
            for name, p in ranking
        ],
        "accuracy": accuracy,
    }


def run_quiz(room):
    for number in range(len(room["quiz"]["questions"])):
        with lock:
            if room["ending"]:
                break

            ask(room, number)

        room["all_answered"].wait(QUESTION_SECONDS)

        with lock:
            close_question(room, number)

        time.sleep(RESULT_SECONDS)

    with lock:
        room["state"] = "ended"
        broadcast(room, leaderboard(room))
        detach_players(room)

    print(f"Room {room['code']} ended")


def start_quiz(room):
    room["state"] = "running"
    threading.Thread(target=run_quiz, args=(room,), daemon=True).start()
