# Kahost

Kahoot-style quiz game where one server hosts many quiz rooms at once over TCP sockets.

🏷️ **Status:** Active

---

## What it does

- An admin logs in, builds multiple-choice quizzes, and opens rooms. Each room gets a join code.
- Students join with the code and a nickname, then race a 20-second timer on each question.
- One server runs many rooms at once, each with its own quiz, players, and timer.
- The server keeps the timer and the scores, so players can't cheat. Faster right answers score more, from 500 to 1,000 points.
- A question ends when the timer runs out or everyone has answered. The admin can kick students and end a quiz early.
- The game keeps going when a student disconnects. At the end, the room gets a podium, the full ranking, and how many students got each question right.
- Every message carries a CRC-32 check. The admin window has a switch that corrupts the next message, so you can watch the server reject it.

## Demo / Screenshot

<img alt="Student window: lobby, question, result, and podium" src="docs/screenshots/student.png" />
<img alt="Admin window: dashboard and a finished room" src="docs/screenshots/admin.png" />

## Running it

```sh
python server.py                 # the server, on port 5000; the admin password is kahost
python admin.py                  # the admin window
python student.py                # a student window; start one per student
python text_client.py <host>     # type raw JSON messages; start a line with ! to break its CRC
python -m unittest tests.test_server
```

Clients connect with the server laptop's IP address on the LAN. The tests start their own server on a free port and need no display.

## Tech Stack

Python · TCP sockets · Threads · Tkinter

## Notes

- Built by Rei Jansen Buerom, Ezra Magbanua, and Francis Eugene Young.
- Each message is one line: a CRC-32 checksum, then the JSON. The receiver recomputes the checksum and rejects the message if it doesn't match.

  ```
  4681d619 {"type": "JOIN", "code": "4821", "name": "Ana"}
  ```

- TCP already has a 16-bit checksum, so this check should never fail in normal use. CRC-32 adds a stronger end-to-end check on top.
- The server runs one thread per client, with a lock around the shared room data.
- [docs/protocol.md](docs/protocol.md) lists every message and its fields. The [internal project plan](docs/Kahost%20Internal%20Project%20Plan.md) has the design decisions and the timeline.
