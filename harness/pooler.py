"""A tiny transaction-mode pooler, like PgBouncer's pool_mode=transaction: each transaction may use another server connection."""
import socket, struct, threading


def read(s, n):
    out = b""
    while len(out) < n:
        chunk = s.recv(n - len(out))
        if not chunk:
            raise EOFError
        out += chunk
    return out


def message(s):
    kind = read(s, 1)
    return kind, read(s, struct.unpack("!I", read(s, 4))[0] - 4)


def pack(kind, body):
    return kind + struct.pack("!I", len(body) + 4) + body


class Pool:
    def __init__(self, port, user, db, newest_first):
        self.newest_first, self.free, self.changed, self.params = newest_first, [], threading.Condition(), []
        for i in range(3):
            s = socket.create_connection(("127.0.0.1", port))
            s.sendall(pack(b"", struct.pack("!I", 196608) + ("user\0%s\0database\0%s\0client_encoding\0UTF8\0\0" % (user, db)).encode()))
            kind = b""
            while kind != b"Z":
                kind, body = message(s)
                assert kind != b"E", body
                if kind == b"S" and i == 0:
                    self.params.append(body)
            self.free.append(s)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            threading.Thread(target=self.serve, args=(self.listener.accept()[0],), daemon=True).start()

    def take(self):
        with self.changed:
            while not self.free:
                self.changed.wait()
            return self.free.pop(-1 if self.newest_first else 0)

    def give(self, s):
        with self.changed:
            self.free.append(s)
            self.changed.notify()

    def serve(self, client):
        server = None
        try:
            while struct.unpack("!I", read(client, struct.unpack("!I", read(client, 4))[0] - 4)[:4])[0] in (80877103, 80877104):
                client.sendall(b"N")  # no TLS
            hello = pack(b"R", struct.pack("!I", 0)) + b"".join(pack(b"S", p) for p in self.params)
            client.sendall(hello + pack(b"K", struct.pack("!II", 1, 1)) + pack(b"Z", b"I"))
            while True:
                kind, body = message(client)
                if kind == b"X":
                    break
                server = server or self.take()
                server.sendall(pack(kind, body))
                while kind in (b"Q", b"S"):
                    back, body = message(server)
                    client.sendall(pack(back, body))
                    if back == b"Z":
                        if body == b"I":
                            self.give(server)
                            server = None
                        break
        except (EOFError, OSError):
            pass
        finally:
            if server:
                server.sendall(pack(b"Q", b"ROLLBACK\0"))
                while message(server)[0] != b"Z":
                    pass
                self.give(server)
            client.close()
