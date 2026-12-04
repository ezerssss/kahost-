# Kahost student window
# Task 1: join a room with its code and a nickname
# Task 2: wait in the lobby until the admin starts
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

# We remember what the student typed, so the lobby can show it.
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
# The window has several "screens". Each screen is a Frame, which is a box that
# holds widgets. Only one screen is shown at a time. To change screens we hide
# the old Frame (pack_forget) and show the new one (pack).
root = tk.Tk()
root.title("Kahost - Student")
root.geometry("400x500")

# ---------- Screen 1: join screen (task 1) ----------
# The join screen has a plain purple background with a white card in the middle.
# The card holds the three labels, the three boxes, and the Join button.
purple = "#6a1b9a"
join_frame = tk.Frame(root, bg=purple)

# A white box (the card). place() with relx/rely=0.5 and anchor="center"
# puts it in the exact middle of the purple area, even if the window is resized.
card = tk.Frame(join_frame, bg="white", padx=24, pady=24)
card.place(relx=0.5, rely=0.5, anchor="center")

# Box 1: the server's address (the IP of the laptop running server.py)
# Each label sits above its box. fill="x" stretches the box to the card's width.
host_label = tk.Label(card, text="Server address", bg="white", font=("Arial", 10, "bold"))
host_label.pack(pady=(0, 4))
host_box = tk.Entry(card, width=26, justify="center", font=("Arial", 12), relief="flat", highlightthickness=1, highlightbackground="#aaaaaa", highlightcolor=purple)
host_box.insert(0, "localhost")  # a default, so testing on one laptop is quick
host_box.pack(fill="x", ipady=6, pady=(0, 12))

# Box 2: the join code the admin gets when they create a room
code_label = tk.Label(card, text="Room code", bg="white", font=("Arial", 10, "bold"))
code_label.pack(pady=(0, 4))
code_box = tk.Entry(card, width=26, justify="center", font=("Arial", 12), relief="flat", highlightthickness=1, highlightbackground="#aaaaaa", highlightcolor=purple)
code_box.pack(fill="x", ipady=6, pady=(0, 12))

# Box 3: the name other students will see
name_label = tk.Label(card, text="Nickname", bg="white", font=("Arial", 10, "bold"))
name_label.pack(pady=(0, 4))
name_box = tk.Entry(card, width=26, justify="center", font=("Arial", 12), relief="flat", highlightthickness=1, highlightbackground="#aaaaaa", highlightcolor=purple)
name_box.pack(fill="x", ipady=6, pady=(0, 16))

# The Join button. It is black with white text and stretches across the card.
# We attach what it does later, once that function exists.
join_button = tk.Button(
    card,
    text="Join",
    bg="black",
    fg="white",
    activebackground="#333333",
    activeforeground="white",
    disabledforeground="gray",
    font=("Arial", 12, "bold"),
    relief="flat",
    pady=8,
)
join_button.pack(fill="x")

# A line of text under the button that tells the student what is happening
status_label = tk.Label(card, text="", bg="white", wraplength=260, fg="red")
status_label.pack(pady=(10, 0))

# Do this step: gray placeholder text inside the empty boxes
# Tkinter has no built-in placeholder, so we fake it. When a box is empty we
# type a hint into it in gray. When the student clicks the box, the hint
# disappears and the text turns black. If they click away and left it empty,
# the hint comes back. A gray box means "this is only a hint, not real text".
hints = {
    host_box: "Enter server address",
    code_box: "Enter room code",
    name_box: "Enter nickname",
}


# Runs when the student clicks into a box: remove the hint if it is showing
def focus_in(event):
    box = event.widget
    if box.cget("fg") == "gray":
        box.delete(0, "end")
        box.config(fg="black")


# Runs when the student clicks out of a box: bring the hint back if it is empty
def focus_out(event):
    box = event.widget
    if box.get() == "":
        box.insert(0, hints[box])
        box.config(fg="gray")


# Gives back what the student really typed (nothing, if only the hint is showing)
def read_box(box):
    if box.cget("fg") == "gray":
        return ""
    return box.get().strip()


# Set up all three boxes: start with the hint in the empty ones, and watch for clicks
for box in hints:
    box.bind("<FocusIn>", focus_in)
    box.bind("<FocusOut>", focus_out)
    if box.get() == "":
        box.insert(0, hints[box])
        box.config(fg="gray")

# ---------- Screen 2: lobby screen (task 2) ----------
# The lobby uses the same purple background as the join screen.
lobby_frame = tk.Frame(root, bg=purple)

# The room code on one line, in white on the purple background.
# "Room code:" is normal text and the code itself is bold, so they are two labels
# placed side by side inside one Frame.
code_row = tk.Frame(lobby_frame, bg=purple)
code_row.pack(pady=(30, 14))

lobby_code_caption = tk.Label(code_row, text="Room code:", bg=purple, fg="white", font=("Arial", 26))
lobby_code_caption.pack(side="left")

# The code itself (filled in once the server says OK)
lobby_code_label = tk.Label(code_row, text="", bg=purple, fg="white", font=("Arial", 26, "bold"))
lobby_code_label.pack(side="left", padx=(6, 0))

# Shows how many students are in the room, e.g. "Players (3)"
lobby_count_label = tk.Label(
    lobby_frame, text="Players", bg=purple, fg="white", font=("Arial", 11, "bold")
)
lobby_count_label.pack()

# The white box that holds the list of players.
# A Canvas is a drawing area that can scroll. We put a Frame inside it, and
# each player gets their own small box inside that Frame. This is how we get
# a scrollable list of boxes, because a plain Listbox cannot hold boxes.
list_height = 190  # how tall the white list area is, in pixels
list_card = tk.Frame(lobby_frame, bg="white", padx=8, pady=8)
list_card.pack(pady=4)
list_card.columnconfigure(0, weight=1)

players_canvas = tk.Canvas(list_card, width=250, height=list_height, bg="white", highlightthickness=0)
players_canvas.grid(row=0, column=0, sticky="nsew")

# The scroll bar. It is only shown when there are too many players to fit.
players_scrollbar = tk.Scrollbar(list_card, orient="vertical", command=players_canvas.yview)
players_scrollbar.grid(row=0, column=1, sticky="ns")
players_scrollbar.grid_remove()  # hidden for now (grid_remove hides it but remembers its place)
players_canvas.config(yscrollcommand=players_scrollbar.set)

# The Frame inside the canvas. Every player's box goes in here.
players_inner = tk.Frame(players_canvas, bg="white")
inner_id = players_canvas.create_window((0, 0), window=players_inner, anchor="nw")

# Whenever the inner Frame changes size, tell the canvas how far it can scroll
players_inner.bind(
    "<Configure>", lambda event: players_canvas.config(scrollregion=players_canvas.bbox("all"))
)
# Whenever the canvas changes width, stretch the inner Frame to match it
players_canvas.bind("<Configure>", lambda event: players_canvas.itemconfigure(inner_id, width=event.width))
# Let the mouse wheel scroll the list (this has no effect if everything already fits)
root.bind("<MouseWheel>", lambda event: players_canvas.yview_scroll(int(-event.delta / 120), "units"))

lobby_wait_label = tk.Label(
    lobby_frame, text="Waiting for the admin to start the quiz...", bg=purple, fg="white"
)
lobby_wait_label.pack(pady=10)

# ---------- Screen 3: question screen (placeholder until task 3) ----------
question_frame = tk.Frame(root)

question_label = tk.Label(question_frame, text="", wraplength=340, font=("Arial", 13))
question_label.pack(pady=40)

# Start on the join screen
join_frame.pack(fill="both", expand=True)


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
    # Read the three boxes. read_box() removes spaces at the start and end,
    # and gives "" if only the gray hint is showing. We strip the code ourselves
    # because the server would not, and a code with a space in it would never
    # match any room.
    host = read_box(host_box)
    code = read_box(code_box)
    name = read_box(name_box)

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

    # Remember what we asked for, so the lobby can show it once the server says OK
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

        # The server accepted our JOIN, so switch from the join screen to the lobby.
        # The player list is empty for a moment, until LOBBY_UPDATE arrives.
        if kind == "OK" and message.get("request") == "JOIN":
            join_frame.pack_forget()
            lobby_frame.pack(fill="both", expand=True)
            lobby_code_label.config(text=info["code"])
            lobby_count_label.config(text="Players")
            for child in players_inner.winfo_children():
                child.destroy()

        # The server refused our JOIN, so show why and let the student try again
        elif kind == "ERROR" and message.get("request") == "JOIN":
            reason = message.get("reason")
            status_label.config(text=error_text.get(reason, reason), fg="red")
            join_button.config(state="normal")

        # The server sent the list of students in the room. It sends a new one
        # every time someone joins, leaves, or is kicked, so we redraw the list.
        elif kind == "LOBBY_UPDATE":
            lobby_count_label.config(text=f"Players ({len(message['players'])})")

            # Throw away the old player boxes, then make a fresh one for each player
            for child in players_inner.winfo_children():
                child.destroy()

            for name in message["players"]:
                # Each player gets a white box with a thin gray outline
                player_box = tk.Frame(
                    players_inner, bg="white", highlightbackground="#aaaaaa", highlightthickness=1
                )
                player_box.pack(fill="x", padx=4, pady=3)

                # Add "(you)" after the student's own name
                shown_name = name
                if name == info["name"]:
                    shown_name = name + "  (you)"

                player_label = tk.Label(
                    player_box, text=shown_name, bg="white", fg="black",
                    font=("Arial", 11), anchor="w", padx=10, pady=6
                )
                player_label.pack(fill="x")

            # Show the scroll bar only if the player boxes are taller than the white area.
            # update_idletasks() makes Tkinter work out the new sizes first.
            root.update_idletasks()
            if players_inner.winfo_reqheight() > list_height:
                players_scrollbar.grid()
            else:
                players_scrollbar.grid_remove()

        # The first question arrived, so the quiz has started and we leave the lobby.
        # Until this message comes, we simply stay in the lobby.
        # This is only a placeholder. Task 3 will build the real question screen.
        elif kind == "QUESTION":
            lobby_frame.pack_forget()
            question_frame.pack(fill="both", expand=True)
            question_label.config(
                text=f"Question {message['number']} of {message['total']}\n\n{message['text']}"
            )

        # The connection to the server was lost, so go back to the join screen
        elif kind == "CONNECTION_CLOSED":
            connection["sock"] = None
            lobby_frame.pack_forget()
            question_frame.pack_forget()
            join_frame.pack(fill="both", expand=True)
            status_label.config(text="Lost the connection to the server.", fg="red")
            join_button.config(state="normal")

    # Ask the window to run this function again in 100 ms
    root.after(100, check_queue)


# Do this step: start the loop and show the window
# check_queue() starts the 100 ms checking, and mainloop() keeps the window
# open and responding until the student closes it.
check_queue()
root.mainloop()