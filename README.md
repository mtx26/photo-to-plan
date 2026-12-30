# photo-to-plan

Draws an exact plan of a place outdoors from ordinary photos: a garden, a yard, a car park, the ground around a building. You click the same things in several photos; it works out where each photo was taken and where each thing stands, and says how far off each one may be.

An AI can do the work with the same tools, while you watch it live on the page.

![The plan in 3D on an invented place, with the objects an AI made for it](docs/editor.png)

- **Each photo is set right first**: the bend of its lens is measured and taken off. Phones, wide cameras, panoramas and fisheyes can be mixed.
- **It grows from what is certain**: official outlines (GeoJSON), an aerial image with its world file, a survey of the heights (ESRI ASCII), known sizes. Sloping ground is taken into account.
- **It names its mistakes**: a click, a photo or a support that disagrees with the others is told, and a place that cannot be known is left empty.
- **The same plan in 3D**, drawn like the plan: heights are read in the photos already placed, and one that is not known says so. Seen on the page, or exported (GLB).
- **It says what to do next**: the clicks to look at again, and the photos to take.
- **Everything stays on your machine.** No account, no outside service. If an AI does the work, its provider receives the pictures it looks at.

**Status: early.** The logic is tested on invented grounds; a plan of a real place still has to be checked against a few things measured on site.

## Install

Python 3.11 or later:

```sh
pip install "photo-to-plan[photos] @ git+https://github.com/mtx26/photo-to-plan@v0.45.0"
photo-to-plan edit my-place.json       # then open http://127.0.0.1:8377
```

That is all it takes for one person and an AI or two. For a large plan with several AIs at work, or a plan kept on a Linux server and seen from another computer, the Docker image holds the plan in memory and in a database, and answers much sooner ([measures](docs/rebuild.md#all-the-capabilities)). It takes in a site file, once, then serves it; the folder must be writable by the user given:

```sh
python -c "import secrets; print(secrets.token_urlsafe(32))" > token
plan() { docker run --rm --network host --user "$(id -u):$(id -g)" -v "$PWD:/data" ghcr.io/mtx26/photo-to-plan:0.45.0 "$@"; }
plan import /data/my-place.json /data/my-place
plan serve /data/my-place --token=/data/token --edit=127.0.0.1:8377
```

Set the plan right at `http://127.0.0.1:8377`, on that machine only. The page to look at, and the tools at `/mcp` for who has the token, are at `--listen` (`127.0.0.1:8400`; `0.0.0.0:8400` opens them to the network, in plain HTTP). `plan export /data/my-place /data/my-place.json` gives the site file back; the image without anything tells its other options.

Until 0.44.1 the image ran `edit`: its plans are taken in by `import`, with their steps and trials, and are left as they were.

To look around first, open a copy of the invented example, [`examples/site.json`](examples/site.json).

## Draw a plan

First, what to do with what you have:

| You have | What it gives | On the page | For an AI |
|---|---|---|---|
| Photos taken on foot, from different places, that overlap | The marks, once each shows at least three things that are placed | Add them, together | `add_photos` with the files or their folder |
| An aerial image with its world file | The scale, the direction, a first place for the marks on the ground | Add both files together | `base`, `aerial` |
| An aerial image or a drawn plan without one | The same, once two known points or a distance are clicked in it | Add it, as seen from above | `add_photos`, `from_above` |
| Official outlines (GeoJSON), a survey of the heights (ESRI ASCII) | Corners that hold everything else; the slope | Add the file | `base`, `outlines`, `heights` |
| Nothing but the photos | The scale, from a flat thing of known size seen in one: a slab, a pallet | Give its corners their places: 0, 0, then its width, 0... | `known`, with the same places |

Then, always in this order; the page and the tools say which step is missing:

1. **The lens.** Each photo is set right when it is added. When too few straight things settle its lens, show it one to three long ones. Do it before clicking: what is clicked in a bent photo is read wrong.
2. **The place.** Name things that several photos show (a post, the corner of a slab), a *mark*, and click each in every photo that shows it. Give the sizes you know. Then adjust all the photos together, look at what it doubts, and accept the result.
3. **The drawing.** Draw over the photos; what stands on a mark takes its place. An object (bench, barbecue, statue...) that an AI has modelled from the photos is drawn as what it is: `thing` on the page, `models` and `draw` for an AI. Export the plan as SVG, or read the site file: it is plain JSON.
4. **The heights**, for the plan in 3D: an AI reads them with `heights` and `raise`; the page shows them on its 3D screen, and the objects made from the photos as cards, each with its picture, under "More". `photo-to-plan glb my-place.json plan.glb` writes the 3D for another program.
5. **Walking and cameras** are optional: where a person can walk, and what fixed cameras see. The cameras can come from [Frigate](https://frigate.video) (`--frigate=http://frigate:5000`): the best image of each is then looked for first, with nobody on it and as little in front as can be. One whose image is placed like a photo takes its position, direction, height and focal length from it, with how far each may be off.

`photo-to-plan check my-place.json` says what is wrong with a plan. `photo-to-plan export my-place.json plan.json` writes the plan alone, for a program that reads it such as [footprint-map](https://github.com/mtx26/footprint-map). The rules and the file are described in the [design](docs/design.md).

## Let an AI do it

The editor speaks the [Model Context Protocol](https://modelcontextprotocol.io) at `http://127.0.0.1:8377/mcp`. With Claude Code, for example:

```sh
claude mcp add --transport http photo-to-plan http://127.0.0.1:8377/mcp
```

Give it your photos and what you know for certain, and keep the page open: choose an AI to follow, and what it does fills the screen: each photo before and after it is set right, what is looked at and clicked beside the place it was taken from, the photo beside the 3D, the plan as it changes. Leave it with one button to look around by yourself. On a computer, "Edit by hand", under "More", gives you the tools. Several AIs can share the plan, each in a zone of its own (`zones`), and try things in a copy that you see beside the plan (`trial`).

To follow the work without a hand on it, on a phone for example, `photo-to-plan follow my-place-work` serves a page to look at only, at `http://127.0.0.1:8379`: the very pictures the AI gets, what it clicks, places, corrects and gives up, live or gone back to. See [following the work](docs/design.md#following-the-work).

For an AI on another machine, open a second address that gives the tools only, to a caller that holds a token, on the files of one folder:

```sh
python -c "import secrets; print(secrets.token_urlsafe(32))" > token
photo-to-plan edit my-place.json --mcp=0.0.0.0:8378 --token=token --files=./photos
```

It speaks plain HTTP: put it behind something that encrypts. See [tools for an AI](docs/design.md#tools-for-an-ai-shown-live).

## Make a video of the work

Record while you or an AI work in an open editor; it only reads, and can be started at any time:

```sh
photo-to-plan record my-place-film                  # Ctrl+C to stop
photo-to-plan replay my-place-film                  # shown again at http://127.0.0.1:8377
photo-to-plan film my-place-film my-place.mp4       # 90 seconds at most, upright for a phone
```

The film is drawn again from what was done, without the idle time: the photos looked at, the clicks, the marks and their margin, the plan. `film` needs Chromium or Chrome, and ffmpeg. A recording holds your photos and your plan: keep it as private as they are. See [recording and film](docs/design.md#recording-and-film).

## Tests

```sh
pip install "pillow>=10.1"
cargo build --release --manifest-path quick/Cargo.toml && cp quick/target/release/libquick.so photo_to_plan/_quick.so   # optional: pictures, adjustments and 3D sooner
python -m unittest                      # or, on several cores: pip install pytest-xdist && python -m pytest -n auto
```

[MIT](LICENSE)
