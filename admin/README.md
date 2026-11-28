# Kahost Admin Client

The admin client is a standard-library Tkinter application for logging in to the Kahost server, creating quizzes, opening rooms, and managing their lobbies.

## Run it

Start the server from the project root:

```
python server.py
```

In another terminal, from the project root, run:

```
python -m admin.app
```

Enter the server laptop's IP address or hostname and the admin password. The client uses `protocol.PORT` (5000) for the port. The default server password is `kahost`; it is configured in `server.py`.

After signing in, the dashboard lists quizzes and their question counts. **New quiz** opens the builder, where a quiz needs a title and at least one question; each question has four options and one correct answer. Select a quiz to create a room, then share its join code with students. Open a room to see its lobby, kick a student, start the quiz, or end it.

To demonstrate CRC validation, select **Corrupt next message (CRC test)** before an action that sends a message. The next message is sent with an invalid CRC, then the checkbox clears. The server rejects it with `bad_crc`; the admin window reports that result and restores the affected action controls.

## Code layout

- `app.py` creates the Tkinter application and coordinates login, quiz, and room messages.
- `connection.py` owns the TCP connection. Its receive thread puts decoded messages in a queue; `root.after` delivers them to the UI handler on Tkinter's thread.
- `login_view.py` contains the host and password form.
- `dashboard_view.py` contains the quiz list and room creation controls.
- `quiz_editor.py` contains the new quiz form and question builder.
- `room_view.py` displays one room's state, students, leaderboard, and room actions.

The application matches request replies using their `request` field and associates room messages with their `code` where the protocol provides one. `QUESTION` currently has no room code, so the client cannot reliably track simultaneous running quizzes; it prevents starting another quiz while one is running. See [../docs/protocol.md](../docs/protocol.md) for the message contract and lifecycle details.
