# Kahost student window
# Task 1: join a room with its code and a nickname
# Run from the project root:  python -m student.app

# Do this step: import what we need
# queue   = a safe mailbox for passing messages between two threads
# socket  = lets us connect to the server over TCP
# threading = lets us run code in the background
# tkinter = the library that draws the window
# protocol = the team's shared file that adds and checks the CRC for us
import queue
import socket
import threading
import tkinter as tk

from protocol import PORT, decode, receive, send

# Do this step: make the things shared between the window and the network thread
# "messages" is the mailbox. The network thread drops server messages in it,
# and the window picks them up. This keeps the window safe, because only the
# window's own thread is allowed to change the window.
messages = queue.Queue()

# We keep the socket in a dictionary so every function can see and change it
# without needing the "global" keyword. None means "not connected yet".
connection = {"sock": None}

# We remember what the student typed, so we can show it after joining.
info = {"code": "", "name": ""}

# Do this step: say what each error from the server means for a student
# The server sends short reasons like "no_room". This table turns each one
# into a sentence a student can understand.
error_text = {
    "no_room": "No room has that code.",
    "room_locked": "That quiz has already started.",
    "name_taken": "That nickname is already taken. Try another.",
    "bad_name": "Please type a nickname.",
    "already_in_room": "You are already in a room.",
    "bad_message": "The server could not read that message.",
}

# Do this step: build the window
# Each label is a piece of text, each Entry is a box to type in, and
# ".grid(row, column)" places it in a table-like layout.
root = tk.Tk()
root.title("Kahost - Student")
root.geometry("340x260")

title_label = tk.Label(root, text="Join a quiz", font=("Arial", 18, "bold"))
title_label.grid(row=0, column=0, columnspan=2, pady=12)

# Box 1: the server's address (the IP of the laptop running server.py)
host_label = tk.Label(root, text="Server address")
host_label.grid(row=1, column=0, padx=10, pady=4, sticky="e")
host_box = tk.Entry(root, width=20)
host_box.insert(0, "localhost")  # a default, so testing on one laptop is quick
host_box.grid(row=1, column=1, pady=4)

# Box 2: the join code the admin gets when they create a room
code_label = tk.Label(root, text="Room code")
code_label.grid(row=2, column=0, padx=10, pady=4, sticky="e")
code_box = tk.Entry(root, width=20)
code_box.grid(row=2, column=1, pady=4)

# Box 3: the name other students will see
name_label = tk.Label(root, text="Nickname")
name_label.grid(row=3, column=0, padx=10, pady=4, sticky="e")
name_box = tk.Entry(root, width=20)
name_box.grid(row=3, column=1, pady=4)

# The Join button. We attach what it does later, once that function exists.
join_button = tk.Button(root, text="Join")
join_button.grid(row=4, column=0, columnspan=2, pady=10)

# A line of text under the button that tells the student what is happening
status_label = tk.Label(root, text="", wraplength=300, fg="red")
status_label.grid(row=5, column=0, columnspan=2, padx=10)


# Do this step: the network thread
# This function runs in the background. Its only job is to wait for messages
# from the server and drop them in the mailbox. It never touches the window.
def read_from_server(sock):
    try:
        # receive() waits for data and hands us one line at a time.
        # The loop ends when the server closes the connection.
        for line in receive(sock):
            try:
                # decode() checks the CRC. It gives back None if the CRC is
                # wrong, and raises ValueError if the JSON is broken.
                message = decode(line)
            except ValueError:
                message = None

            # A damaged message is thrown away, as the plan says clients should do.
            if message is None:
                print("Dropped a message with a bad CRC or bad JSON")
                continue

            messages.put(message)
    except OSError:
        pass  # the connection broke, so we fall through and report it below

    # Tell the window the connection is gone
    messages.put({"type": "CONNECTION_CLOSED"})


# Do this step: what happens when the student clicks Join
def join_clicked():
    # Read the three boxes. strip() removes spaces at the start and end.
    # We strip the code ourselves because the server would not, and a code
    # with a space in it would never match any room.
    host = host_box.get().strip()
    code = code_box.get().strip()
    name = name_box.get().strip()

    # Stop early if something is empty
    if host == "" or code == "" or name == "":
        status_label.config(text="Fill in all three boxes.", fg="red")
        return

    # Connect only the first time. If the student retries after an error
    # (like a taken nickname), we reuse the same connection.
    if connection["sock"] is None:
        try:
            # Give up after 5 seconds if the server cannot be reached
            sock = socket.create_connection((host, PORT), timeout=5)
        except OSError:
            status_label.config(text="Could not reach the server.", fg="red")
            return

        sock.settimeout(None)  # after connecting, wait for messages as long as needed
        connection["sock"] = sock

        # Start the background thread that listens to the server
        threading.Thread(target=read_from_server, args=(sock,), daemon=True).start()

    # Remember what we asked for, so we can show it once the server says OK
    info["code"] = code
    info["name"] = name

    # Stop double clicks while we wait for the server's answer
    join_button.config(state="disabled")
    status_label.config(text="Joining...", fg="black")

    # Send the JOIN message. send() adds the CRC and the newline for us.
    send(connection["sock"], {"type": "JOIN", "code": code, "name": name})


# Connect the button to the function above
join_button.config(command=join_clicked)


# Do this step: check the mailbox every 100 ms and update the window
# This is the window's own way of "listening" to the server, safely.
def check_queue():
    # Handle every message waiting in the mailbox
    while not messages.empty():
        message = messages.get()
        kind = message.get("type")

        # The server accepted our JOIN
        if kind == "OK" and message.get("request") == "JOIN":
            status_label.config(
                text=f"Joined room {info['code']} as {info['name']}.", fg="green"
            )

        # The server refused our JOIN, so show why and let the student try again
        elif kind == "ERROR" and message.get("request") == "JOIN":
            reason = message.get("reason")
            status_label.config(text=error_text.get(reason, reason), fg="red")
            join_button.config(state="normal")

        # The connection to the server was lost
        elif kind == "CONNECTION_CLOSED":
            connection["sock"] = None
            status_label.config(text="Lost the connection to the server.", fg="red")
            join_button.config(state="normal")

        # LOBBY_UPDATE arrives right after OK. Task 2 will handle it.

    # Ask the window to run this function again in 100 ms
    root.after(100, check_queue)


# Do this step: start the loop and show the window
# check_queue() starts the 100 ms checking, and mainloop() keeps the window
# open and responding until the student closes it.
check_queue()
root.mainloop()