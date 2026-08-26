"""
server.py

A small TCP server, built directly on Python's `socket` module (no web
framework), that exposes the same /proc-derived stats as cli.py over the
network. Protocol is deliberately simple: one JSON object per line in,
one JSON object per line out.
"""

import argparse
import json
import socket
import sys

import proc_reader as pr

RECV_BUFFER = 4096


def handle_request(request):
    """Takes a parsed request dict, returns a response dict. Never raises."""
    cmd = request.get("cmd")

    try:
        if cmd == "mem":
            return {"ok": True, "data": pr.get_meminfo()}

        if cmd == "process":
            pid = int(request.get("pid"))
            return {"ok": True, "data": pr.get_process_info(pid)}

        if cmd == "list":
            pids = pr.list_pids()
            processes = []
            for pid in pids:
                try:
                    processes.append(pr.get_status(pid))
                except (pr.ProcessNotFound, PermissionError):
                    continue
            return {"ok": True, "data": processes}

        return {"ok": False, "error": f"unknown command: {cmd!r}"}

    except pr.ProcessNotFound:
        return {"ok": False, "error": "process not found"}
    except PermissionError:
        return {"ok": False, "error": "permission denied (try running with sudo)"}
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": f"bad request: {exc}"}


def handle_client(conn, addr):
    print(f"[+] connection from {addr[0]}:{addr[1]}")
    with conn:
        buffer = b""
        while True:
            chunk = conn.recv(RECV_BUFFER)
            if not chunk:
                break
            buffer += chunk

            # Process complete newline-terminated messages as they arrive.
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line.strip():
                    continue
                try:
                    request = json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    response = {"ok": False, "error": "invalid JSON"}
                else:
                    response = handle_request(request)

                conn.sendall((json.dumps(response) + "\n").encode("utf-8"))
    print(f"[-] connection closed {addr[0]}:{addr[1]}")


def serve(host, port):
    # when restarting the server quickly during development.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server_sock:
        server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_sock.bind((host, port))
        server_sock.listen()
        print(f"proc-inspector server listening on {host}:{port} (Ctrl+C to stop)")

        try:
            while True:
                conn, addr = server_sock.accept()
                handle_client(conn, addr)
        except KeyboardInterrupt:
            print("\nShutting down.")
            sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description="Serve /proc stats over TCP.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
