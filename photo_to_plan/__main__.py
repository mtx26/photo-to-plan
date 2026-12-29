"""photo-to-plan

  python -m photo_to_plan edit SITE.json [PORT] [--frigate=URL] [--workers=N] [--mcp=HOST:PORT --token=FILE --files=FOLDER [--within=SECONDS] [--calls=N] [--mcp-cameras]]
                                                  opens the editor on this machine (default port 8377); with the address
                                                  of Frigate, it takes the cameras and their images from it;
                                                  N processes share a long calculation (one a core, four at most);
                                                  --mcp gives the tools of an AI, and nothing else, to a caller on
                                                  another machine that holds the token of a FILE (one --token for each
                                                  caller); it reads only the files of FOLDER; a calculation longer than
                                                  SECONDS (50) goes on, and its answer is given at the next call;
                                                  N tools work at the same time (8), the next ones wait;
                                                  it sees no image of the cameras of Frigate, but those taken as
                                                  photos, unless --mcp-cameras is said
  python -m photo_to_plan check SITE.json         says what is wrong with a plan
  python -m photo_to_plan export SITE.json OUT.json
                                                  writes the plan for a program that reads it, such as footprint-map:
                                                  checked, without what only serves here; names the cameras not fitted
  python -m photo_to_plan glb SITE.json OUT.glb   writes the plan in 3D (glTF binary), with the heights read in its photos
  python -m photo_to_plan record FOLDER [--from=URL]
                                                  keeps in FOLDER what is done in an open editor (default
                                                  http://127.0.0.1:8377), until Ctrl+C; it only reads
  python -m photo_to_plan follow FOLDER [PORT] [--from=URL | --stopped] [--cameras]
                                                  the same, and shows it on a page made to look at only (default port
                                                  8379), a phone too: what the AI looks at, clicks, places, moves and
                                                  gives up, live or gone back to; --stopped: a recording, without an editor;
                                                  --cameras: the images of the linked cameras it looks at too
  python -m photo_to_plan replay FOLDER [PORT] [--seconds=90] [--speed=1.5]
                                                  shows a recording again on this machine, without the idle time
  python -m photo_to_plan film FOLDER VIDEO.mp4 [--seconds=90] [--speed=1.5] [--size=1080x1920] [--fps=25] [--chromium=PATH] [--ffmpeg=PATH]
                                                  writes it to a video, with Chromium or Chrome, and ffmpeg
"""
import contextlib
import os
import signal
import sys
import threading
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from . import follow, model, solid
from . import site as sitefile
from .editor import remote, server
from .ai import solid_ai
from .film import Recorder, Recording, film, player
from .ground import Ground


def main(argv):
    if len(argv) >= 2 and argv[0] == "edit":
        frigate = [a[10:] for a in argv if a.startswith("--frigate=")]
        more = {k: [a[len(k) + 3:] for a in argv if a.startswith(f"--{k}=")] for k in ("mcp", "token", "files", "within", "workers", "calls")}
        cameras = "--mcp-cameras" in argv
        argv = [a for a in argv if not a.startswith("--")]
        s = server(argv[1], int(argv[2]) if len(argv) > 2 else 8377, frigate[0] if frigate else None, int(more["workers"][0]) if more["workers"] else min(4, os.cpu_count() or 1))
        if more["mcp"]:
            host, _, port = more["mcp"][0].rpartition(":")
            r = remote(s, host or "127.0.0.1", int(port), [Path(p).read_text(encoding="utf-8").strip() for p in more["token"]], *more["files"][:1] or [None], *map(float, more["within"][:1]), cameras=cameras, **{"calls": int(n) for n in more["calls"][:1]})
            threading.Thread(target=r.serve_forever, daemon=True).start()
        print(f"Editor: http://127.0.0.1:{s.server_port}  (Ctrl+C to stop)\nTools for an AI (MCP): http://127.0.0.1:{s.server_port}/mcp")
        threading.Thread(target=ready, args=(f"http://127.0.0.1:{s.server_port}/api/solid.glb",), daemon=True).start()
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=leave, args=(s.RequestHandlerClass,)).start())
        s.serve_forever()
        return 0
    if len(argv) == 2 and argv[0] == "check":
        site = sitefile.load(argv[1])
        problems = Ground(site, heights=solid_ai.heights(SimpleNamespace(path_of_site=argv[1], workers=1))).problems
        for name in sitefile.unknown(site):
            print(f"setting {name}: not used here")
        print("\n".join(p["en"] for p in problems) or "nothing wrong")
        return bool(problems)
    if len(argv) == 3 and argv[0] == "export":
        site = sitefile.export(sitefile.load(argv[1]))
        sitefile.save(argv[2], site)
        for c in site["cameras"]:
            if not sitefile.fitted(c):
                print(f"{c['name']}: not fitted, no use to follow people")
        print(f"{argv[2]}: written")
        return 0
    if len(argv) == 3 and argv[0] == "glb":
        S = solid.scene(argv[1])
        sitefile.write(argv[2], model.glb(S))
        for t in S.things:
            if t["state"] == "missing":
                print(f"{t['name']} {t['part']}".strip() + ": height unknown, only its outline is drawn")
        print(f"{argv[2]}: written")
        return 0
    told = dict(a[2:].split("=", 1) for a in argv if a.startswith("--") and "=" in a)
    options, argv = [a for a in argv if a.startswith("--")], [a for a in argv if not a.startswith("--")]
    if len(argv) == 2 and argv[0] == "record":
        print("Recording, Ctrl+C to stop", flush=True)
        Recorder(argv[1], told.get("from", "http://127.0.0.1:8377")).run()
    if len(argv) in (2, 3) and argv[0] == "follow":
        s = follow.server(argv[1], None if "--stopped" in options else told.get("from", "http://127.0.0.1:8377"), int(argv[2]) if len(argv) > 2 else 8379, "--cameras" in options)
        print(f"Follow: http://127.0.0.1:{s.server_port}  (Ctrl+C to stop)", flush=True)
        s.serve_forever()
    if len(argv) in (2, 3) and argv[0] == "replay" or len(argv) == 3 and argv[0] == "film":
        r = Recording(argv[1], float(told.get("seconds", 90)), float(told.get("speed", 1.5)))
        if argv[0] == "film":
            size = tuple(map(int, told.get("size", "1080x1920").split("x", 1)))
            print(f"{argv[2]}: {film(r, argv[2], size, int(told.get('fps', 25)), told.get('chromium'), told.get('ffmpeg', 'ffmpeg')):.0f} s")
            return 0
        s = player(r, int(argv[2]) if len(argv) > 2 else 8377)
        print(f"Replay: http://127.0.0.1:{s.server_port}  (reload to see it again, Ctrl+C to stop)")
        s.serve_forever()
    print(__doc__)
    return 2


def leave(h, stop=os._exit):
    """Asked to stop, by a container for example: what is being written is finished first, nothing else is waited for."""
    with contextlib.ExitStack() as held:
        for lock in (h.lock, *(t["state"]["lock"] for t in list(h.trials.values()))):
            held.enter_context(lock)
        stop(0)


def ready(url):
    """Asks for the 3D once, so that the first who opens it does not wait for it."""
    with contextlib.suppress(OSError):  # nothing to draw yet
        urllib.request.urlopen(url).close()


def cli():
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(0)
    except (OSError, ValueError) as e:  # a file that is not there, a port in use, an option that is not a number
        sys.exit(str(e))


if __name__ == "__main__":
    cli()
