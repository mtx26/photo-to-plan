# Rebuilding the tool: what was looked at, and what is chosen

Working notes of [#443](https://github.com/mtx26/photo-to-plan/issues/443), on the branch `experiment/refonte` only. Durations were taken on a busy eight-thread laptop processor (Ryzen 3 5400U, load 11 to 14), on a private copy of a real plan (1,047 things, 742 models, 42 photos, 263,685 faces) unless said otherwise: they tell orders of magnitude, not hundredths.

## Where the time goes today

The problem is small: 42 photos, 804 clicks, 270 marks, 3.3 MB of plan. What is slow is around the sums, not in them.

| | Measured |
|---|---|
| One picture of `beside`, all of it | 221 ms of processor, of which 47 ms in C (faces 6, colours 40, cover 1.5) |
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
| Placing the photos | Own least squares, marks eliminated first (Schur) | invented case of the same size: 55 ms; each photo and support left out: 0.8 s on four threads |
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

- What the colours of materials cost at 1000 x 750 in the new program (40 ms at 480 pixels across on one thread, in C).
- What floats or crosses: that the same things are found as today. What is buried: not tried.
- The real plan placed by the new adjustment, to the same accuracy: the trial above is invented.
- An old computer without WebGL 2, and a weak tablet: nothing measured on the real ones.
