"""Login form for the Kahost admin client."""

import tkinter as tk
from tkinter import ttk

from protocol import PORT


class LoginView:
    def __init__(self, parent, on_submit):
        self.on_submit = on_submit
        self.frame = ttk.Frame(parent, padding=(42, 38, 42, 32))
        self.frame.pack(fill="both", expand=True)

        ttk.Label(
            self.frame, text="Kahost", font=("TkDefaultFont", 23, "bold")
        ).pack(anchor="w")
        ttk.Label(
            self.frame,
            text="Sign in to host a quiz",
            font=("TkDefaultFont", 13),
        ).pack(anchor="w", pady=(18, 5))
        ttk.Label(
            self.frame,
            text="Connect to the Kahost server on your local network.",
            wraplength=360,
        ).pack(anchor="w", pady=(0, 24))

        ttk.Label(self.frame, text="Server address").pack(anchor="w", pady=(0, 5))
        self.host_var = tk.StringVar(value="localhost")
        self.host_entry = ttk.Entry(self.frame, textvariable=self.host_var)
        self.host_entry.pack(fill="x", ipady=5)

        ttk.Label(self.frame, text="Admin password").pack(
            anchor="w", pady=(17, 5)
        )
        self.password_var = tk.StringVar()
        self.password_entry = ttk.Entry(
            self.frame, textvariable=self.password_var, show="•"
        )
        self.password_entry.pack(fill="x", ipady=5)

        self.status_var = tk.StringVar(value=f"Port {PORT}")
        self.status_label = ttk.Label(
            self.frame, textvariable=self.status_var, wraplength=360
        )
        self.status_label.pack(anchor="w", pady=(16, 12))
        self.submit_button = ttk.Button(
            self.frame,
            text="Connect and sign in",
            command=self.submit,
            default="active",
        )
        self.submit_button.pack(fill="x", ipady=5)
        self.host_entry.bind("<Return>", self.submit)
        self.password_entry.bind("<Return>", self.submit)
        self.host_entry.focus_set()

    def submit(self, _event=None):
        host = self.host_var.get().strip()
        password = self.password_var.get()
        if not host:
            self.set_status("Enter the server address.", error=True)
            self.host_entry.focus_set()
        elif not password:
            self.set_status("Enter the admin password.", error=True)
            self.password_entry.focus_set()
        else:
            self.on_submit(host, password)
        return "break"

    def set_busy(self, busy):
        state = tk.DISABLED if busy else tk.NORMAL
        self.host_entry.configure(state=state)
        self.password_entry.configure(state=state)
        self.submit_button.configure(state=state)

    def set_status(self, message, error=False):
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "TLabel")

    def show_retry(self):
        self.set_busy(False)
        self.host_entry.configure(state=tk.DISABLED)
        self.submit_button.configure(text="Try again")
        self.password_entry.focus_set()

