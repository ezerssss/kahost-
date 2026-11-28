"""TCP connection helpers for the Tkinter admin client."""

import queue
import socket
import threading
from tkinter import TclError

from protocol import PORT, decode, receive, send


class AdminConnection:
    """Receive protocol messages off-thread and deliver them to Tkinter by queue."""

    def __init__(self, host, port=PORT):
        self.host = host
        self.port = port
        self.messages = queue.Queue()

        self._state = "disconnected"
        self._state_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._socket = None
        self._worker = None
        self._stop_event = threading.Event()

        self._poll_root = None
        self._poll_handler = None
        self._poll_interval = 100
        self._poll_after_id = None
        self._poll_generation = 0
        self._polling = False

    def connect(self):
        """Start connecting in a background thread; status arrives in messages."""
        with self._state_lock:
            if self._state != "disconnected":
                raise RuntimeError("Connection is already active")
            if self._worker is not None and self._worker.is_alive():
                raise RuntimeError("Previous connection is still closing")

            self._state = "connecting"
            self._stop_event.clear()
            self._worker = threading.Thread(target=self._receive_messages, daemon=True)
            self._worker.start()

    def send(self, message, corrupt=False):
        """Send a protocol message, raising if the connection is unavailable."""
        with self._send_lock:
            with self._state_lock:
                sock = self._socket
                if self._state != "connected" or sock is None:
                    raise ConnectionError("Not connected to the server")

            try:
                send(sock, message, corrupt=corrupt)
            except OSError as error:
                self.messages.put(
                    {"type": "CONNECTION_ERROR", "message": str(error)}
                )
                self.disconnect()
                raise

    def start_polling(self, root, handler, interval_ms=100):
        """Deliver queued messages to handler on Tk's thread using root.after."""
        if interval_ms < 1:
            raise ValueError("interval_ms must be positive")
        if self._polling:
            raise RuntimeError("Polling is already active")

        self._polling = True
        self._poll_root = root
        self._poll_handler = handler
        self._poll_interval = interval_ms
        self._poll_generation += 1
        generation = self._poll_generation
        self._schedule_poll(generation, delay=0)

    def stop_polling(self):
        """Cancel the active Tk polling loop. Call from Tk's thread."""
        self._poll_generation += 1
        self._polling = False
        after_id = self._poll_after_id
        root = self._poll_root
        self._poll_after_id = None
        self._poll_root = None
        self._poll_handler = None
        if after_id is not None and root is not None:
            try:
                root.after_cancel(after_id)
            except (AttributeError, TclError, RuntimeError):
                pass

    def disconnect(self):
        """Stop receiving and close the socket without blocking Tk's thread."""
        with self._state_lock:
            if self._state == "disconnected":
                return

            self._state = "closing"
            self._stop_event.set()
            sock = self._socket

        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def _receive_messages(self):
        sock = None
        try:
            sock = socket.create_connection((self.host, self.port))
            with self._state_lock:
                if self._stop_event.is_set():
                    return
                self._socket = sock
                self._state = "connected"

            self.messages.put({"type": "CONNECTION_STATUS", "status": "connected"})

            for line in receive(sock):
                if self._stop_event.is_set():
                    break
                try:
                    message = decode(line)
                except (TypeError, ValueError) as error:
                    self.messages.put(
                        {"type": "PROTOCOL_ERROR", "message": str(error)}
                    )
                    continue

                if message is None:
                    self.messages.put(
                        {
                            "type": "PROTOCOL_ERROR",
                            "message": "Received a message with an invalid CRC.",
                        }
                    )
                elif not isinstance(message, dict):
                    self.messages.put(
                        {
                            "type": "PROTOCOL_ERROR",
                            "message": (
                                "Received a protocol message that is not an object."
                            ),
                        }
                    )
                else:
                    self.messages.put(message)

            if not self._stop_event.is_set():
                self.messages.put({"type": "CONNECTION_CLOSED"})
        except OSError as error:
            if not self._stop_event.is_set():
                self.messages.put(
                    {"type": "CONNECTION_ERROR", "message": str(error)}
                )
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            with self._state_lock:
                if self._socket is sock:
                    self._socket = None
                self._state = "disconnected"

    def _schedule_poll(self, generation, delay=None):
        if (
            not self._polling
            or generation != self._poll_generation
            or self._poll_root is None
        ):
            return
        wait = self._poll_interval if delay is None else delay
        self._poll_after_id = self._poll_root.after(
            wait, lambda: self._poll_messages(generation)
        )

    def _poll_messages(self, generation):
        self._poll_after_id = None
        if (
            not self._polling
            or generation != self._poll_generation
            or self._poll_handler is None
        ):
            return

        handler = self._poll_handler
        try:
            for _ in range(100):
                try:
                    message = self.messages.get_nowait()
                except queue.Empty:
                    break
                handler(message)
        finally:
            self._schedule_poll(generation)
