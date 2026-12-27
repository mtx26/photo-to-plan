"""photo-to-plan

  python -m photo_to_plan edit SITE.json [PORT] [--frigate=URL] [--mcp=HOST:PORT --token=FILE --files=FOLDER [--within=SECONDS]]
                                                  opens the editor on this machine (default port 8377); with the address
                                                  of Frigate, it takes the cameras and their images from it;
                                                  --mcp gives the tools of an AI, and nothing else, to a caller on
                                                  another machine that holds the token of a FILE (one --token for each
                                                  caller); it reads only the files of FOLDER; a calculation longer than
                                                  SECONDS (60) goes on, and its answer is given at the next call
  python -m photo_to_plan check SITE.json         says what is wrong with a plan
"""
import sys
import threading
from pathlib import Path

from . import site as sitefile
from .editor import remote, server
from .ground import Ground


def main(argv):
    if len(argv) >= 2 and argv[0] == "edit":
        frigate = [a[10:] for a in argv if a.startswith("--frigate=")]
        more = {k: [a[len(k) + 3:] for a in argv if a.startswith(f"--{k}=")] for k in ("mcp", "token", "files", "within")}
        argv = [a for a in argv if not a.startswith("--")]
        s = server(argv[1], int(argv[2]) if len(argv) > 2 else 8377, frigate[0] if frigate else None)
        if more["mcp"]:
            host, _, port = more["mcp"][0].rpartition(":")
            r = remote(s, host or "127.0.0.1", int(port), [Path(p).read_text(encoding="utf-8").strip() for p in more["token"]], *more["files"][:1] or [None], *map(float, more["within"][:1]))
            threading.Thread(target=r.serve_forever, daemon=True).start()
        print(f"Editor: http://127.0.0.1:{s.server_port}  (Ctrl+C to stop)\nTools for an AI (MCP): http://127.0.0.1:{s.server_port}/mcp")
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if len(argv) == 2 and argv[0] == "check":
        site = sitefile.load(argv[1])
        problems = Ground(site).problems
        for name in sitefile.unknown(site):
            print(f"setting {name}: not used here")
        print("\n".join(p["en"] for p in problems) or "nothing wrong")
        return bool(problems)
    print(__doc__)
    return 2


def cli():
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    cli()
