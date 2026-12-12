import queue
import socket
import threading

import protocol


class Connection:
    def __init__(self, host):
        self.sock = socket.create_connection((host, protocol.PORT), timeout=5)
        self.sock.settimeout(None)
        self.inbox = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            for line in protocol.receive(self.sock):
                message = protocol.decode(line)

                if message is not None:
                    self.inbox.put(message)
        except OSError:
            pass

        self.inbox.put({"type": "DISCONNECTED"})

    def send(self, message, corrupt=False):
        try:
            protocol.send(self.sock, message, corrupt)
        except OSError:
            pass
