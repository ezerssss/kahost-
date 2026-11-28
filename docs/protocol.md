# Kahost: Server and Message Protocol

This is what the server does and every message it sends and accepts. If you build the admin or the student window, this is the contract to build against. The message list is the one in the internal plan. This file adds the fields of each message.

## Files

| File | What it does |
| --- | --- |
| `protocol.py` | Turns a message into one line with its CRC-32, and back. Shared by the server and both clients. |
| `server.py` | Accepts connections, one thread per client, and answers every request. |
| `game.py` | Rooms, the question loop, the timer, scoring, and the leaderboard. |
| `quizzes.py` | Saves and loads quizzes as JSON files in `quizzes/`. |
| `text_client.py` | A text-only client for testing the server without a window. |
| `quizzes/networking-basics.json` | A quiz written by hand, so a full game can run before the quiz builder exists. |

## Running it

Start the server on one laptop:

```
python server.py
```

It listens on port 5000 on every network address of the laptop. The admin password is `kahost`, set in `server.py`. Clients connect with the server laptop's IP address on the LAN.

To try the server by hand, open the text client and type one JSON message per line:

```
python text_client.py 192.168.1.10
{"type": "ADMIN_LOGIN", "password": "kahost"}
{"type": "LIST_QUIZZES"}
```

A line that starts with `!` is sent with a broken CRC, so you can watch the server reject it.

## Using protocol.py in a client

```python
from protocol import PORT, decode, receive, send

sock = socket.create_connection((host, PORT))
send(sock, {"type": "JOIN", "code": "4821", "name": "Ana"})

for line in receive(sock):
    message = decode(line)
```

- `send(sock, message)` adds the CRC and the newline and sends it. `send(sock, message, corrupt=True)` changes one character after the CRC is computed. That is the test switch for the CRC demo.
- `receive(sock)` reads into a buffer, splits on newlines, and gives back one line at a time. It stops when the server closes the connection.
- `decode(line)` gives back the message as a dict, or `None` when the CRC does not match.

The `receive` loop blocks, so it has to run in its own thread. That thread should only put each message on a `queue.Queue`. The Tkinter window reads the queue every 100 ms with `after` and updates itself. Never touch the window from the network thread.

## Replies

Every request gets exactly one reply.

- `OK` when it worked.
- `ERROR` with a `reason` when it did not.
- `QUIZ_LIST` for `LIST_QUIZZES`, and `ROOM_CREATED` for `CREATE_ROOM`.

Every reply has a `request` field with the type of the message it answers, so a client can tell which request it belongs to. It is `null` when the server could not read the message at all.

```
{"type": "OK", "request": "JOIN"}
{"type": "ERROR", "reason": "name_taken", "request": "JOIN"}
```

Other messages, like `LOBBY_UPDATE` or `QUESTION`, can come at any time, even between a request and its reply. A client must not assume the next message it gets is the reply.

## Admin to server

Only `ADMIN_LOGIN` works before the admin logs in. Every other admin message gets `ERROR not_admin` until then.

| Message | Fields | Reply |
| --- | --- | --- |
| `ADMIN_LOGIN` | `password` | `OK`, or `ERROR wrong_password` |
| `SAVE_QUIZ` | `quiz`: `{"title", "questions": [{"text", "options", "answer"}]}` | `OK`, or `ERROR bad_quiz` / `quiz_exists` |
| `LIST_QUIZZES` | none | `QUIZ_LIST` |
| `CREATE_ROOM` | `quiz`: the quiz `id` from `QUIZ_LIST` | `ROOM_CREATED`, or `ERROR no_quiz` |
| `START_QUIZ` | `code` | `OK`, or `ERROR no_room` / `already_started` / `no_players` |
| `END_QUIZ` | `code` | `OK`, or `ERROR no_room` |
| `KICK` | `code`, `name` | `OK`, or `ERROR no_room` / `no_player` |

A quiz has a title and at least one question. Each question has 4 non-empty `options` and an `answer`, which is the index of the right option, 0 to 3. The quiz `id` is the title in lowercase with dashes, so "Networking Basics" is saved as `quizzes/networking-basics.json`. Two quizzes cannot have the same title.

`END_QUIZ` in the lobby closes the room, and its students get `ROOM_CLOSED`. During a quiz it stops after the current question, and everyone gets the `LEADERBOARD`.

## Student to server

| Message | Fields | Reply |
| --- | --- | --- |
| `JOIN` | `code`, `name` | `OK`, or `ERROR no_room` / `room_locked` / `name_taken` / `bad_name` / `already_in_room` |
| `ANSWER` | `choice`: 0 to 3 | `OK`, or `ERROR not_in_room` / `no_question` / `already_answered` / `bad_choice` |

The server does not ask which question an answer is for. It is always the question that is open right now.

## Server to clients

The "room" is every connected student in it plus the admin who opened it.

| Message | Sent to | Fields |
| --- | --- | --- |
| `QUIZ_LIST` | admin | `quizzes`: `[{"id", "title", "questions"}]`, where `questions` is how many it has |
| `ROOM_CREATED` | admin | `code`, `quiz` |
| `LOBBY_UPDATE` | room | `code`, `quiz` (the title), `players`: names of the connected students |
| `QUESTION` | room | `number` (from 1), `total`, `text`, `options`, `seconds` |
| `RESULT` | each student | `correct`, `answer` (index of the right option), `points` (this question), `score` (total so far) |
| `LEADERBOARD` | room | `code`, `ranking`: `[{"name", "score", "time"}]`, `accuracy`: `[{"question", "percent"}]` |
| `KICKED` | the kicked student | `code` |
| `ROOM_CLOSED` | students in the room | `code` |

`QUESTION` never includes the right answer. The student only learns it from `RESULT`.

The first name in `ranking` is the top scorer. `time` is the student's total answer time in seconds, which breaks ties. `accuracy` has one entry per question asked, with the percent of students who got it right.

## How a game runs

1. The admin logs in, gets the quiz list, and creates a room. The admin gets `ROOM_CREATED` with the join code.
2. A student sends `JOIN`, gets `OK`, and then the room gets `LOBBY_UPDATE`. It is sent again every time someone joins, leaves, or is kicked.
3. The admin sends `START_QUIZ`. From now on `JOIN` gets `room_locked`.
4. The room gets `QUESTION`. Students send `ANSWER`.
5. The question ends when the 20 seconds run out or every connected student has answered. Each student gets `RESULT`.
6. After 3 seconds the next `QUESTION` comes. After the last one, the room gets `LEADERBOARD` and the room is gone. Students can then join another room on the same connection.

## Rules the server enforces

- The timer is 20 seconds for every question. The server measures each student's time from sending `QUESTION` to getting `ANSWER`.
- A right answer scores `round(1000 * (1 - (t / T) / 2))`, so 500 to 1,000. A wrong answer or no answer scores 0.
- When a student disconnects in the lobby, they are removed. During a quiz they stay on the leaderboard with the points they have, and the game goes on without them. There is no rejoining.
- When the admin disconnects, rooms still in the lobby are closed with `ROOM_CLOSED`. Rooms that already started play to the end.
- A message with a bad CRC gets `ERROR bad_crc` and is otherwise ignored. A message the server cannot read gets `bad_message`, and an unknown type gets `unknown_type`.

## Admin room lifecycle

- An `OK` reply to `START_QUIZ` means the request was accepted. The admin client stays in its starting state until the first `QUESTION` arrives, then marks that room as running.
- `LEADERBOARD` includes the room `code` and marks that room ended.
- When `END_QUIZ` succeeds for a room still in the lobby, the admin client marks it closed locally. The server sends `ROOM_CLOSED` to students, not to the admin.
- `QUESTION` has no room `code`. Until that field is added to the server message, the admin client allows only one running quiz at a time so it can route question updates reliably. It can keep multiple rooms open and track them separately by code.

## Left for the clients

- Admin window: login, quiz builder, quiz list, room creation, and lobby controls are implemented. Add the room code to `QUESTION` before supporting multiple simultaneous running quizzes in the admin window.
- Student window: join with code and nickname, lobby, question with a 20-second countdown, result, leaderboard. Show `KICKED` and `ROOM_CLOSED` too.
- The CRC test switch in a window, which is `send(..., corrupt=True)`.
- A fake server that replays canned messages, if you want to test the windows without the real one.
