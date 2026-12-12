# Kahost: Simplification Plan

Dec 12, 2026 · for the next working session

## Goal

Every line of Kahost should be one we can explain and defend at the demo. The code came from three people and several AI-assisted sessions, so today it has three styles and a lot of defensive machinery that the plan never asked for. This pass rewrites the two client windows into one shared style, gives the server a light touch, and replaces the tests with ones that run without a display. The behavior stays as described in [protocol.md](protocol.md). The message protocol does not change.

## Where the project stands

An audit on Dec 12 checked the code against the [internal project plan](Kahost%20Internal%20Project%20Plan.md) and the [protocol](protocol.md). Every core feature in the plan now works. A scripted run over real TCP passes 32 of 32 checks against the server. It covers login, saving quizzes, the bad-CRC rejection, two rooms at once, joining, kicking, the room lock, scoring, the early close when everyone has answered, the timer running out, a student disconnecting mid-quiz, ending a quiz early, and the admin disconnecting.

The audit found three bugs and fixed them, uncommitted, before this plan was written:

- `python -m admin.app` opened nothing, because `admin/app.py` never called `main()`.
- `QUESTION` had no room `code`, so the admin window refused to run a second quiz while one was running. The plan requires several rooms at once. The server now sends `code`, and the admin routes each question to its own room.
- The student's timer bar stayed red from the first question onward.

A stale test was also repaired. The suite in `tests/test_admin_flow.py` passes 12 of 12. With Tk installed, a scripted run of the real windows against a real server confirmed all three fixes: the admin window opens, it runs two quizzes at once with each question in its own room, and the timer bar turns purple again on each new question.

Two small client issues remain, and the rewrite removes both. The student window does not catch a failed `send()`, so a dropped connection prints a traceback. Its mouse-wheel binding does nothing on Linux.

## Decisions

These were agreed on Dec 12. The deadline is more than a week away, so the full rewrite fits.

| Question | Decision |
| --- | --- |
| Client code style | One file and one class per window: `admin.py` and `student.py` at the root, next to `server.py`. |
| Admin window | Simple request and reply. Send a request, then show the reply or the error in a status line. No busy states, no generation counters, and no checks on the server's own messages. |
| Student window | Keep the core look: the four colored answer tiles, the timer bar, and a podium. Drop the rounded corners, the timed score popup, the auto-shrinking text, the placeholder hints, and the hand-built scrolling canvases. |
| Tests | Test the server over real TCP, without Tk. Drop the tests that set the admin's private attributes. |

## Target layout

| File | Lines now | Target | What it holds |
| --- | --- | --- | --- |
| `protocol.py` | 47 | 47 | Framing and CRC-32. Unchanged. |
| `quizzes.py` | 71 | 71 | Saving and loading quizzes. Unchanged. |
| `game.py` | 247 | about 240 | Rooms, the question loop, scoring. |
| `server.py` | 270 | about 260 | Connections and request handlers. |
| `client.py` | new | about 40 | The connection both windows share. |
| `admin.py` | 1,489 in `admin/` | 400 to 500 | The admin window. |
| `student.py` | 985 in `student/` | 300 to 400 | The student window. |
| `text_client.py` | 37 | 37 | The text client for testing. Unchanged. |
| `tests/test_server.py` | 601 in `test_admin_flow.py` | about 200 | Server tests over TCP. |

Delete the `admin/` and `student/` packages, `admin/README.md`, and `tests/test_admin_flow.py` once their replacements work. The run commands become `python admin.py` and `python student.py`.

## The shared shape of both windows

Both windows follow the same skeleton, so learning one teaches the other.

`client.py` holds one small class. It connects, starts one thread that only reads from the socket and puts each message on a queue, and polls that queue every 100 ms with `after`. This is the rule from the plan's "Tkinter and threads" section, written once instead of twice.

```python
class Connection:
    def __init__(self, host):
        self.sock = socket.create_connection((host, PORT), timeout=5)
        self.sock.settimeout(None)
        self.inbox = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            for line in receive(self.sock):
                try:
                    message = decode(line)
                except ValueError:
                    message = None
                if message is not None:
                    self.inbox.put(message)
        except OSError:
            pass
        self.inbox.put({"type": "DISCONNECTED"})

    def send(self, message, corrupt=False):
        send(self.sock, message, corrupt)

    def poll(self, root, handle):
        while not self.inbox.empty():
            handle(self.inbox.get())
        root.after(100, self.poll, root, handle)
```

Each window is one class. Its `__init__` builds one frame per screen, and a `show(frame)` method hides the current frame and packs the new one. Incoming messages go through one dispatch table, the same way `server.py` uses `HANDLERS`:

```python
self.handlers = {"LOBBY_UPDATE": self.on_lobby, "QUESTION": self.on_question, ...}

def handle(self, message):
    handler = self.handlers.get(message["type"])
    if handler:
        handler(message)
```

## Admin window

Most of today's admin code matches replies to requests: `pending_request`, `room_actions`, `crc_test_requests`, and the recovery code for each one. The protocol already makes this simple. The server answers every request with exactly one reply. It handles each connection's messages one at a time, in order, and TCP keeps that order. A message with a bad CRC also gets exactly one reply, `ERROR bad_crc`. So the admin keeps a `deque` of what it sent. It appends `(type, code)` on every send and pops the left end on every reply, and that entry tells it which request the reply answers and which room window should show it. This one structure replaces all three trackers, and the CRC test switch needs no special case.

Screens and windows:

- **Login.** Server address and password. Connect, send `ADMIN_LOGIN`, and on `OK` show the dashboard. On `ERROR`, or when the server cannot be reached, show the reason in the status line.
- **Dashboard.** The quiz list, a "New quiz" button, "Create room", and the list of this admin's rooms, each with its code and state. The CRC test checkbox sits here and corrupts the next message sent.
- **Quiz builder.** A `Toplevel` window with a title field, a question field, four option fields, and the radio buttons for the right option, from the plan's one-screen design. "Add question" and "Remove selected" edit a list, and "Save quiz" sends `SAVE_QUIZ`. The builder only checks that the fields are filled in. The server does the real validation.
- **Room.** One `Toplevel` per room: the join code, the state, the students, Start, End, Kick, the current question, and the final ranking with per-question accuracy.

A room needs only `title`, `state`, `players`, `question`, and `results`, kept in `self.rooms[code]`. Its states are `lobby`, `running`, `ended`, and `closed`. Drop `starting` and `ending`. The status line can say "Starting…" without a state of its own.

## Student window

Screens:

- **Join.** Server address, room code, and nickname, each with a label above it. Drop the gray placeholder text, since the labels already say what goes in each box.
- **Lobby.** The room code, the quiz title, and the players in a `Listbox`, with "(you)" after the student's own name.
- **Question.** The score, the question, the four colored tiles, and the timer bar. Make each tile a `tk.Label` with a background color and a `<Button-1>` binding. Do not use a `tk.Button`, because macOS ignores a button's background color, and that is likely why the canvases were used. On `RESULT`, brighten the right tile, fade the others, and show the outcome and points in the status line under the tiles. That line replaces the popup.
- **End.** A podium for the top three, drawn as plain rectangles on one canvas, with the full ranking in a `Listbox` under it. Kicked and room-closed share one message screen that shows different text.

Keep the colors. Use one `Arial` font family. Set the window size once.

## Server

The server is already the reference style, so change little. Where `join` sends its own `OK` instead of returning it, add one comment saying why: the `OK` has to reach the student before the `LOBBY_UPDATE`. Where `quiz_exists` checks `id_of(quiz_id) == quiz_id`, add one comment saying it stops a path like `../server` from being opened. Fold the one-caller helper `request_type` into `handle`. Do not change the protocol.

## Tests

Write `tests/test_server.py` with `unittest`. Run the server's `serve` function on a free port inside the test, shorten `game.QUESTION_SECONDS` to 2 and `game.RESULT_SECONDS` to 0.2, and point `quizzes.FOLDER` at a temporary folder. Drive it with real sockets through `protocol.py`. Cover the same ground as the Dec 12 audit:

- Login: refused before login, wrong password, success.
- Quizzes: save, duplicate title, invalid quiz, file written to disk, path traversal refused, list.
- CRC: a corrupted message gets `ERROR bad_crc` with `request: null`.
- Rooms: two rooms at once, join, name taken, blank name, no such room, `LOBBY_UPDATE` reaches the admin, kick and rejoin, locked after start.
- Questions: `QUESTION` carries `code` and never the answer, a double answer is refused, everyone answering closes the question early, a fast right answer scores between 850 and 1,000, a wrong answer scores 0, and the timer running out scores 0.
- Endings: a student who disconnects mid-quiz stays on the leaderboard, accuracy is per question, the admin gets `LEADERBOARD`, a student can join again afterwards, `END_QUIZ` stops after the current question, and the admin disconnecting closes rooms still in the lobby.

Nothing in the tests should import `tkinter`.

## Docs

- `README.md` explains how to run the server and both windows. Fold in what is useful from `admin/README.md`.
- `protocol.md` keeps only the contract. Update its Files table, and move the "Admin room lifecycle" section out, because it describes client behavior.

## Order of work

Each step ends in a check, and the next step starts only after that check passes.

1. Write `tests/test_server.py` against the current server. It must pass before anything else changes, because it is the safety net for the rest.
2. Make the server's light changes. The tests still pass.
3. Write `client.py`, then `student.py`. Delete `student/`. Check: play a full quiz on a machine with Tk, with the old admin window and two student windows.
4. Write `admin.py`. Delete `admin/` and `tests/test_admin_flow.py`. Check: run two rooms at once with three students. Kick one student in the lobby, disconnect one mid-quiz, end one quiz early, and flip the CRC switch once.
5. Update the docs, and check that every command in `README.md` runs as written.
6. Read every file from top to bottom once more. Any line nobody can explain gets deleted or rewritten.
