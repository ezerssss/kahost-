import json
import zlib

PORT = 5000


def checksum(body):
    return f"{zlib.crc32(body.encode()):08x}"


def encode(message, corrupt=False):
    body = json.dumps(message)
    line = f"{checksum(body)} {body}"

    if corrupt:
        line = line[:-2] + "#" + line[-1]

    return (line + "\n").encode()


def decode(line):
    crc, _, body = line.partition(" ")

    if crc != checksum(body):
        return None

    return json.loads(body)


def send(sock, message, corrupt=False):
    sock.sendall(encode(message, corrupt))


def receive(sock):
    buffer = b""

    while True:
        data = sock.recv(4096)

        if not data:
            return

        buffer += data

        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            yield line.decode(errors="replace")
