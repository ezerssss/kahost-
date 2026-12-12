# Kahost student window
# Task 1: join a room with its code and a nickname
# Task 2: wait in the lobby until the admin starts
# Task 3: answer each question before its timer runs out
# Task 4: see the result and the current score when the question ends
# Task 5: see the final leaderboard (top three) and the scoreboard (everyone)
# Task 6: show a page when the student is kicked, or when the admin closes the room
# Run from the project root:  python -m student.app

# Do this step: import what we need
# queue   = a safe mailbox for passing messages between two threads
# socket  = lets us connect to the server over TCP
# threading = lets us run code in the background
# time    = gives us a stopwatch for the countdown timer
# tkinter = the library that draws the window (tkfont measures how wide text is)
# protocol = the team's shared file that adds and checks the CRC for us
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import font as tkfont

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

# Everything about the quiz that is running right now:
#   seconds        = how long the current question lasts
#   ends_at        = the moment our countdown reaches zero (None when no countdown is running)
#   can_answer     = True while the student is still allowed to click an answer
#   choice         = which tile (0 to 3) the student clicked, or None if they have not
#   score          = the student's total score so far
#   popup_at       = the moment to show the score pop-up (None when nothing is planned)
#   popup_close_at = the moment to close the score pop-up
quiz = {
    "seconds": 20,
    "ends_at": None,
    "can_answer": False,
    "choice": None,
    "score": 0,
    "popup_at": None,
    "popup_close_at": None,
}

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
    "no_question": "Too late! That question already ended.",
    "already_answered": "You already answered this question.",
    "bad_choice": "That is not a valid answer.",
    "not_in_room": "You are not in a room any more.",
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
code_label = tk.Label(card, text="Room code", bg="white", font=("Arial", 25, "bold"))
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
code_row.pack(pady=(30, 10))

lobby_code_caption = tk.Label(code_row, text="Room code:", bg=purple, fg="white", font=("Arial", 16))
lobby_code_caption.pack(side="left")

# The code itself (filled in once the server says OK)
lobby_code_label = tk.Label(code_row, text="", bg=purple, fg="white", font=("Arial", 16, "bold"))
lobby_code_label.pack(side="left", padx=(6, 0))

# The quiz title, in a box with no fill (the purple shows through) and a white outline.
# A Frame can draw an outline with highlightthickness, and highlightbackground is its color.
# The title text is filled in when the server sends LOBBY_UPDATE.
lobby_quiz_box = tk.Frame(
    lobby_frame, bg=purple, highlightbackground="white", highlightthickness=2, padx=18, pady=6
)
lobby_quiz_box.pack(pady=(0, 14))

lobby_quiz_label = tk.Label(
    lobby_quiz_box, text="", bg=purple, fg="white", font=("Arial", 13), wraplength=300, justify="center"
)
lobby_quiz_label.pack()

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
root.bind(
    "<MouseWheel>",
    lambda event: (
        players_canvas.yview_scroll(int(-event.delta / 120), "units"),
        scores_canvas.yview_scroll(int(-event.delta / 120), "units"),
    ),
)

lobby_wait_label = tk.Label(
    lobby_frame, text="Waiting for the admin to start the quiz...", bg=purple, fg="white"
)
lobby_wait_label.pack(pady=10)

# ---------- Screen 3: question screen (tasks 3 and 4) ----------
# This screen follows the picture you shared: a question card on top, four colored
# answer tiles, and a bar at the bottom. Here the bar is the countdown timer.
page_bg = "#f3f3f3"
navy = "#1f1b4d"
question_frame = tk.Frame(root, bg=page_bg)


# A small helper that draws a box with rounded corners on a canvas.
# Tkinter cannot draw rounded boxes by itself, so we draw 2 rectangles and
# 4 circles that overlap. "tag" is a name we give the pieces, so that we can
# change their color all at once later.
def draw_rounded(canvas, x1, y1, x2, y2, r, color, tag):
    canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=color, outline=color, tags=tag)
    canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=color, outline=color, tags=tag)
    for cx, cy in [(x1, y1), (x2 - 2 * r, y1), (x1, y2 - 2 * r), (x2 - 2 * r, y2 - 2 * r)]:
        canvas.create_oval(cx, cy, cx + 2 * r, cy + 2 * r, fill=color, outline=color, tags=tag)


# The score, on top of the question: the word "Score" and the number next to it
score_row = tk.Frame(question_frame, bg=page_bg)
score_row.pack(fill="x", padx=30, pady=(14, 4))

score_caption = tk.Label(score_row, text="Score", bg=page_bg, fg="#7a7a8c", font=("Arial", 11, "bold"))
score_caption.pack(side="left")

score_value_label = tk.Label(score_row, text="0", bg=page_bg, fg=navy, font=("Arial", 18, "bold"))
score_value_label.pack(side="left", padx=(8, 0))

# The question card: a white rounded box with a light gray one just behind it (a shadow).
# It shows the question number in small text and the question itself in big bold text.
question_canvas = tk.Canvas(question_frame, width=680, height=130, bg=page_bg, highlightthickness=0)
question_canvas.pack(pady=(0, 6))
draw_rounded(question_canvas, 2, 5, 678, 128, 16, "#dedede", "shadow")
draw_rounded(question_canvas, 0, 2, 676, 124, 16, "white", "card")
question_number_text = question_canvas.create_text(
    338, 24, text="", fill="#7a7a8c", font=("Arial", 11, "bold")
)
question_text = question_canvas.create_text(
    338, 76, text="", width=620, justify="center", fill=navy, font=("Arial", 18, "bold")
)

# The four answer tiles. Each tile has 3 colors:
#   tile_colors = the normal color, while the student is answering
#   tile_bright = a brighter version, for the correct answer when the result is shown
#   tile_faded  = a pale version, for the tiles that are not the correct answer
tile_colors = ["#d01c38", "#1560bd", "#d99a00", "#2a8a14"]
tile_bright = ["#ff3355", "#2f80ff", "#ffc21a", "#3ed01f"]
tile_faded = ["#e8a9b3", "#a9c3e6", "#ecd9a3", "#b3d6a9"]

tiles_frame = tk.Frame(question_frame, bg=page_bg)
tiles_frame.pack()

# Build the 4 tiles in a loop. Tile 0 is red with a triangle, 1 is blue with a
# diamond, 2 is yellow with a circle, 3 is green with a square. They sit in a 2 x 2 grid.
tiles = []
for i in range(4):
    tile = tk.Canvas(tiles_frame, width=332, height=92, bg=page_bg, highlightthickness=0, cursor="hand2")
    tile.grid(row=i // 2, column=i % 2, padx=6, pady=5)
    draw_rounded(tile, 0, 0, 332, 92, 12, tile_colors[i], "bg")

    if i == 0:
        tile.create_polygon(44, 26, 62, 62, 26, 62, fill="white", outline="")
    elif i == 1:
        tile.create_polygon(44, 24, 64, 46, 44, 68, 24, 46, fill="white", outline="")
    elif i == 2:
        tile.create_oval(26, 28, 62, 64, fill="white", outline="")
    else:
        tile.create_rectangle(27, 28, 61, 64, fill="white", outline="")

    # The answer text (filled in when a question arrives).
    # width=165 makes long answers wrap before they reach the check mark on the right.
    tile.create_text(
        88, 46, text="", anchor="w", width=165, fill="white", font=("Arial", 14, "bold"), tags="label"
    )
    tiles.append(tile)

# A line of text under the tiles that tells the student what is happening
answer_status_label = tk.Label(question_frame, text="", bg=page_bg, fg=navy, font=("Arial", 13, "bold"))
answer_status_label.pack(pady=(6, 2))

# The timer: a purple bar that shrinks as time runs out, with the seconds left on the right
timer_width = 620
timer_canvas = tk.Canvas(question_frame, width=680, height=30, bg=page_bg, highlightthickness=0)
timer_canvas.pack(pady=(2, 10))
timer_canvas.create_rectangle(0, 9, timer_width, 21, fill="#dcdcdc", outline="")  # the empty track
timer_fill = timer_canvas.create_rectangle(0, 9, timer_width, 21, fill=purple, outline="")
timer_text = timer_canvas.create_text(676, 15, text="", anchor="e", fill=navy, font=("Arial", 16, "bold"))

# The score pop-up. It is a white box that is placed on top of the question screen
# for a moment, then taken away. It is not shown until we call place() on it.
popup_frame = tk.Frame(
    question_frame, bg="white", highlightbackground=navy, highlightthickness=3, padx=50, pady=20
)

popup_result_label = tk.Label(popup_frame, text="", bg="white", font=("Arial", 22, "bold"))
popup_result_label.pack()

popup_points_label = tk.Label(popup_frame, text="", bg="white", fg="#555555", font=("Arial", 14))
popup_points_label.pack(pady=(2, 10))

popup_score_caption = tk.Label(popup_frame, text="Score", bg="white", fg="#7a7a8c", font=("Arial", 11, "bold"))
popup_score_caption.pack()

popup_score_label = tk.Label(popup_frame, text="0", bg="white", fg=navy, font=("Arial", 36, "bold"))
popup_score_label.pack()

# ---------- Screen 4: leaderboard (task 5) ----------
# Shows the top three players on a podium: 1st in the middle, 2nd on the left,
# 3rd on the right. The podium is drawn when the server sends LEADERBOARD.
leaderboard_frame = tk.Frame(root, bg=purple)

# A white bar across the top with the title
leaderboard_header = tk.Label(
    leaderboard_frame, text="Top scorers!", bg="white", fg="#333333",
    font=("Arial", 26, "bold italic"), pady=8
)
leaderboard_header.pack(fill="x")

# The drawing area for the podium. podium_bottom is the line all three blocks stand on.
podium_bottom = 360
leaderboard_canvas = tk.Canvas(leaderboard_frame, width=720, height=450, bg=purple, highlightthickness=0)
leaderboard_canvas.pack(fill="both", expand=True)

# The "Results" button under the podium. It opens the scoreboard.
# create_window() puts a button inside the canvas, at a spot we choose.
results_button = tk.Button(
    leaderboard_canvas, text="Results", bg="#3b9ae1", fg="white",
    activebackground="#2f84c4", activeforeground="white",
    font=("Arial", 12, "bold"), relief="flat", padx=20, pady=6
)
results_window = leaderboard_canvas.create_window(360, 410, window=results_button)

# Keep the podium and the Results button in the middle when the window gets wider.
# Everything with the tag "center" is moved sideways by the same amount. We draw
# everything as if the window were 720 wide, then slide it by "podium_shift".
leaderboard_canvas.addtag_withtag("center", results_window)
podium_shift = {"x": 0}


# Runs every time the canvas changes size (for example, when the window is maximized)
def recenter_podium(event):
    new_shift = (event.width - 720) / 2
    leaderboard_canvas.move("center", new_shift - podium_shift["x"], 0)
    podium_shift["x"] = new_shift


leaderboard_canvas.bind("<Configure>", recenter_podium)

# The button in the upper-right corner that goes back to the join screen
leaderboard_back_button = tk.Button(
    leaderboard_frame, text="Join a room", bg="#3b9ae1", fg="white",
    activebackground="#2f84c4", activeforeground="white",
    font=("Arial", 11, "bold"), relief="flat", padx=12, pady=4
)
leaderboard_back_button.place(relx=1.0, x=-14, y=70, anchor="ne")

# ---------- Screen 5: scoreboard (task 5) ----------
# Shows everyone, from the highest score to the lowest, on a blue background.
blue = "#2547c9"
navy_row = "#0b1f6b"
scoreboard_frame = tk.Frame(root, bg=blue)

# A white box with the title
scoreboard_title_box = tk.Frame(scoreboard_frame, bg="white", padx=50, pady=10)
scoreboard_title_box.pack(pady=(20, 16))
scoreboard_title_label = tk.Label(
    scoreboard_title_box, text="Scoreboard", bg="white", fg="#222222", font=("Arial", 22, "bold")
)
scoreboard_title_label.pack()

# The list of players. Like the lobby, it is a scrollable canvas with a Frame inside,
# and the scroll bar only appears when there are too many players to fit.
scores_height = 390
scores_area = tk.Frame(scoreboard_frame, bg=blue)
scores_area.pack()

scores_canvas = tk.Canvas(scores_area, width=600, height=scores_height, bg=blue, highlightthickness=0)
scores_canvas.grid(row=0, column=0)

scores_scrollbar = tk.Scrollbar(scores_area, orient="vertical", command=scores_canvas.yview)
scores_scrollbar.grid(row=0, column=1, sticky="ns")
scores_scrollbar.grid_remove()
scores_canvas.config(yscrollcommand=scores_scrollbar.set)

scores_inner = tk.Frame(scores_canvas, bg=blue)
scores_inner_id = scores_canvas.create_window((0, 0), window=scores_inner, anchor="nw")
scores_inner.bind(
    "<Configure>", lambda event: scores_canvas.config(scrollregion=scores_canvas.bbox("all"))
)
scores_canvas.bind("<Configure>", lambda event: scores_canvas.itemconfigure(scores_inner_id, width=event.width))

# The button in the upper-right corner that goes back to the join screen
scoreboard_back_button = tk.Button(
    scoreboard_frame, text="Join a room", bg="white", fg="#222222",
    activebackground="#e6e6e6", activeforeground="#222222",
    font=("Arial", 11, "bold"), relief="flat", padx=12, pady=4
)
scoreboard_back_button.place(relx=1.0, x=-14, y=14, anchor="ne")

# ---------- Screen 6: "kicked" page (task 6) ----------
# Shown when the admin removes this student from the room.
# It is a purple page with one line of text in the middle, and a button in the upper-right.
kicked_frame = tk.Frame(root, bg=purple)

# place(relx=0.5, rely=0.5, anchor="center") puts the text in the exact middle of the page
kicked_label = tk.Label(
    kicked_frame, text="You have been removed from the room", bg=purple, fg="white",
    font=("Arial", 24, "bold")
)
kicked_label.place(relx=0.5, rely=0.5, anchor="center")

kicked_back_button = tk.Button(
    kicked_frame, text="Join a room", bg="#3b9ae1", fg="white",
    activebackground="#2f84c4", activeforeground="white",
    font=("Arial", 11, "bold"), relief="flat", padx=12, pady=4
)
kicked_back_button.place(relx=1.0, x=-14, y=14, anchor="ne")

# ---------- Screen 7: "room closed" page (task 6) ----------
# Shown when the admin closes the room before the quiz starts.
closed_frame = tk.Frame(root, bg=purple)

closed_label = tk.Label(
    closed_frame, text="The admin has closed the room", bg=purple, fg="white",
    font=("Arial", 24, "bold")
)
closed_label.place(relx=0.5, rely=0.5, anchor="center")

closed_back_button = tk.Button(
    closed_frame, text="Join a room", bg="#3b9ae1", fg="white",
    activebackground="#2f84c4", activeforeground="white",
    font=("Arial", 11, "bold"), relief="flat", padx=12, pady=4
)
closed_back_button.place(relx=1.0, x=-14, y=14, anchor="ne")


# Keep the message on ONE line. We measure how wide the text is, and make the font
# as big as possible (up to 28) while the text still fits inside the window, with
# some space left on both sides. This runs whenever the page changes size.
def fit_text(label, page_width):
    size = 28
    while size > 4:
        text_width = tkfont.Font(family="Arial", size=size, weight="bold").measure(label.cget("text"))
        if text_width <= page_width - 60:
            break
        size = size - 1
    label.config(font=("Arial", size, "bold"))


kicked_frame.bind("<Configure>", lambda event: fit_text(kicked_label, event.width))
closed_frame.bind("<Configure>", lambda event: fit_text(closed_label, event.width))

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


# Do this step: what happens when the student clicks an answer tile
def answer_clicked(event):
    # Ignore the click if we are not allowed to answer (time is up, or we already answered)
    if not quiz["can_answer"]:
        return

    # Work out which tile was clicked (0 to 3), lock the answer, and send it.
    # The server decides if it is right. We only tell it which tile we picked.
    choice = tiles.index(event.widget)
    quiz["can_answer"] = False
    quiz["choice"] = choice
    send(connection["sock"], {"type": "ANSWER", "choice": choice})

    # Fade the tiles we did not pick, so the chosen one stands out
    for i in range(4):
        if i != choice:
            tiles[i].itemconfig("bg", fill=tile_faded[i], outline=tile_faded[i])
            tiles[i].itemconfig("label", fill="#777777")

    answer_status_label.config(text="Answer locked in. Waiting for the results...", fg=navy)


# Connect every tile to the function above
for tile in tiles:
    tile.bind("<Button-1>", answer_clicked)


# Do this step: what the leaderboard and scoreboard buttons do
# "Results" swaps the leaderboard for the scoreboard.
def results_clicked():
    leaderboard_frame.pack_forget()
    scoreboard_frame.pack(fill="both", expand=True)


# "Join a room" goes back to the join screen. The server keeps our connection open
# after a quiz, so the student can join another room without reconnecting.
def back_to_join_clicked():
    leaderboard_frame.pack_forget()
    scoreboard_frame.pack_forget()
    kicked_frame.pack_forget()
    closed_frame.pack_forget()
    root.geometry("400x500")
    join_frame.pack(fill="both", expand=True)

    # Clear the old room code and nickname (the gray hints come back), because a new
    # room has a new code, and the student may want to use a different nickname
    for box in (code_box, name_box):
        box.delete(0, "end")
        box.insert(0, hints[box])
        box.config(fg="gray")

    status_label.config(text="", fg="red")
    join_button.config(state="normal")


# Connect the buttons to the functions above
results_button.config(command=results_clicked)
leaderboard_back_button.config(command=back_to_join_clicked)
scoreboard_back_button.config(command=back_to_join_clicked)
kicked_back_button.config(command=back_to_join_clicked)
closed_back_button.config(command=back_to_join_clicked)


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
            lobby_quiz_label.config(text="")
            lobby_count_label.config(text="Players")
            quiz["score"] = 0
            score_value_label.config(text="0")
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
            lobby_quiz_label.config(text=message["quiz"])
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

        # A question arrived. If this is the first one, the quiz has started and we
        # leave the lobby. If it is a later one, we replace the old question.
        # Until the first QUESTION comes, we simply stay in the lobby.
        elif kind == "QUESTION":
            lobby_frame.pack_forget()
            popup_frame.place_forget()
            root.geometry("720x540")
            question_frame.pack(fill="both", expand=True)

            # Show the question number and the question
            question_canvas.itemconfig(
                question_number_text, text=f"Question {message['number']} of {message['total']}"
            )
            question_canvas.itemconfig(question_text, text=message["text"])

            # Put the 4 answers on the tiles, in their normal colors
            for i in range(4):
                tiles[i].delete("mark")
                tiles[i].itemconfig("bg", fill=tile_colors[i], outline=tile_colors[i])
                tiles[i].itemconfig("label", text=message["options"][i], fill="white")

            answer_status_label.config(text="Pick an answer!", fg=navy)

            # Start our countdown. The server keeps the real timer, ours is for show.
            quiz["seconds"] = message["seconds"]
            quiz["ends_at"] = time.monotonic() + message["seconds"]
            quiz["can_answer"] = True
            quiz["choice"] = None
            quiz["popup_at"] = None
            quiz["popup_close_at"] = None

            # Start the bar purple again, since it turned red at the end of the last question
            timer_canvas.itemconfig(timer_fill, fill=purple)

        # The server said our answer was not accepted (for example, we were too late)
        elif kind == "ERROR" and message.get("request") == "ANSWER":
            reason = message.get("reason")
            answer_status_label.config(text=error_text.get(reason, reason), fg="#d01c38")
            quiz["can_answer"] = False
            quiz["choice"] = None  # the server did not count our answer

        # The question ended. Show the result on the tiles and plan the score pop-up.
        elif kind == "RESULT":
            quiz["can_answer"] = False
            quiz["ends_at"] = None
            quiz["score"] = message["score"]
            score_value_label.config(text=str(message["score"]))

            # message["answer"] is the number of the correct tile
            right_tile = message["answer"]
            for i in range(4):
                tiles[i].delete("mark")

                if i == right_tile:
                    # The correct tile gets brighter and a white check mark
                    tiles[i].itemconfig("bg", fill=tile_bright[i], outline=tile_bright[i])
                    tiles[i].itemconfig("label", fill="white")
                    tiles[i].create_line(
                        262, 48, 278, 64, 306, 28,
                        fill="white", width=7, capstyle="round", joinstyle="round", tags="mark"
                    )
                else:
                    # Every other tile fades out
                    tiles[i].itemconfig("bg", fill=tile_faded[i], outline=tile_faded[i])
                    tiles[i].itemconfig("label", fill="#777777")

            # Choose the words to show, based on what happened
            if message["correct"]:
                headline = "Correct!"
                color = "#26890c"
            elif quiz["choice"] is None:
                headline = "Time's up!"
                color = "#d01c38"
            else:
                headline = "Wrong answer"
                color = "#d01c38"

            answer_status_label.config(text=f"{headline}  +{message['points']} points", fg=color)

            # Fill in the pop-up now, but show it a moment later so the student can
            # first look at the colored tiles. The server waits only 3 seconds before
            # the next question, so the pop-up opens after 0.8 s and closes at 2.6 s.
            popup_result_label.config(text=headline, fg=color)
            popup_points_label.config(text=f"+{message['points']} points")
            popup_score_label.config(text=str(message["score"]))
            quiz["popup_at"] = time.monotonic() + 0.8
            quiz["popup_close_at"] = time.monotonic() + 2.6

        # The quiz is over. The server sent the final ranking (best score first).
        # We draw the podium for the top three, and fill the scoreboard with everyone.
        elif kind == "LEADERBOARD":
            quiz["ends_at"] = None
            quiz["can_answer"] = False
            quiz["popup_at"] = None
            quiz["popup_close_at"] = None
            popup_frame.place_forget()

            ranking = message["ranking"]

            # Draw the podium. Place 0 (1st) goes in the middle, place 1 (2nd) on the
            # left, place 2 (3rd) on the right. Each block is 170 wide, and 1st is tallest.
            leaderboard_canvas.delete("podium")
            column_x = [275, 85, 465]
            block_heights = [205, 155, 105]
            medal_colors = ["#f5b800", "#c4c4c4", "#f0993a"]

            # With only 1 or 2 players some columns stay empty. We slide the columns
            # that are used, so the podium is in the middle and not stuck to the left.
            how_many = min(3, len(ranking))
            used_left = min(column_x[:how_many])
            used_right = max(column_x[:how_many]) + 170
            group_offset = 360 - (used_left + used_right) / 2

            for place in range(how_many):
                player = ranking[place]
                x = column_x[place] + group_offset
                middle = x + 85
                top = podium_bottom - block_heights[place]

                # Add "(you)" after the student's own name
                shown_name = player["name"]
                if shown_name == info["name"]:
                    shown_name = shown_name + "  (you)"

                # The dark box with the name, above the block
                leaderboard_canvas.create_rectangle(
                    x, top - 65, x + 170, top - 17, fill="#4a136c", outline="", tags="podium"
                )
                leaderboard_canvas.create_text(
                    middle, top - 41, text=shown_name, width=155, fill="white",
                    font=("Arial", 14, "bold"), tags="podium"
                )

                # The lighter block, with the points inside it
                leaderboard_canvas.create_rectangle(
                    x, top, x + 170, podium_bottom, fill="#8f54b3", outline="", tags="podium"
                )
                leaderboard_canvas.create_text(
                    middle, top + 50, text=f"{player['score']} points", fill="white",
                    font=("Arial", 17, "bold"), tags="podium"
                )

                # The medal: a small blue ribbon, a colored circle, and the place number
                leaderboard_canvas.create_polygon(
                    middle - 11, top - 27, middle + 11, top - 27, middle, top - 4,
                    fill="#3b6fd6", outline="", tags="podium"
                )
                leaderboard_canvas.create_oval(
                    middle - 17, top - 17, middle + 17, top + 17,
                    fill=medal_colors[place], outline="white", width=2, tags="podium"
                )
                leaderboard_canvas.create_text(
                    middle, top, text=str(place + 1), fill="white",
                    font=("Arial", 14, "bold"), tags="podium"
                )

            # Slide the new podium to where the middle of the window is right now,
            # and add it to the "center" group so it keeps following the middle
            leaderboard_canvas.move("podium", podium_shift["x"], 0)
            leaderboard_canvas.addtag_withtag("center", "podium")

            # Fill the scoreboard: one row per player, from first place to last
            for child in scores_inner.winfo_children():
                child.destroy()

            for place in range(len(ranking)):
                player = ranking[place]

                # The first row is white, all the others are dark blue
                if place == 0:
                    row_bg = "white"
                    row_fg = "#222222"
                else:
                    row_bg = navy_row
                    row_fg = "white"

                shown_name = player["name"]
                if shown_name == info["name"]:
                    shown_name = shown_name + "  (you)"

                row = tk.Frame(scores_inner, bg=row_bg)
                row.pack(fill="x", pady=3)

                name_label = tk.Label(row, text=shown_name, bg=row_bg, fg=row_fg, font=("Arial", 16), anchor="w")
                name_label.pack(side="left", padx=20, pady=10)

                score_label = tk.Label(row, text=str(player["score"]), bg=row_bg, fg=row_fg, font=("Arial", 16))
                score_label.pack(side="right", padx=24)

            # Show the scroll bar only if the rows are taller than the list area
            root.update_idletasks()
            if scores_inner.winfo_reqheight() > scores_height:
                scores_scrollbar.grid()
            else:
                scores_scrollbar.grid_remove()
            scores_canvas.yview_moveto(0)

            # Swap the question screen for the leaderboard (the scoreboard waits for the button)
            question_frame.pack_forget()
            scoreboard_frame.pack_forget()
            root.geometry("720x540")
            leaderboard_frame.pack(fill="both", expand=True)

        # The admin removed us (KICKED), or closed the room before the quiz started (ROOM_CLOSED).
        # Both work the same way: stop everything that is running, then show the right page.
        # The page stays until the student presses "Join a room".
        elif kind == "KICKED" or kind == "ROOM_CLOSED":
            quiz["ends_at"] = None
            quiz["can_answer"] = False
            quiz["popup_at"] = None
            quiz["popup_close_at"] = None
            popup_frame.place_forget()
            lobby_frame.pack_forget()
            question_frame.pack_forget()

            if kind == "KICKED":
                kicked_frame.pack(fill="both", expand=True)
            else:
                closed_frame.pack(fill="both", expand=True)

        # The connection to the server was lost, so go back to the join screen
        elif kind == "CONNECTION_CLOSED":
            connection["sock"] = None
            quiz["ends_at"] = None
            quiz["can_answer"] = False
            quiz["popup_at"] = None
            quiz["popup_close_at"] = None
            popup_frame.place_forget()
            lobby_frame.pack_forget()
            question_frame.pack_forget()
            leaderboard_frame.pack_forget()
            scoreboard_frame.pack_forget()
            kicked_frame.pack_forget()
            closed_frame.pack_forget()
            root.geometry("400x500")
            join_frame.pack(fill="both", expand=True)
            status_label.config(text="Lost the connection to the server.", fg="red")
            join_button.config(state="normal")

    # Update the countdown timer: the bar gets shorter and the number counts down
    if quiz["ends_at"] is not None:
        seconds_left = quiz["ends_at"] - time.monotonic()

        # Time is up: stop the countdown and lock the tiles
        if seconds_left <= 0:
            seconds_left = 0
            quiz["ends_at"] = None
            if quiz["can_answer"]:
                quiz["can_answer"] = False
                answer_status_label.config(text="Time's up! Waiting for the results...", fg="#d01c38")

        timer_canvas.coords(timer_fill, 0, 9, timer_width * seconds_left / quiz["seconds"], 21)
        timer_canvas.itemconfig(timer_text, text=str(int(seconds_left + 0.99)))

        # The bar turns red for the last 5 seconds
        if seconds_left <= 5:
            timer_canvas.itemconfig(timer_fill, fill="#d01c38")

    # Open and close the score pop-up at the times we planned
    if quiz["popup_at"] is not None and time.monotonic() >= quiz["popup_at"]:
        popup_frame.place(relx=0.5, rely=0.5, anchor="center")
        popup_frame.lift()
        quiz["popup_at"] = None

    if quiz["popup_close_at"] is not None and time.monotonic() >= quiz["popup_close_at"]:
        popup_frame.place_forget()
        quiz["popup_close_at"] = None

    root.after(100, check_queue)


# Do this step: start the loop and show the window
# check_queue() starts the 100 ms checking, and mainloop() keeps the window
# open and responding until the student closes it.
check_queue()
root.mainloop()