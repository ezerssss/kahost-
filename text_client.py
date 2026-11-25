import json
import socket
import sys
import threading

from protocol import PORT, decode, receive, send


def print_messages(sock):
    for line in receive(sock):
        print("<", decode(line) or f"bad CRC: {line}")

    print("Server closed the connection")


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "localhost"
    sock = socket.create_connection((host, PORT))
    threading.Thread(target=print_messages, args=(sock,), daemon=True).start()

    print(f"Connected to {host}:{PORT}. Type one JSON message per line.")
    print('Start a line with "!" to send it with a broken CRC.')

    for line in sys.stdin:
        corrupt = line.startswith("!")

        try:
            message = json.loads(line.lstrip("!"))
        except ValueError:
            print("Not valid JSON")
            continue

        send(sock, message, corrupt)


if __name__ == "__main__":
    main()
