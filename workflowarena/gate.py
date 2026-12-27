#!/usr/bin/env python3
"""The only way out of a task's container: a proxy that connects to the model's servers and to nothing else, so that no
agent can reach the web, where this benchmark's answers are public. Every refused host is printed."""
import socket
import socketserver
import threading

ALLOWED = {"api.anthropic.com", "platform.claude.com"}


def pump(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    for s in (a, b):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Gate(socketserver.StreamRequestHandler):
    def handle(self):
        verb, target, *_ = self.rfile.readline().decode("latin1").split() + ["", ""]
        while self.rfile.readline().strip():
            pass
        host, _, port = target.rpartition(":")
        if verb != "CONNECT" or host not in ALLOWED or port != "443":
            print("refused", verb, target[:200], flush=True)
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return
        with socket.create_connection((host, 443), timeout=30) as out:
            out.settimeout(None)
            self.wfile.write(b"HTTP/1.1 200 OK\r\n\r\n")
            threading.Thread(target=pump, args=(out, self.connection), daemon=True).start()
            pump(self.connection, out)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


if __name__ == "__main__":
    Server(("", 8888), Gate).serve_forever()
