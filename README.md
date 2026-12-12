# Kahost: A Multi-Room Client-Server Quiz Game Using TCP Sockets

## Group Members

- Rei Jansen Buerom
- Ezra Magbanua
- Francis Eugene Young

## Project Description

Kahost is a Kahoot-style quiz game where one server hosts many quiz rooms at the same time. One admin builds quizzes and opens rooms. Students join a room with its code and race to answer timed multiple-choice questions, then see a leaderboard at the end. It runs on one local network, and each user gets a simple desktop window.

## Core Features

### Admin

- Logs in with a password
- Builds quizzes in the app (multiple choice, 4 options)
- Opens a room for a quiz and gets a join code
- Runs several rooms at the same time
- Sees who is waiting in a room, and can kick a student
- Starts and ends the quiz

### Student

- Joins a room with a code and a nickname
- Answers each question before the 20-second timer ends
- Sees right or wrong and their score after each question
- Sees the final leaderboard

### Server

- Hosts many rooms at once, each with its own quiz, players, and timer
- Stops new students from joining once a quiz starts
- Keeps the timer and the scores, so players cannot cheat
- Ends a question when the timer runs out or everyone has answered
- Gives more points for faster correct answers (500 to 1,000)
- Keeps the game going if a student disconnects
- Reports the top scorer and how many students got each question right

## Technical Architecture

| Item           | Choice                                                  |
| -------------- | ------------------------------------------------------- |
| Protocol       | TCP                                                     |
| Setup          | Client-server                                           |
| Rooms          | Many at once, each with its own quiz, players, and timer |
| Messages       | JSON                                                    |
| Error checking | CRC-32                                                  |
| Built with     | Python sockets and threads, with Tkinter for the UI     |

Every admin and student connects to one central server. A student sends an answer to the server, and the server checks, scores, and tells everyone in that room what happens next.

## How a Game Runs

1. Admin creates a room and gets a join code.
2. Students connect to the server and join with the code.
3. Admin starts the quiz. From then on, no one else can join.
4. Server sends a question. It ends when the timer runs out or everyone has answered.
5. Each student sees whether they were right and their score so far.
6. After the last question, the server sends the final leaderboard to the room.

Each message is one line: a CRC-32 check, then the JSON. The receiver recalculates the check and rejects the message if it does not match.

Example:

```
4681d619 {"type": "JOIN", "code": "4821", "name": "Ana"}
```

## Running It

Start the server on one laptop:

```
python server.py
```

It listens on port 5000, and the admin password is `kahost`. Clients connect with the server laptop's IP address on the LAN. See [docs/protocol.md](docs/protocol.md) for every message the server sends and accepts.

### Admin window

In another terminal, from the project root:

```
python admin.py
```

Log in with the server's address and the admin password. The dashboard lists the saved quizzes. **New quiz** opens the quiz builder. Select a quiz and press **Create room** to get a join code, and a window opens for that room. In the room window you can see who joined, kick a student, start the quiz, and end it. Closing a room window only hides it. Double-click the room in the dashboard to open it again.

To demonstrate the CRC check, tick **Corrupt the next message (CRC test)** before any action. That one message is sent with a broken CRC, the server rejects it, and the window shows the rejection.

### Student window

From the project root, start one window per student:

```
python student.py
```

Enter the server's address, the room code from the admin, and a nickname.

### Tests

The tests start a real server on a free port and talk to it over TCP. They do not need a display.

```
python -m unittest tests.test_server
```

## Timeline

| Date         | Objective                                                     |
| ------------ | ------------------------------------------------------------- |
| Nov 24 to 26 | Message with CRC check, server skeleton, students can join a room |
| Nov 27 to 30 | Full quiz flow: questions, timer, scoring, leaderboard        |
| Dec 1 to 3   | Quiz builder, multiple rooms, kick, stats                     |
| Dec 3 to 4   | Testing on several laptops, fixes, documentation              |
