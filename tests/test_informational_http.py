import socketserver
import threading

import pytest

from entity_matching.annotation.model_provider import ProviderError, _http_json


@pytest.mark.parametrize("statuses", [(102,), (100, 102, 103), (102, 102, 102)])
def test_informational_responses_do_not_resend_post_or_lose_final_json(statuses):
    calls = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            request = self.rfile.readline()
            headers = {}
            while True:
                line = self.rfile.readline()
                if line in (b"\r\n", b""):
                    break
                name, value = line.decode().split(":", 1)
                headers[name.lower()] = value.strip()
            self.rfile.read(int(headers.get("content-length", 0)))
            calls.append(request)
            for code in statuses:
                self.wfile.write(
                    f"HTTP/1.1 {code} Processing\r\nX-Fabricated: test\r\n\r\n".encode()
                )
                self.wfile.flush()
            self.wfile.write(
                b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 11\r\nConnection: close\r\n\r\n{"ok":true}'
            )

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            assert _http_json(
                f"http://127.0.0.1:{server.server_address[1]}/fake", {"fabricated": True}, 3
            ) == {"ok": True}
        finally:
            server.shutdown()
            worker.join()
    assert len(calls) == 1


def test_protocol_switch_does_not_become_model_json():
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.rfile.readline()
            while self.rfile.readline() != b"\r\n":
                pass
            self.wfile.write(b"HTTP/1.1 101 Switching Protocols\r\n\r\n")

    with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with pytest.raises(ProviderError):
                _http_json(f"http://127.0.0.1:{server.server_address[1]}/fake", {}, 2)
        finally:
            server.shutdown()
            worker.join()
