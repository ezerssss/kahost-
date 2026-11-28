"""Tkinter entry point for the Kahost admin client."""

import tkinter as tk
from tkinter import ttk

from admin_connection import AdminConnection
from protocol import PORT


class AdminLoginApp:
    def __init__(self, root):
        self.root = root
        self.connection = None
        self.connected = False
        self.authenticating = False

        root.title("Kahost Admin")
        root.geometry("460x440")
        root.minsize(400, 400)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Return>", self._submit)

        self.content = ttk.Frame(root, padding=(42, 38, 42, 32))
        self.content.pack(fill="both", expand=True)
        ttk.Style(root).configure("Error.TLabel", foreground="#a12d2d")

        ttk.Label(self.content, text="Kahost", font=("TkDefaultFont", 23, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            self.content,
            text="Sign in to host a quiz",
            font=("TkDefaultFont", 13),
        ).pack(anchor="w", pady=(18, 5))
        ttk.Label(
            self.content,
            text="Connect to the Kahost server on your local network.",
            wraplength=360,
        ).pack(anchor="w", pady=(0, 24))

        ttk.Label(self.content, text="Server address").pack(anchor="w", pady=(0, 5))
        self.host_var = tk.StringVar(value="localhost")
        self.host_entry = ttk.Entry(self.content, textvariable=self.host_var)
        self.host_entry.pack(fill="x", ipady=5)

        ttk.Label(self.content, text="Admin password").pack(
            anchor="w", pady=(17, 5)
        )
        self.password_var = tk.StringVar()
        self.password_entry = ttk.Entry(
            self.content, textvariable=self.password_var, show="•"
        )
        self.password_entry.pack(fill="x", ipady=5)

        self.status_var = tk.StringVar(value=f"Port {PORT}")
        self.status_label = ttk.Label(
            self.content,
            textvariable=self.status_var,
            wraplength=360,
        )
        self.status_label.pack(anchor="w", pady=(16, 12))

        self.submit_button = ttk.Button(
            self.content,
            text="Connect and sign in",
            command=self._submit,
            default="active",
        )
        self.submit_button.pack(fill="x", ipady=5)
        self.host_entry.focus_set()

    def _submit(self, _event=None):
        if self.authenticating:
            return "break"

        if not self.host_var.get().strip():
            self._set_status("Enter the server address.", error=True)
            self.host_entry.focus_set()
            return "break"

        if not self.password_var.get():
            self._set_status("Enter the admin password.", error=True)
            self.password_entry.focus_set()
            return "break"

        if self.connected:
            self._send_login()
            return "break"

        self._connect()
        return "break"

    def _connect(self):
        self.connection = AdminConnection(self.host_var.get().strip(), PORT)
        self.connection.start_polling(self.root, self._handle_message)
        self.authenticating = True
        self._set_form_state(tk.DISABLED)
        self.submit_button.configure(state=tk.DISABLED)
        self._set_status(f"Connecting to {self.host_var.get().strip()}…")
        try:
            self.connection.connect()
        except RuntimeError as error:
            self._connection_failed(str(error))

    def _send_login(self):
        self.authenticating = True
        self.password_entry.configure(state=tk.DISABLED)
        self.submit_button.configure(state=tk.DISABLED)
        self._set_status("Signing in…")
        try:
            self.connection.send(
                {"type": "ADMIN_LOGIN", "password": self.password_var.get()}
            )
        except (ConnectionError, OSError) as error:
            self._connection_failed(str(error))

    def _handle_message(self, message):
        kind = message.get("type")

        if kind == "CONNECTION_STATUS" and message.get("status") == "connected":
            self.connected = True
            self._set_status("Connected. Signing in…")
            self._send_login()
        elif kind == "CONNECTION_ERROR":
            self._connection_failed(message.get("message", "Connection failed."))
        elif kind == "CONNECTION_CLOSED":
            self._connection_failed("The server closed the connection.")
        elif kind == "PROTOCOL_ERROR":
            self._set_status(
                message.get("message", "Invalid server response."), error=True
            )
        elif kind == "ERROR" and message.get("request") == "ADMIN_LOGIN":
            self.authenticating = False
            reason = message.get("reason")
            if reason == "wrong_password":
                detail = "The password was not accepted."
            else:
                detail = f"Sign-in failed: {reason or 'server error'}."
            self._set_status(detail, error=True)
            self.password_entry.configure(state=tk.NORMAL)
            self.submit_button.configure(text="Try again", state=tk.NORMAL)
            self.password_entry.focus_set()
        elif kind == "OK" and message.get("request") == "ADMIN_LOGIN":
            self._show_placeholder()

    def _connection_failed(self, detail):
        self.authenticating = False
        self.connected = False
        connection = self.connection
        self.connection = None
        if connection is not None:
            connection.stop_polling()
            connection.disconnect()
        self._set_form_state(tk.NORMAL)
        self.submit_button.configure(text="Connect and sign in", state=tk.NORMAL)
        self._set_status(f"Could not sign in: {detail}", error=True)

    def _set_form_state(self, state):
        self.host_entry.configure(state=state)
        self.password_entry.configure(state=state)

    def _set_status(self, message, error=False):
        self.status_var.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "TLabel")

    def _show_placeholder(self):
        self.authenticating = False
        self.root.unbind("<Return>")
        for widget in self.content.winfo_children():
            widget.destroy()
        ttk.Label(self.content, text="Kahost", font=("TkDefaultFont", 23, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            self.content,
            text="Admin dashboard coming next.",
            font=("TkDefaultFont", 13),
            wraplength=360,
        ).pack(anchor="w", pady=(24, 0))

    def close(self):
        if self.connection is not None:
            self.connection.stop_polling()
            self.connection.disconnect()
        self.root.destroy()


def main():
    root = tk.Tk()
    AdminLoginApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
