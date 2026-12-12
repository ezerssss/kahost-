# Kahost: Internal Project Plan

Nov 19, 2026 · @Ezra Magbanua

## Overview

We are building a Kahoot-style quiz system for our Network Programming final project: one admin creates quizzes and opens rooms, and students join a room with a code to answer timed questions and compete on a leaderboard.

It is a client-server application over TCP sockets, written in Python with a Tkinter GUI, and it runs on one local network (LAN).

We chose this over a plain chat server because it shows more of what the course covers with about the same effort: many clients on one server, several rooms running at once, a custom message protocol, and server-controlled timing and scoring.

This is our internal working plan. The proposal we submit will be a shorter version of it. The project title is "Kahost: A Multi-Room Client-Server Quiz Game Using TCP Sockets". The name plays on Kahoot and "host", which is both a networking term and the person running the quiz.

## Proposal requirements

The proposal is due as a PDF by 10:00 AM on Nov 23, 2026. Everything the professor asks for is now decided.

| Requirement | Where we stand |
| --- | --- |
| Group of 2 to 3 members | Done: 3 members |
| Title | Decided: "Kahost: A Multi-Room Client-Server Quiz Game Using TCP Sockets" |
| Overview and purpose | Decided: see Overview |
| Core features | Decided: see Core features |
| Transport protocol (TCP or UDP) | Decided: TCP |
| Client-server or peer-to-peer interaction | Decided: client-server, one central server |
| Timeline | Decided: four phases, dated against an assumed final deadline of December 4 |

## Core features

This is the minimum we commit to. There are two roles, admin and student, and each has its own client window.

**Admin (one admin, logs in with a password)**

- Create a quiz in the app: multiple choice only, 4 options, 1 correct answer per question
- Create a room from a saved quiz, which generates a join code
- Run several rooms at the same time, each tied to one quiz
- See the students waiting in a room's lobby, and kick a student
- Start the quiz and end the quiz

**Student**

- Join a room with its code and a nickname
- Wait in the lobby until the admin starts
- Answer each question before its timer runs out
- See the result and current score when the question ends, which is when the timer runs out or everyone has answered
- See the final leaderboard

**Server**

- Handles many clients at once and keeps each room separate
- Locks a room when its quiz starts, so nobody can join late
- Owns the timer and the scoring, so a client cannot cheat
- Ends a question when the timer runs out or every connected student has answered, whichever comes first, then sends each student their result
- Keeps a room running when a student disconnects mid-quiz
- Saves quizzes as JSON files, so they survive a restart
- Checks every message with a CRC-32 checksum and rejects a corrupted one, as the clients do for messages from the server

**Stats and scoring**

- Speed bonus: a correct answer scores 1,000 points at most and 500 at least, depending on how fast it was
- End-of-quiz results: top scorer and full ranking
- Per-question accuracy: the percentage of students who got each question right

**Scoring rules (agreed)**

A correct answer starts at 1,000 points and loses up to half of them in proportion to how much of the timer the student used. A wrong answer or no answer scores 0. This is the same formula Kahoot uses ([source](https://support.kahoot.com/hc/articles/115002303908)).

```latex
\text{points} = \operatorname{round}\left(1000 \times \left(1 - \frac{t / T}{2}\right)\right)
```

Here t is the seconds the student took and T is the question timer. In Python: `points = round(1000 * (1 - (t / T) / 2))`.

| Answered after | Points |
| --- | --- |
| 2 seconds | 950 |
| 10 seconds | 750 |
| 20 seconds | 500 |

- Timer: fixed at 20 seconds for every question. The admin cannot change it.
- Timing: the server measures t, from when it sends `QUESTION` to when it receives `ANSWER`, so a client cannot lie about its speed.
- Ties: the student with the lower total answer time ranks higher.
- A slow correct answer always beats a wrong one, so speed only separates students who got the same questions right.

**Quiz builder, kept to one screen**

- One question field, four option fields, and a radio button marking the correct option
- "Add question" appends to a list on the side, and "Save quiz" stores it
- No editing: to fix a mistake, delete the question and add it again

## Out of scope

We are leaving these out on purpose to keep the project small. If someone suggests one mid-build, the answer is no unless everything in Core features already works.

- Student accounts, registration, or a database
- More than one admin
- Rejoining a quiz after a disconnect
- Question types other than multiple choice, and images in questions
- Editing a quiz after it is saved
- Playing over the internet: everything runs on one LAN
- Encryption or serious security beyond the admin password

## Technical architecture

One central server holds all the state, and every admin and student client keeps a single TCP connection to it. Clients never talk to each other.

&#91;embedded content: architecture · 1 server, admin client, student clients per room\]

A student's answer goes to the server, and the server decides the score and tells everyone in that room what happens next.

| Decision | Choice | Why |
| --- | --- | --- |
| Transport protocol | TCP | Every answer and score must arrive, and in order. A lost answer would be unfair, and we do not need the extra speed of UDP. |
| Interaction model | Client-server | One server is the single source of truth for rooms, timers, and scores. |
| Error checking | CRC-32 on every message, checked by the receiver | Applies the CRC lesson from class and adds an end-to-end check on top of TCP's own checksum. |
| Language and libraries | Python 3, standard library only (`socket`, `threading`, `json`, `queue`, `zlib`, `tkinter`) | Nothing to install on lab machines. |
| Server concurrency | One thread per connected client, with a lock around shared room data | Simple to write and enough for a classroom of clients. |
| Rooms | A dictionary on the server mapping each join code to its quiz, players, and state (lobby, running, ended) | Keeps rooms independent of each other. |
| Storage | Quizzes saved as JSON files on the server | No database to set up. Scores live in memory only. |
| Network | One LAN, with clients typing the server's IP address and port | Avoids the router problems of playing over the internet. |

**Tkinter and threads.** Tkinter breaks if a network thread touches the window directly. Each client therefore runs one background thread that only reads from the socket and puts messages on a queue. The window checks that queue every 100 ms with Tkinter's `after` and updates itself. We build this in from day one, because adding it later means rewriting the client.

## Message protocol

Every message is one line: an 8-character CRC-32 checksum in hex, a space, then one JSON object with a `type` field that says what it is, ending in a newline. We have all agreed on this message list. It is the contract between the server half and the client half.

```
4681d619 {"type": "JOIN", "code": "4821", "name": "Ana"}
```

| Message | Direction | Purpose |
| --- | --- | --- |
| `ADMIN_LOGIN` | Admin to server | Send the admin password |
| `SAVE_QUIZ` | Admin to server | Store a new quiz with its questions |
| `LIST_QUIZZES` | Admin to server | Ask for the saved quizzes |
| `CREATE_ROOM` | Admin to server | Open a room for one quiz |
| `START_QUIZ` | Admin to server | Lock the room and send the first question |
| `END_QUIZ` | Admin to server | Stop the quiz early and show results |
| `KICK` | Admin to server | Remove one student from a room |
| `JOIN` | Student to server | Enter a room with a code and nickname |
| `ANSWER` | Student to server | Send the chosen option for the current question |
| `OK` / `ERROR` | Server to client | Confirm a request, or refuse it with a reason |
| `QUIZ_LIST` | Server to admin | The saved quizzes |
| `ROOM_CREATED` | Server to admin | The new room's join code |
| `LOBBY_UPDATE` | Server to room | Who is in the lobby now |
| `QUESTION` | Server to room | Question text, options, and seconds allowed |
| `RESULT` | Server to student | Right or wrong, the correct option, and current score |
| `LEADERBOARD` | Server to room | Final ranking and stats |
| `KICKED` | Server to student | You were removed from the room |
| `ROOM_CLOSED` | Server to room | The room has ended |

TCP is a stream with no message boundaries, so two messages can arrive glued together or one can arrive in pieces. The newline is how the receiver knows where each message ends: it reads into a buffer and splits on newlines.

**Error checking with CRC.** The sender computes a CRC-32 over the JSON bytes and puts it in front of the message. The receiver recomputes it and compares the two. On a mismatch it discards the message and replies with `ERROR` and the reason `bad_crc`. In Python this is one call to `zlib.crc32`, which is in the standard library.

TCP already has its own checksum, so in normal use this check should never fail. We add it as a second, stronger check at the application layer and to apply the CRC lesson from class: TCP's checksum is only 16 bits, and CRC-32 catches error patterns that it misses.

To show it working in the demo, a client gets a test switch that changes one character of an outgoing message after the checksum is computed, so the server visibly rejects it. Automatically resending a rejected message is out of scope.

## Work split

Each of us builds one part: the server, the admin window, or the student window. The message protocol sits between the parts, so each of us can build and test without waiting for the others.

| Who | Owns |
| --- | --- |
| @Ezra Magbanua | Server: connections and threads, rooms and join codes, the question loop and timer, scoring, kicks and disconnects, saving quizzes to JSON |
| Rei Jansen Buerom | Admin window: login, quiz builder, room control, lobby view |
| Francis Eugene Young | Student window: join, lobby, question, result, leaderboard |
| All three | Agreeing on the message list, testing on several laptops, the proposal and final documentation |

The server can be tested with a small text-only script before either window exists, and each window can be tested against the real server as soon as it accepts connections.

## Timeline

The work runs in four phases from November 20 to December 3, against an assumed final deadline of Dec 4, 2026. That is two weeks, so each phase gets two to four days. We have not confirmed the deadline with the professor. If we fall behind, we drop the speed bonus and the per-question accuracy stat first, because nothing else depends on them.

| Phase | Dates | Goal | Done when |
| --- | --- | --- | --- |
| 1. Foundation | Nov 20 to 23 | Message framing with the CRC check, server skeleton, basic client windows | A student can join a room by code and appear in the admin's lobby view |
| 2. Core game | Nov 24 to 27 | Question loop, timer, scoring | A full quiz runs from start to leaderboard using a quiz written by hand in a JSON file |
| 3. Admin features | Nov 28 to Dec 1 | Quiz builder, multiple rooms, kick, stats | The admin can build a quiz in the app and run two rooms at once |
| 4. Polish | Dec 2 to 3 | Disconnect handling, testing, documentation | A quiz survives a student dropping out, tested on at least three laptops |

Phase 2 uses a hand-written quiz file on purpose. It lets us prove the hard networking part works before spending time on the quiz builder screen.

## Open items

Nothing blocks the proposal now. The rest can wait until we start building.

- [x] Pick a title that is clear, descriptive, and concise
- [ ] Confirm the real final deadline with the professor, since December 4 is our assumption
- [x] Decide who builds the server, the admin window, and the student window
- [x] Review the message list together and agree on it
- [x] Choose the CRC implementation: Python's built-in `zlib.crc32`
- [x] Agree on the question timer and the scoring formula for the speed bonus
- [x] Check that laptops can connect to each other on the school network
- [ ] Turn this plan into the proposal PDF and submit it before the deadline
