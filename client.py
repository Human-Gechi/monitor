import argparse
import json
import socket


def query(host, port, request, timeout=5.0):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect((host, port))
        sock.sendall((json.dumps(request) + "\n").encode("utf-8"))

        buffer = b""
        while b"\n" not in buffer:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buffer += chunk

    line = buffer.split(b"\n", 1)[0]
    return json.loads(line.decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Query a running proc-inspector server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--cmd", required=True, choices=["mem", "list", "process"])
    parser.add_argument("--pid", type=int, help="required when --cmd process")
    args = parser.parse_args()

    request = {"cmd": args.cmd}
    if args.cmd == "process":
        if args.pid is None:
            parser.error("--pid is required when --cmd process")
        request["pid"] = args.pid

    response = query(args.host, args.port, request)
    print(json.dumps(response, indent=2))


if __name__ == "__main__":
    main()
