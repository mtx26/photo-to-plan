# Rebuilding the tool: what was looked at, and what is chosen

Working notes of [#443](https://github.com/mtx26/photo-to-plan/issues/443), on the branch `experiment/refonte` only. Durations were taken on a busy eight-thread laptop processor (Ryzen 3 5400U, load 11 to 14), on a private copy of a real plan (1,047 things, 742 models, 42 photos, 263,685 faces) unless said otherwise: they tell orders of magnitude, not hundredths.

## The version to beat: 0.44.1

Measured with `bench/bench.py` on 29 December 2026, on the private copy, in a container of 3 GB with five processes at low priority, on the server busy with its other services (load 8.66 before the first, 8.28 before the second). One round each: orders of magnitude. No call was refused.

| Seconds as an AI waits | one AI, median | worst | twelve AIs, median | nine in ten | worst |
|---|---|---|---|---|---|
| compare | 7.84 | 8.59 | 9.11 | 12.13 | 14.91 |
| draw | 6.08 | 9.75 | 11.27 | 12.10 | 12.42 |
| make a model | 0.72 | 0.72 | 5.75 | 7.96 | 8.22 |
| holes around a thing | 1.16 | 1.16 | 11.72 | 20.61 | 20.93 |
| start a trial | 0.04 | 0.04 | 0.18 | 6.03 | 6.37 |
| update a trial | 1.90 | 1.90 | 7.37 | 14.96 | 16.14 |
| keep a trial | 1.62 | 1.62 | 12.21 | 16.93 | 20.99 |
| end a trial | 0.22 | 0.22 | 8.81 | 13.03 | 15.79 |
| holes everywhere | 1.52 | 1.52 | 8.46 | 11.38 | 13.14 |
| adjust | 4.79 | | | | |

The whole round took 40 s for one AI and 113 s for twelve at once; most memory 1,085 and 1,326 MB, over minutes only.

## The first part of the new program

`server/` takes in a plan of today, and serves `status`, `beside`, `draw`, `erase` and `trial`, each in any season (`plan`), with a page that shows the plan live. Measured on 29 December 2026 with the same bench, the same private copy and the same limits; the server was busier (load 11 to 13, against 8.3 to 8.7). One round each. No call was refused.

| Seconds as an AI waits, median (worst) | 0.44.1, one AI | new, one AI | 0.44.1, twelve without a pause | new, twelve without a pause | new, twelve that think 5 s between two calls |
|---|---|---|---|---|---|
| compare | 7.84 (8.59) | 0.61 (0.73) | 9.11 (14.91) | 4.70 (7.89) | 1.26 (3.49) |
| draw | 6.08 (9.75) | 0.10 (0.20) | 11.27 (12.42) | 0.50 (4.99) | 0.11 (0.38) |
| update a trial | 1.90 | 0.003 | 7.37 (16.14) | 0.008 (0.011) | 0.002 (0.005) |
| keep a trial | 1.62 | 0.003 | 12.21 (20.99) | 0.008 (0.024) | 0.002 (0.008) |
| end a trial | 0.22 | 0.004 | 8.81 (15.79) | 0.03 (0.14) | 0.004 (0.01) |
| most memory | 1,085 MB | 246 MB | 1,326 MB | 676 MB | 759 MB |

- The new one had less to do: models, holes and adjusting are not there yet, so nothing slowed the rest. To be measured again with them.
- Without a pause, comparing is held by the processor alone: about 0.7 s of it for a call of three photos, more than half in the colours of the materials. AIs at work asked for a call every 30 s or so each.
- The pictures are those of 0.44.1: of 43 at 480 pixels across (39 of the real plan, 4 of the invented one), 32 are the same to the pixel, and 27 pixels of 129,600 differ in the worst.
- Not measured: hours of work, a plan three times bigger, a weak tablet, an old computer.

## All the capabilities

Every tool of 0.44.1 and its page are served. What the AIs ask all the time (`beside`, `draw`, `erase`, `trial`, `holes`, `make_model`) is worked out by the server itself; the rest, by one Python process that the server starts, keeps and asks (`photo_to_plan/bridge.py`), on files that mirror the plan (`FOLDER/work`). What that process changes is taken in as one change, or not at all. What it refuses says why; so does what the server refuses, which is asked of it for the words. The heavy sums of that Python are in Rust too (`quick/`).

Same private copy, bench and limits as above, 29 December 2026, one round each; the third column again on the 30th, three rounds, once the independent reviews were followed:

| Seconds as an AI waits, median (nine in ten) | 0.44.1, twelve without a pause | new, twelve without a pause | new, twelve that think 5 s between two calls |
|---|---|---|---|
| compare | 9.11 (12.13) | 1.99 (worst 3.59) | 0.18 (0.40) |
| draw | 11.27 (12.10) | 1.34 (worst 2.55) | 0.07 (0.11) |
| make a model | 5.75 (7.96) | 1.28 (worst 2.43) | 0.02 (0.04) |
| holes around a thing | 11.72 (20.61) | 2.73 (worst 6.91) | 0.13 (0.30) |
| holes everywhere | 8.46 (11.38) | 4.56 (worst 5.71) | 0.65 (1.06) |
| the whole round, on the 29th | 113 s | 57.6 s | |
| most memory | 1,326 MB | 880 MB | 872 MB |

The load was 5, against 8.3 for 0.44.1, so part of the gain is the machine's. One AI alone, with `--workers=4`: `adjust` 3.6 to 3.7 s (5.4 the first time), `next` 2.6 to 2.7 s, `status` 0.1 to 0.6 s, but 5 to 7 s when it is the first thing asked after a start.

A plan three times as large (`bench/larger.py`: 3,141 things, 2,226 models), twelve AIs that think 5 s between two calls: compare 0.26 s (nine in ten 0.59), draw 0.35 (0.41), make a model 0.15, holes around a thing 0.33 (0.48). Beyond the goals there: holes everywhere, 1.5 s alone but 4.2 (6.9) when the twelve ask at once; `adjust` 5.1 to 5.2 s, 19 the first time; memory, 1.9 to 2.0 GB for 1.5.

The page, same script and same copy on both, in a browser on the server, 30 December 2026:

| Median (least to most) | 0.44.1 | new |
|---|---|---|
| open it | 6.0 s (5.0 to 13.3) | 0.7 s (0.6 to 2.2) |
| show the 3D | 10.4 s (9.1 to 16.7) | 0.8 s (0.7 to 2.4) |
| see what an AI has just drawn, once it has its answer | 2.6 s (1.6 to 4.5) | 1.3 s (1.2 to 1.6) |
| see that a thing was erased, the same | 3.0 s (1.1 to 6.9) | 1.7 s (1.5 to 2.1) |

The first page opened after a start took up to 3.2 s, for a goal of 2. The page is told of a change at once (`/events`) and no longer finds it on its own within a second; what is left is the copy of the plan for the Python process, 0.8 s.

Known differences:

- `draw` no longer tells the problems it finds elsewhere nor what is out of date; `beside` does not count what is left to check.
- The steps told by `status` are not put together when they are alike.
- What was tried apart and not brought back has its steps taken away by `update` and `back`: they tell of another plan.
- `export` writes the plan as it is, or one trial with `--trial=NAME`, without the steps: going back to 0.44.1 loses what could be taken back.
- Images that no step needs any more stay in `FOLDER/photos`.
- A plan of a version that kept no models of its own is not completed when it is taken in: open it and save it once with 0.44.1 before.

## Taking in a plan

`import` takes in the plan, its steps with their numbers, hours and authors, its trials with theirs, and what is shared by all (zones, remarks, things given). Checked on the private copy of 30 December 2026: 5,418 lines, 42 photos, 804 clicks and the 300 steps, each compared with the files of 0.44.1, without a difference; the same for three trials opened with 0.44.1. It takes a minute and a half.

Killed six times in the middle of the work of four callers, the server had all of the 380 changes it had answered for, and answered again after some 3 s. On a full disk changes are refused, what is kept stays whole, and work goes on once there is room.

## Where the time goes today

The problem is small: 42 photos, 804 clicks, 270 marks, 3.3 MB of plan. What is slow is around the sums, not in them.

| | Measured |
|---|---|
| One picture of `beside`, all of it | 221 ms of processor, of which 47 ms in the part then in C (faces 6, colours 40, cover 1.5) |
| Reading, checking, copying and writing the whole plan again for one change | 0.6 to 0.9 s of processor for a model |
| All AIs through one Python process | busy 95 % of the time (0.44.0) |
| Bare ground in `holes` | 0.23 s; the rest of `holes` is what floats, is buried or crosses, and waiting |

## How the AIs use it

15,785 calls of the AIs that draw a real plan, over 14 hours, versions mixed:

- `beside` is 40 % of the calls, and more than half of them follow another `beside`.
- `status` and `models` are 10 % of the calls and 31 % of the text read; `status` is asked with `about` 6 times in 7, for about 6,800 characters each time.
- The descriptions of the tools take 78,000 characters.
- Refusals are few (1.6 to 3.5 % for the tools that draw), but 8 % for `look`, mostly a place that something drawn hides, and 10 % for `make_material`.

So the aim is not only quick answers: fewer calls for the same result, less text, fewer refusals. The tools may change where that is gained, and keep their names where they are right.

## Chosen

**One program in Rust that holds the plan in memory**, with threads that share it, instead of processes that send it to one another.

- A change makes a new version of the plan that shares all that did not change. Who reads keeps the version it began with, so nobody waits for anybody; a trial is one more version, not a copy.
- Rust, because the sums need threads that share memory safely and one file to install. Not because its sums are quicker than C: they are equal (an earlier trial, same bytes, same time).

| Part | Choice | Measured in a trial program |
|---|---|---|
| Picture from a photo's place | Own rasteriser, faces first, colours after for what is seen | depth and thing of 1000 x 750: 31 ms on one thread; 12 at once in 180 ms on four. Colours not included |
| Placing the photos | Own least squares, marks eliminated first (Schur). In the end the adjustment of today was kept, its sums in Rust: same results to the bit, and quick enough | invented case of the same size: 55 ms; each photo and support left out: 0.8 s on four threads |
| Bare ground | Exact outlines ([i_overlay](https://github.com/iShape-Rust/iOverlay)) instead of a painted grid | 19 to 23 ms; same area as today within 0.5 % on two plans with grounds taken out, nothing found where there is nothing |
| What floats, what crosses | Same rules as `holes.py`, on threads that share the plan | whole plan, nothing kept from before, four threads: 0.36 s and 0.09 s, on the 3D of an earlier copy (783 things, 31,346 pieces). What is found was not compared with the current version yet |
| Keeping | [SQLite](https://www.sqlite.org/wal.html), one line for each thing, one for each change, on the disk before the answer | 0.6 ms a change, 5.6 at worst; the whole file written again: 14 ms |
| Pictures | [zune-jpeg](https://docs.rs/zune-jpeg), [jpeg-encoder](https://docs.rs/jpeg-encoder) | photo of 1440 x 1920 read in 28 ms, once; 1000 x 750 written in 11 ms |
| A trial | A shared version | 0.01 ms |

## Left out, and why

| | Why |
|---|---|
| Embree | 0.3 to 0.5 s a picture without colours through Python (measured before, other views); faces drawn directly are enough, without a C++ library |
| lavapipe, SwiftShader (a graphics card played by the processor) | Not measured. The colours would have to be written a fourth time, and pixels would depend on the driver installed |
| COLMAP, GLOMAP | They find matches between photos by themselves. Here places are told by clicks, and matches found by a program made a real plan worse (see design.md). Not tried again |
| VGGT, MapAnything, Depth Anything 3 | Large networks made for graphics cards, that guess what is not seen: the tool only measures. Not tried |
| Ceres, apex-solver | The sums are small and need the effect of each click left out, which a general solver does not give; a library of C++ or many crates for 300 lines |
| gltfpack, fewer faces | Measured before: windows, conifers and fences are spoilt |
| three.js | The page needs little of it, and WebGL 2, which an old computer has not |
| Python without its lock | Measured before: no gain on two adjustments |

## Not known yet

- 24 hours of work, the goal: stopped after 10, on 30 December 2026. In those, ten AIs that call every 30 s each, on the private copy, 11,858 calls and none refused: the memory rose from 0.9 GB to 1.14 in three hours, then stayed between 1.12 and 1.18; the database, 12 MB. For the first six hours `beside` took 0.16 to 0.18 s and `draw` 0.07 to 0.08 (medians of an hour). After that they rose, to 0.8 and 0.24 in the tenth, coming back at times to 0.2 and 0.1. The server had by then much else to do, before this test that had the lowest priority: the likely cause, not a proven one.
- An old computer without WebGL 2, and a weak tablet: nothing measured on the real ones.
