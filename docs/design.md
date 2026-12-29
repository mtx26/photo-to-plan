# Design

From photos to an exact plan of a place outdoors: what is drawn, how the photos hold it, and the tools an AI uses for it. Start with the [README](../README.md).

- [Site file](#site-file): what a plan is
- [Walking model](#from-the-plan-to-the-walking-model): where a person can walk on it
- [Editor](#site-editor): the page
- [Photos](#photos-laid-on-the-plan), [set right](#each-photo-set-right-first), then [adjusted together](#all-photos-adjusted-together)
- [The best image of a fixed camera](#the-best-image-of-a-fixed-camera), first when one is linked
- [A fixed camera placed from its image](#a-fixed-camera-placed-from-its-image), [the plan for another program](#the-plan-for-another-program)
- [Tools for an AI](#tools-for-an-ai-shown-live)
- [Recording and film](#recording-and-film)
- [Following the work](#following-the-work)
- [How it is checked](#how-it-is-checked)

### Site file

One file describes a site, and it is the only one a person changes: the plan, drawn as the site is. Nothing about a site is in the code. The walking model is never saved: the program and the editor compute it from the plan with the same function (`walk.model`), so a correction stays on the element it corrects.

| Part | Content |
|---|---|
| `extent`, `background` | Size of the site in metres; `background` is where an image used to sit, read in older files and no longer used (see [photos](#photos-laid-on-the-plan)) |
| `settings` | Any setting that differs from its default (`site.SETTINGS`) |
| `elements` | What is drawn: what it does to someone walking (`does`), how it looks (`look`, and `colour`, as `#2f3b2c`, when that material has another one there), what it is (`thing`), its shape, its corrections (`fix`), and for an enclosed space `home` (a building people live in, for a program that follows people), and `roof`: how it is drawn |
| `openings` | Doors and gates: a point and a width; each sets itself on the closest line |
| `spaces` | A named point in each outdoor space (street, garden): the ground is split from them |
| `cameras` | Position, direction, tilt, focal length, height, image size, range, the points clicked to fit them, `lens` (`cylinder` for a camera that draws its image on a cylinder), `along` (pixels clicked on something that lies along a line of the plan, with that line), `distortion` and the `lines` clicked along straight things to measure it (how much a wide lens bends the image towards its edges: 0 for none, negative for the usual barrel), `centre` (the pixel behind the middle of the lens, only for an image cropped to one side), and `frigate`: the name of the camera in Frigate when it is not the identifier |

A shape is a list of points, or a rectangle or an ellipse given by its centre, length, width and angle. Identifiers are unique in the whole file. Unknown keys are refused.

### From the plan to the walking model

An element is chosen by what it does; its look never changes the walk (`site.LOOKS`: building, wood, wire mesh, leaves, grass, gravel, gravel_dark, paving, water, earth, asphalt, concrete, setts, stone, steps (round stepping stones, left then right, on whatever is under them), logs, crops, metal, glass, tarp, invisible). Not sure of a material: take the general one, `paving` for a hard ground, `wood` or `building` for what stands. An area nobody crosses, or to go around, can also say what it is (`thing`), for the drawing alone.

| `does` | Becomes | Hides the view of a camera |
|---|---|---|
| `enclosed`: enclosed space | A closed outline, and a place noted as indoors: only the way in and out is recorded | Yes |
| `line`: line nobody crosses | The same line | Yes |
| `closed`: area nobody crosses | Closed, widened by half the width of a person | Yes |
| `go_around`: area to go around | Stepped over when narrower than a stride (`stride_m`, 0.8 m), closed otherwise | No |
| `covered`: covered area | Walkable; only the posts at its corners stop | No |
| `ground` | Nothing: it is drawn only | No |
| `movable`: movable area | Nothing: what stands there comes and goes | No |

- **Narrow** is the width of the largest circle that fits in the shape, so a long curved band is measured across, not along.
- **Where areas overlap, the most closed wins**: a ground drawn over a wide bed does not open it.
- **An opening** opens the closest line or outline within `opening_reach_m` and takes its angle. It never opens an area.
- **What a camera sees is a person, not the ground.** A cell counts as seen when a head there shows over what stands in between: behind a crate the person is seen, feet hidden; behind a wall, not at all.
- **A camera is fitted on two things.** The points clicked on its image and on the plan hold its direction. The people it saw hold its tilt, height and focal length, which a few points on the ground cannot tell apart: near or far, a person must come out about `person_height_m` tall. A wide lens also bends the image towards its edges: straight things clicked in the image give that bend (`distortion`). With six points or more, the fit finds the bend with the rest, on the points and on those straight things together; the straight things weigh the most, because they show the lens alone, where the points also carry what is wrong in the plan. The bend divides the distance to the centre of the image (the division model), which holds to the edges of a wide lens. With six points or more, the points command over the first guess: the plan must lie on the image where someone clicked. The people keep their say: a fit that makes them three metres tall has followed a wrong point of the plan. With eight or more, the fit also moves the camera on the plan, held softly within `camera_move_m` (0.5 m) of where it was put: a camera drawn half a metre off sends the far end of its image to one side, which no direction, tilt or lens makes up for. The plan itself is never bent. A camera may also be held by lines of the plan (`along`): a pixel clicked at the foot of a wall or of a fence must fall on the line of that wall or fence, though nobody knows where along it. Walls and fences are long and sure, where known points are few. Many wide cameras straighten their own lens and give an image drawn on a cylinder: upright things stay straight, level ones bow, which no bend round the centre describes. `lens: "cylinder"` on a camera says so; the radius of the cylinder is its focal length, which the straight things then hold.
- **A camera drawn on the wall that carries it** (no farther than `camera_reach_m`) is set on it and looks from `camera_clearance_m` in front of it, on the side it looks at: a real camera stands out of its wall and sees along it. Whether feet are hidden is judged on the line of sight from where it is drawn, the place its image was fitted from: that line is moved out only where it is still in the wall. Close to a fence, those few decimetres would hide feet the image shows.
- **The ground is a grid over the whole `extent`**: about 2 s and 140 MB for a square of 100 m, 10 s and 430 MB for 200 m. Give the extent of what is drawn, no more.
- **Corrections**, kept in `fix` on the element: `walk` (`closed`, `step_over` or `free`) and `see_through` (true or false). An opening can be given its `angle_deg`. Without them everything is automatic.
- **Something that is not on the drawing** (a step, a ditch) is an element whose look is `invisible`.
- **Reported**, in English and French: an opening with no line close to it or, once spaces are named, that does not join two of them, spaces open to each other through a gap, a space with nowhere to stand, a camera that sees nothing.

```mermaid
flowchart LR
    F[(site.json<br>the drawn plan)] --> W[walk.model<br>what each element becomes, and why]
    W --> G[Ground<br>grid, places, views, ways]
    G --> E[Any program<br>that reads the plan]
    G --> S[Editor, Plan screen:<br>the result, to check and correct]
    S -- corrections on the elements --> F
```

## Site editor

A local tool to draw a site and calibrate its cameras, whose product is the site file. Five screens, in the order of the work:

| Screen | What the person does | What the editor does |
|---|---|---|
| 1 Photos | Chooses first an image of each linked camera ([below](#the-best-image-of-a-fixed-camera)); adds aerial photos, a drawn plan, photos taken on foot; clicks in each what holds it (below) | Lays them flat under the drawing, with the gap of each clicked point and the one that does not agree; lays the image of a fitted camera too; shows, hides or fades each |
| 2 Plan | Draws the site as it is, over the photos: enclosed spaces, lines, areas, grounds; puts the openings and names the outdoor spaces | Draws a readable plan; snaps points to existing ones; exports the plan as SVG |
| 3 Walking | Looks at what the plan became; clicks an element to see why; corrects it if needed; tries a way between two points | Shows where a person can walk, what is stepped over, the openings and what each camera sees, as the program computes them; lists the corrections and what is wrong |
| 4 Cameras | Places each camera Frigate knows, takes one of its images from Frigate (the latest, or one of a moment when nothing is in the way), clicks straight things in the image, then the same ground points on the image and on the plan | Measures the bend of the lens from the straight things, fits the camera, shows the error of each point in metres and the ground it sees, and draws the plan over the image as the camera should see it: fitted right, the lines of the plan lie on the things of the image |
| 5 3D | Turns the plan in 3D, clicks a thing to know its height | Draws it in the colours of the plan ([below](#the-plan-in-3d)); seen from above, it is the plan itself; lists the heights that are not known or to be confirmed |

The magnifier over an image shows what was clicked and drawn there too, see-through. Holding Shift over an image or the plan slows the mouse down five times: a cross takes the place of the pointer, and clicks, drags and the wheel act where the cross is.

On a touch screen, two fingers zoom and move the plan or the large image. One finger over an image shows the magnifier, and the click is made where it is lifted; a point put on the plan too. A second finger cancels what the first one was doing.

Every change can be undone. Save writes the site file, one element per line, and refuses one the program could not read.

### Photos laid on the plan

A plan is built from photo to photo: a photo is laid on what is already drawn, what it adds is drawn over it, and that holds the next one.

```mermaid
flowchart LR
  A[Photo] --> B[Straight and upright things:<br>bend of the lens, tilt]
  B --> C[Same points in the photo<br>and on the plan]
  C --> D[Photo laid flat,<br>gap of each point]
  D --> E[Draw over it]
  E -->|new points| C
```

- **A photo taken on foot is one more camera**, whose place is not known either (`photos.locate`). It is found by least squares from many first guesses around the points, so none has to be given. Four kinds of clicks hold it: points on the ground known on the plan (three at least, better four or more, near and far); straight things, three points or more each, one at each end and the others between, for the bend of the lens; upright things, clicked the same way, for the bend and the tilt. What is not clicked is held by an ordinary phone at eye height (`photo_height_m`, `photo_focal_share`).
- **A gap is weighed for what it is worth**: a click is known to a share of the photo (`photo_click_share`), the plan to `plan_error_m`; near the camera a decimetre of the plan is many pixels.
- **A point clicked wrong** counts less than the others, and is named: each point is judged by a photo laid without it, against the margin expected there (`photo_doubt_m`, `photo_doubt_times`). On 48 invented photos of 6 and 8 points, none was named wrongly, and 27 of 32 points set 1.2 m off were.
- **A view from above** is only turned, scaled and moved, by two points or more, or by a known distance on an empty plan.
- **It holds for the ground.** A wall, a roof or a tree is spread away from the camera: only its foot is in its place. A photo is laid on the slope of the ground once marks tell its height ([below](#all-photos-adjusted-together)), on level ground until then. A photo fades out where a click is worth `photo_vague_m` along the sight.
- **Laying a photo never changes the plan.** The photos and what was clicked in them are kept in `SITE.photos/` beside the site file, on this computer only; the program never reads them. A photo is drawn again before it is kept, without the place and date a phone writes in it. One taken off the list on the page leaves its image in that folder, so that undo can bring it back; delete it there to be rid of it. The `background` older site files name is still read, and no longer shown: add the image again as a view from above.

### Each photo set right first

A lens bends what is straight. Before anything is clicked in it, a photo is redrawn as an ideal lens would have shown it (`photo_to_plan/lens.py`, needs Pillow), so that straight things are straight in it. The perspective stays: it is what tells distances.

```mermaid
flowchart LR
  A[Photo] --> B[Upright, focal length and device<br>read from the file]
  B --> C[Long edges found]
  C --> D{Do they settle<br>one lens?}
  D -->|yes| E[Redrawn, with those<br>of the same device]
  D -->|no| F[Left as it is, until<br>straight things are shown]
  F --> C
```

- **Three kinds of lens**: ordinary (one bend, `distortion`), an image drawn on a `cylinder` (panoramas, many wide cameras) and `fisheye`. The one that leaves the most edges straight is taken. A `kind` that is told stands: when the edges do not tell how strong it is, the image stays as it is and the adjustment finds it from the marks.
- **Only when it is settled**: every other lens the edges do not rule out must set the photo right in nearly the same way, and at least three different things must agree; the two sides of one post are one thing. Most photos say too little on their own and are left as they are; those of one device help each other, held upright or level, and one that says nothing takes the lens its device already has. How far an edge may be from straight is read from the image itself: a quarter of a pixel when it is sharp, 0.7 at most (in an image 1000 pixels long).
- **A lens of another kind** (it bows one way in the middle and the other way at the edges) leaves many edges nearly straight and no more: this is told (`odd`), and the photo is left as it is.
- **The clicks may tell the kind better than the edges.** When an adjustment does not agree with itself and its worst photo was set right, the three kinds are tried on its clicks, as the camera took the image: `lens_looks` names the one that fits them much better. A fixed camera is always placed with the kind its clicks tell.
- **A poor image**, less than 1000 pixels long or blurred, says what a click in it is worth at best (`click_px`). Strong compression alone does not stop a photo from being set right.
- **In numbers**, on 144 invented photos not used for the tuning, through ordinary, cylinder and fisheye lenses: 124 settled by themselves, all of the right kind, half of them less than 0.6 pixel off at the edges and 9 at worst (of 1400). Through 48 lenses that follow no known model: 13 settled, one of them more than 1 % off. An extreme fisheye (138° across) is only set right in part.
- **To settle it**: show one to three long straight things by their two ends; the edge between is followed by itself, to about 0.1 pixel. Edges that curve in reality are said to be `wrong`.
- **Nothing is lost**: the photo as taken stays beside it (`ID.asis`), `was` says how it was set right, and what was clicked follows when it changes. A cropped photo is left to the adjustment, which finds the middle of its lens.

### All photos adjusted together

Laid one at a time, photos pass their errors on, and an old plan holds the new one. Here one named **mark** (a post, the corner of a slab or of a roof) is clicked in several photos, and every photo and mark is placed at once (`photo_to_plan/net.py`). Nothing drawn is a support unless it is said to be one.

```mermaid
flowchart LR
  A[Marks clicked<br>in the photos] --> D[One adjustment]
  B[Known places:<br>official outlines, points of the plan] --> D
  C[Known sizes:<br>distances, heights, lines] --> D
  D --> E[Each photo and each support<br>left out in turn]
  E --> F[Margin of each mark:<br>sure, or to confirm]
  F --> G[Shown, then applied<br>when accepted]
```

- **To start**, one photo needs three marks known on the plan; the others follow, each through three marks already placed. No first guess is asked for. A photo that cannot be placed is named.
- **A click** is on the foot, on the top (the foot may be hidden), or tells only left from right (`at`: none, `top`, `side`). A `side` is compared with the upright line of the mark at the height that was clicked, as upright things lean in a photo that looks up or down; two photos that see it from two sides give it a first place. A corner of a roof needs two photos, or its height; known on the plan without a height, it cannot start the first photo.
- **Known places** are held to their margin (`sure_m`), not frozen. The corners of one **official outline** keep its shape (`outline_shape_m`) and shift together. Outlines come from a GeoJSON file, in degrees or in metres. An aerial photo shows its own date: a thing replaced since is not a support.
- **A view from above** (`"view": "above"`) with marks clicked in it is one more photo of the adjustment: two marks already placed are enough to lay it, and it then holds the others. A view whose place is published (an orthophoto) says it in `known`, with its margins, and can start everything without any outline. A click is good to `above_click_m`. Only what is on the ground: a roof leans, and not the same way from one year to the next.
- **A sure base to grow from**: an official outline (GeoJSON), an aerial image that says where it lies (the world file beside it, or its edges) and a survey of the heights (ESRI ASCII), all in the same coordinates; one place told on the plan ties them to it. On invented lots of 12 photos with mixed lenses on a slope, the outline alone gave 23 to 41 cm (median), with the aerial image and the heights 10 to 18 cm.
- **What is certain is not moved in silence** (`strayed`): a result that moves a known place by more than `base_moved_times` its margin is not kept unless it is confirmed, and the photo that causes it is named.
- **What was told may be wrong too** (`contradicted`; `known_contradicted` for an AI): a size, an alignment or a right angle that the photos do not follow, by more than `click_wrong_margins` margins, is told with the distance they give instead (`found_m`). It then hardly pulls on the plan any more.
- **A photo that contradicts the others is put aside** (`aside`, `aside_margins`): what it adds to the gaps of those placed before it is what counts. It is tried again once all are placed, and named with the marks it seems to mix up. The rest goes on without it. It is not in `misfit`. Once the others agree, each photo put aside is laid again on the marks they are sure of, and comes back when most of its clicks fit. A right photo may still be left aside with the wrong ones: it then has to be looked at.
- **To check, not to hold** (`check`): a mark whose place is known but left out of the adjustment. `off_m` says how far from there the photos put it: the only judge that comes from outside.
- **Known sizes** (ties): a distance, a height, posts equally tall, in line, evenly spaced, a right angle, things as high as each other (`level`: one photo then places the second when the first has its place). In line with two marks that have theirs, a mark is placed by one photo too, where its sight meets the wall they tell. A corner of a rectangle that no photo shows gets its place, and its margin, from the three others. A flat thing of a standard size (a pallet, a sheet of paper, a slab) gives the scale by its four corners. A mark that has no place yet is left out of the tie, not the tie. Each has its margin (`tie_error_m` when it gives none).
- **One device, one lens**: photos with the same device name share focal length and bend. A cropped image needs its true centre (`centre`). The image of a fixed camera, at a chosen moment, can be used as a photo; its fit is then a starting value with a margin (`known`).
- **Ground that is not level**: a mark may give the height of the ground at its foot (`height_m`), or a survey of the ground gives it to all of them (`POST /api/heights`, an ESRI ASCII grid in metres, the format height surveys are converted to; its holes take the height of the ground beside). A survey smooths a step or a wall away: near one, its heights are held to as much less as they depart from an even slope. Photos are then laid on that slope, read between the marks. Without a survey, `ground_level_m` says how level the ground is: 0.5 where it slopes lets the photos find the height of each mark, and their own; one that a single photo shows is taken to stand about as high as the feet of who took it. On six invented lots falling by up to 3 m, the median error went from 9-24 cm to 6-11 cm, but one mark in ten is then too unsure to be given a place, so it is not the default. The walking model itself is on level ground.
- **What a mark is worth** (`margin_m`) is how far it moves among the others when one photo or one support is left out. How far the whole plan may be shifted or turned is told apart (`whole_m`): an official outline that is 10 cm off takes everything with it, no photo can tell, and no distance on the plan suffers from it. `ground_margin_m` of a mark counts both: how far it may be from its place in the world. Several official outlines are not taken to make up for one another, as those of one file, or an aerial image made from the same survey, are off together: the whole plan is never said to be better placed than the best of them. A margin counts `outline_shape_m` as well: clicks that are all a little wrong the same way stretch the plan, and nothing in the photos disagrees. A mark is *sure* when its margin stays under `mark_sure_m` and at least `mark_sure_views` things hold it: photos, or its known place. The margin is meant to hold 19 times out of 20. With the clicks of a fresh AI on three trials it was nearer 9 out of 10 for the sure marks, the shift of the whole plan taken off: a click on the wrong edge, seen the same in every photo (an edge of shade), is told by nothing. The photo, the known place or the size without which it moves most is kept (`by`) and told beside the margin, by `compare` and by `status` with `list`.
- **No place is better than a wrong one** (`lost`): a mark that may be off by more than `mark_lost_m`, one that one photo shows here and the only other elsewhere, and two that seem mixed up in half of the photos that show them, as it may as well be the other half.
- **A wrong size is named, not a photo**: when what is known has moved (`strayed`), the photo or the size told without which it goes back to its place the most is given with it (`photo`, `tie`). A tape misread bends every photo a little, and none of them is at fault.
- **A row counted from the wrong one** (`shiftable`): posts all alike and evenly spaced, clicked one place too far in a photo that little else ties to the others, leave no gap. A row is told by a tie (`even`) or by names that count (post-3, post-4) on places evenly spaced. For the photos that fewer than six other marks tie to the rest, the row is named one place farther, then back, and they are adjusted again, alone, on the marks the others hold: when the gaps grow by less than `row_shift_gap`, the row and the photos are told, and the marks that these photos alone show are not sure. On three invented grounds rows well tied added 150 or more; on a real one, the row an AI had really miscounted added less than 1. It takes about a second.
- **A plan that does not agree with itself is sure of nothing**: when the gaps, all together, are larger than what the clicks are said to be good to, every margin is wider by as much.
- **What the unsure marks hang on** (`by` of each mark, grouped for an AI in `hang_on`): the photo or the support whose leaving out moves the most of them is the first thing to look at. A mark precise enough that is seen by too few photos is told apart (`only_lack_a_photo`).
- **Each click is judged by the others** (`Net.judged`): where they put it without it (`alone_cm`), against what is expected there. The gap shown on the photo is not enough: a click that few others hold pulls the adjustment to itself, and falls where it was clicked. On an invented ground with three photos, one click put 20 or 40 pixels off was named 41 times in 56, instead of 35 by its own gap; nothing was named on eight grounds without a mistake. Another click of the same mark may be named with it: nothing always tells which of two is wrong.
- **Leaving out is shared** between the processes that `--workers=N` allows (one a core, four at most, by default). The result is the same with one. In a container held to fewer cores, say how many: `--workers=2`. The same number of processes, kept ready (`share.py`), does the long calculations of the AIs and of the page: the check of the plan, what hides what, the 3D and its file, the pictures of `beside`. One of them always makes the 3D, for it keeps what did not change. Each keeps the 3D of two plans at most, the plan and a copy where something is tried, and only what is painted of it. It goes to them in parts, each as its bytes: a part whose bytes are those of before is the very same object, so that a change costs what changed, and calls that began before it hold no second copy (`beside.unpacked`). The editor itself keeps those bytes and what is told of each part, never the parts (`solid_ai.built`). About 150 MB each for a plan of 480 things and 200 models, 200 MB for the editor itself with `MALLOC_ARENA_MAX=2` and `MALLOC_TRIM_THRESHOLD_=131072`, which the image sets: without the second, the memory of large decoded photos is kept once given back, 150 MB more. Eight AIs that draw, raise and compare at once are done in 27 s with four processes, 38 s with two.
- **Two marks taken for one another** in a photo (`is` of each click): once all is placed, a click off by more than `click_wrong_margins` is taken for a mistake, and the farther it is, the less it pulls. A mark that such a click sent elsewhere is put back where the other photos see it (`Net.mend`). When two marks of a photo each explain the click of the other, the adjustment goes on with the names exchanged. The same drawing can be had with the names exchanged in the other photos instead: the way that changes the fewest photos is kept. The clicks keep the names they were given, and are to be set right by who made them.
- **A click nothing checks** (`unchecked`: the others check less than `click_checked_share` of it) could be wrong without showing. One more photo of that mark, or a known size, checks it.
- **All gaps together** (`misfit`) compares two ways to name things: a row of posts named one too far looks nearly right everywhere, and only this total tells.
- **No place rather than a false one**: a mark that may be off by more than `mark_lost_m` is given none (`lost`), and a photo held only by marks on one line is named (`in_line`).
- **From a window**: a photo found more than `photo_high_m` above or below eye height is no longer held to it. With a survey, eye height is counted from the ground.
- **The last result is a start, not a support**: when what comes out does not hold together, the photos in doubt are placed again from nothing (all of them when they are half, or when a known place has moved) and the better result is kept: more photos placed, then smaller gaps on the marks that both place.
- **Accepting** moves what was drawn on a mark with it: the points of a free shape, the middle of a rectangle or an ellipse. A shape let go near a mark stands on it; its panel says which marks it stands on, and what they are worth.
- **On the ground of a photo**: once a photo is laid, the edge of a road or of a pond is drawn by clicking along it in the photo.
- **Holes** (`holes.py`, the tool `holes`): the plan is painted in points of 2 cm (more on a wide one) with all that lies on the ground, and what is left bare is told, from 3 cm wide on: its middle, its size, what is beside it. A roof on posts or a car does not count, since one sees under it. `slits` are triangles of one ground that meet at different heights where nothing holds the ground: a fault of the program. Nothing is filled: only the photos tell what is there. It is worked out in a process of its own (`holes.wrong`), from the parts that reach the zone, so that other calls do not wait, one search at a time: each takes as much memory again as the whole plan. `floating` (`holes.floats`) is each thing, or separate piece of a model, with nothing within 2 cm under its foot and nothing standing that it touches: its gap in centimetres and the surface below. Two triangles touch when their boxes do, so that a piece hung very near another is taken as held, and a thing that rests on one corner only is not told. `buried` is each thing, or separate piece, with more than half of its height, and more than 5 cm, below the ground drawn there (the bed, in water): a stone set in the ground up to its middle is not told, one deeper is, and may be right. `crossing` is two things that share more than 5 cm of room: upright lines run through both, and the smallest side of what is inside of both is told, once for two things. Leaves, bark, grass, wire mesh, soil, gravel and water are left out, since other things grow in them, lean on them or stand in them; so are buildings, roofs on posts and places for cars, made to have things inside: what goes through their walls is not told. A thing has one line in `floating` and in `buried`, that of its worst piece, with the number of its `pieces` that are so. The most hidden and the deepest come first, 40 of each at most, `not_listed` tells how many more there are, and nothing is corrected.
- **Drawn twice**: two outlines nowhere farther apart than `twin_m` are told, such as an official outline and the same thing measured again.
- **An edge shared by two things** (`draw`, `{"along": name}` between two points): the outline takes the corners of the other thing from one point to the other, the shorter way round (`walk.between`), so that nothing is left between them. It is copied once: moved later, the other thing is not followed. Where two grounds lie on the same place, the last of `elements` is seen; `over` and `under` put one right after or right before another.
- **A narrow gap or overlap between two grounds** (`gaps`): their edges run side by side for `gap_long_m` or more with a strip of `gap_m` (0.15 m) at most between them, or that both cover. Told with its width and its place; under 0.02 m they touch. Nothing is told when something else is drawn in the gap (a border, a wall, the lawn under two paths), when they meet at a corner only, when one lies on the other, or when two of one material overlap. The page lists it with the rest to fix, `draw` answers it for either ground, `status` with `list: ["problems"]` gives them all.

Marks and ties are kept in `SITE.photos/marks.json`.

**What to do next** (`POST /api/next`, a button on the page, a tool of the AI) is worked out from the last result accepted, without leaving anything out again:

- *Clicks to look at again*: each click against where all the others put it. A photo bends to a wrong click, whose own gap then looks small.
- *The odd photo*: when leaving one photo out makes all gaps together fall under `odd_photo_share`, the mistake is in it. The others are adjusted without it, it is laid again on a few of its clicks at a time, and each click that falls on another mark says which: a row of posts named one too far, two slabs taken for one another. On the invented ground: 12 cases in 12 named in full, no false alarm.
- *Marks to find in other photos*: where a mark should be in a photo in which it was not clicked, and how far around to look. It is shown beside the same mark where it was already clicked, at the same scale. The eye that confirms it, a person's or an AI's, does the recognising: matches found by an image program made the plan worse. A mark said not to be seen in a photo (`unseen`) is not proposed there again.
- *Photos to take*: where to stand, what to aim at, what to keep in the picture, and what each unsure mark would gain. Places one can stand on are tried every `advice_step_m`, in eight directions. On the invented ground of the tests with two photos out of four left out, marks unsure to 0.25 to 0.5 m were promised 0.1 to 0.23 m and got 0.11 to 0.19 m.

### The best image of a fixed camera

The latest image of a camera is often a poor one to click in: burnt by the sun, too dark, a car in front of the marks. When cameras are linked (`--frigate`), the first thing the page and the tool `camera_image` offer is to look for a better one in what was recorded over the last month (`photo_to_plan/best.py`). Frigate is only read, two images at a time; it takes one to three minutes for each camera.

```mermaid
flowchart LR
  R[Moments recorded,<br>nobody there] --> S[As many from each day,<br>at the hours it sees best]
  S --> J[Each part judged: burnt, black,<br>sharp, something in front]
  J --> O[Best image, and others<br>that show something else]
  J --> A[Put together from<br>as few pieces as can be]
  A -- camera still, join clean --> C{Choice}
  A -- doubtful --> O
  O --> C
  C --> P[Photo, set right,<br>clicks kept when it replaces one]
```

- **Which moments** (`camera_moments`): none when Frigate saw a person. Every day counts as much, however much was recorded; just before and after something came or went is looked at first, as a yard may be empty for a few seconds only. Images without colour, those a camera takes in the dark, are worth half.
- **What is in front**: the scenery comes back at the very same pixels day after day; a car or a bin, once moved, does not. Frigate's own boxes tell where a car is often parked at one place.
- **Nothing is taken without a choice.** The images are shown, the best first, then up to `camera_choices` that differ by `camera_other`. Only an image just shown can be taken.
- **Put together, nothing made up.** The camera does not move, so what a car hides at one moment is seen at another. At most `camera_pieces` pieces go in. Each pixel comes from one real moment, at its own place, never from a mix of two. A piece holds whole things: its edge passes on bare ground, where both images show the same. Its light is set to that around it by adding a value that changes slowly and is held back short of white and of black. The date a camera writes in its image is only that of one of the moments.
- **When it is not sure, it is not done.** The camera must be still between the moments, to `camera_still_px`. The two sides of the cut are compared closely all along it; where they differ, the piece grows round what differs. A piece whose light is too far (`camera_join_light`), or whose edge finds no clean way, is refused, and only real images are shown (`join_refused`). A thing almost as pale as burnt ground can still be missed.
- **It says so.** The photo keeps its `moments` and, when put together, its `joins`: the page tells the moments and draws the cuts as a dashed line.
- **Another moment later**: when a mark is hidden, the image of a photo is changed for another of the same camera and the clicks stay, unless the camera turned.
- **From another machine**, the images of the cameras are not given: neither the tool nor the list of the cameras is there, unless `--mcp-cameras` is said. Those taken as photos are seen like the others.

### A fixed camera placed from its image

The image of a fixed camera, added as a photo, clicked and adjusted with the others, tells where the camera is (`photo_to_plan/fixed.py`): the tool `camera` of the AI, a button on the page under a placed photo, or `POST /api/camera`. The camera is written in `cameras` of the site file, new or in the place of the one of that name.

```mermaid
flowchart LR
  I[Image of the camera,<br>clicked and adjusted] --> P[Its place, in the image<br>people are detected in]
  I --> L[Each thing that holds it<br>left out in turn]
  L --> M[Margins, and the marks<br>put without their own click]
  P --> C[Camera of the plan]
  M --> C
  C --> B[(Previous place kept)]
```

- **How good it is.** `gap_px` is how far the clicks are from where the adjustment puts them. It flatters: each click pulls the camera to itself. `left_out_px` is how far the image shows each mark from where everything else puts it, its own clicks in this image left out: that is what to expect of a place nobody clicked. A mark that nothing else holds cannot be judged so, and is told (`checked_by_nothing`). The camera is good to the pixel only when `left_out_px` is about 1.
- **`margin`**, for the position, the height, the three angles and the focal length: the larger of what the clicks promise and of how far it moves when a mark clicked in it, another photo, an outline or a known size is left out (`margin_hangs_on`: which one moves it most). It is worked out from the slopes of the adjustment, not adjusted again; the tests compare it with adjustments made again. Left out of it: the only thing that ties the plan to the ground.
- **What to do**: `look_again`, the clicks to check, and the camera is not kept while there is one, unless `anyway`; `find`, marks that should show in this image and are not clicked; `bare`, the parts of the image that nothing holds.
- **Seen from outside.** The image of a camera alone tells its place badly when what it shows is far: nearer and lower draws nearly the same. When other photos show the camera itself, click its lens there (`at` top) and tell with the tie `camera` that this mark took that photo: they hold its place and height, its image then mostly its direction. No search is needed: `shown_in` lists the photos already placed where the camera should be seen, with the pixel to look at and how far around it (`around_px`), the closest views first; last, those where something of the plan stands in between (`maybe_hidden`: a photo taken over a fence still shows it). `outside` then compares: how far the place its own image gives, without the tie, is from the one two other photos or more give (`apart_m`, `height_apart_m`). When they disagree beyond the margins, a click is wrong, or its own image holds it badly.
- **Another size of image.** People are often detected in a smaller image than the one clicked. The camera is converted exactly to `image`, a part cut out of it included (`part`); an image stretched one way only is refused. A photo set right (`was`) goes back to the image as the camera films it.
- **Known points.** Marks on the ground sure to `camera_point_m` become the `points` of the camera: a program that reads the plan can take its error off near them. What was clicked before to fit the camera is replaced.
- **The previous place** of a camera is kept in `SITE.photos/cameras.json` each time the site is written with the camera elsewhere, by the page or by an AI. `undo` puts it back; done again, it goes forth.
- **Finer than a pixel.** After a click, a corner or an edge found within `click_sharper_px` is proposed (`sharper`), never taken: a mark is a thing, and only who looks knows whether the corner is that thing. On invented images, 60 corners were read to 0.2 px and 60 edges to 0.1 px, at worst. On an edge, only the way across it is told.

### The plan for another program

A program that reads the plan, such as [footprint-map](https://github.com/mtx26/footprint-map), reads the site file itself: there is no second format. `photo-to-plan export SITE.json OUT.json`, a button on the Cameras screen, the tool `export` and `POST /api/export` check it and leave out the settings that only serve to make a plan (`site.OWN`), which such a program refuses. Settings of that program are kept. The cameras not fitted yet are named by the command and the tool.

A test loads an export with the real code of footprint-map and compares where both draw the same points. It runs when a copy is there: `FOOTPRINT_MAP=../footprint-map python -m unittest tests.test_fixed`. A camera with a `centre` or a `fisheye` lens needs a version of footprint-map that knows them.

### The plan drawn in detail

`drawing.js` draws the plan as footprint-map draws its live map: roofs with their slopes, plants, stones, planks, water. The editor, the page that follows a work and the exported SVG all use it. It makes one picture, drawn again only when something changed, since hundreds of pieces would slow a weak machine; while a thing is dragged, it alone is drawn plainly. The photos under the drawing would be hidden by it: they are shown on the Plan screen with "Photos under" only, and the plan is then its outlines.

### Models of things

What a thing looks like is data, never code (`things.py`): a short list of plain shapes, from which both the 3D and the view from above of the detailed plan are worked out. The tool has none ready made: an AI makes those of a place from its photos. They are in its site file, private like the rest of it, under `things`: `{"things": {"gnome": {"about": "...", "parts": [...]}}}`; an element is then of that `thing`. `things.json` only names what the program draws by itself (a table, a shed, a conifer), with what it is, for an AI to choose from (`about`). The models that came with the tool until 0.14 are in `former.json`, offered to nobody: a plan drawn with some of them gets them among its own as it is read (`things.kept`).

A model is written in metres, at the usual size of the thing: `x` to its right, `y` to its front, `z` up. It is then stretched to the outline and to the height the plan tells, and made smaller where a corner would go past an outline that is not a rectangle: wherever it is put, it cannot go past them. Only its proportions count.

| A part holds one of | |
|---|---|
| `box` | `[length, width, height]`; `top` `[length, width]` when it gets narrower or wider: a hood, a roof |
| `ball` | `[length, width, height]`; `sides` |
| `lathe` | `[[radius, z], ...]`, a profile turned around: a pot, a cone, a pillar, a trunk; `sides` |
| `bar` | `[[x, y, z], ...]`, along these places; `r` one radius or one for each; `sides`, 2 for a ribbon as a blade of grass, drawn without a line around it |
| `plate` | `[[x, y], ...]`, a form cut in a sheet as thick as `thick`; it lies flat until it is turned |
| `cloth` | `[[[x, y, z], ...], ...]`, rows of as many places each: one skin through them all, without a line inside, seen from both sides: a tarp with its folds |

| And can hold | |
|---|---|
| `at` | `[x, y, z]`, where the middle of its foot goes |
| `turn` | `[around x, around y, around z]` in degrees, done before `at` |
| `look` | a material of the plan, or `brick`, `slats`, `timber`, `pane`, `frame`, `frosted` (a cloudy pane, such as polycarbonate or dirty glass: what is behind shows faintly, where `glass` is clear), a colour as `#c04040`, or both, `leaves #2f3b2c`: the strokes of a material in that colour; without it, what the thing itself is made of |
| `repeat` | `{n, step, turn, about, size}`: `n` in all, each moved by `step`, turned by `turn` degrees around `about` and `size` times as large as the one before; a list of them for a grid. Or `{places}` alone, `[[x, y, z, turn, size], ...]` (the last two if wanted): each copy where it is told, turned and sized its own way |
| `mirror` | `x`, `y` or `xy`: the same again on the other side |
| `above` | `false` leaves it out of the view from above: the hood that hides the grill |

`things.errors` says what is wrong with a model in words that tell how to right it. A model has 600 triangles at most, about 300 for a common thing, for a garden holds dozens and a weak tablet shows them.

`front_deg` of an element says where its front looks: 0 along `x`, 90 down the plan; the closest side is taken. For a ground it turns the strokes of its material (rows of setts across it, boards along it), in 3D and in `beside`, not in the flat plan. `pieces` of a ground of setts or paving says how large one piece is, how wide a joint is and its colour (`site.PIECES` has the usual ones); its `colour` stays that of the whole, as read in a photo, so the pieces are drawn lighter when their joints are dark. Without `front_deg`, the longer side of the model goes along the longer one of the outline; in 3D, `back_deg` of `raise` does as well. `site.export`, for programs that read the plan, leaves out the models, `front_deg` and the names of things they may not know.

### The plan in 3D

The plan drawn on the Plan screen, standing up: plain shapes in its own colours, never a photo. Photos only serve to read heights.

```mermaid
flowchart LR
  P[Placed photos] -- "the best ones for each thing,<br>framed (heights)" --> A[AI]
  A -- "clicks on a top, a ridge,<br>an underside (raise)" --> K[(solids.json:<br>what was clicked)]
  K --> S["solid: heights, margins, shapes"]
  P --> S
  D[(Plan)] --> S
  S -- "its lines over the photos" --> A
  W[Person, 3D screen] -- "the same picture,<br>the same clicks" --> K
  S --> G["model: one GLB file"]
  G --> E[3D screen]
  G --> O[Other programs]
```

- **One way to tell the height of anything**: an outline of the plan, from the ground or from an underside, up to a top that is `flat`, has one slope (`lean`), two (`gable`), four (`hip`), or is `round` (leaves). A covered area is a roof alone: posts are drawn at its corners only once they are said to be seen (`posts`), for nothing invented is drawn. A roof that goes beyond the walls of a building (`roof.over`, written by `draw` with `roof_to`) is one with it: the same slopes, further, and no post. A house that is not a rectangle is split into wings whose roofs meet.
- **What a thing carries** (`part` in `raise`) stands on its own: the leaves or the bare branches of a tree, the hoops from one post to the next. It takes the outline of the thing, or its own: a width round its middle (`wide_m`) or its corners on the plan (`points`).
- **The person reads and corrects a height on the 3D screen** with the tools of the AI: the picture is that of `heights`, the clicks go to `raise`, and the pink lines tell at once whether it is right. All that was kept is there to be changed: the clicks, a height measured on site, the form, the openings, the materials; what is saved replaces it all (`only`). It works without WebGL too, from the list of what stands.
- **A ground lies as the ground does, unless it is told a level** (`Scene._levels`, `model._shored`). `raise` with `height_m`, or clicks on its top, gives a terrace, a slab or a path a top of its own: level, or with one steady slope when three clicks or more, not on one line, tell one by more than they may be off. `height_m` counts from the middle of the ground at its corners; `heights_at` tells a height above the ground at each of three places or more, and the top is the one slope nearest to them, whatever the photos say. Its edge is upright, down to what lies beside it (or up, where that is higher), of its material or of the `look` told; none shows where both are as high, and the higher of two slabs shows the edge between them. What is drawn whole on it, up to 2 cm beyond, goes up with it: things, grounds, water, another slab. What only goes over a part of it stands on the ground beside it, and the answer says which. The ground beside it does not move: a foot clicked on what stands on a slab tells nothing of it. A mark on the top of a slab does, as any mark of the ground, unless it is told `high` above it. `flat` takes the level off. Water, steps and what is invisible take none.
- **A thing looks like what the plan says it is** (`shapes.py`): its `thing` (a table has legs, a tunnel is round, a swing seat hangs in its frame, a conifer is a cone), its look (wire mesh and glass are seen through, water stays in its rim) and its roof (cover, solar panels). A bed whose `thing` is a tunnel is one under bare hoops: its height is that of the hoops, and how many there are is not counted. Walls and roofs of glass get bars along their edges and at most a metre apart, for they are not counted in the photos, unless `raise` was told where they stand (`bars`); none crosses an opening; a wall of bricks has one shade, or the two or three told by `raise` (`bricks`) with their `joint`; its roof, the solar panels on it and its frames take a colour of their own when told one (`cover_colour`, `panels_colour`, `frames_colour`), in the page and in `beside`: the 2D plan does not know them; bricks are in the `extras` of its material in the GLB, whose own colour is that of all of them seen from afar; stepping stones lie apart on what is under them. A round thing of stone that stands is a boulder. Nothing stands that nobody drew: neither stones around a pond nor plants in a bed or a pot; draw each at its place. A crown whose `look` is `wood` has lost its leaves: branches, inside what was read. A trunk goes from its foot to the middle of its crown: it leans when the crown is not right above it. An `ivy_tree` is green down to the ground. Water that is not held above the ground is seen through, over a bed that goes down from its edge as much as along, to `bed_m` (else the setting `water_bed_m`, 0.5 m); a ground drawn under it is not seen there. Its surface lies as far below its banks, which are upright, as `deep_m` says. Banks and bed are of pale earth, or of the `bed_look` and `bed_colour` told by `raise`. What lies whole on it (a figure of a duck, a floating plant, a pump) stands on its surface, and its height is counted from there; what goes past its edge, as a bridge or a stone of the edge, or crosses it, as a fence, stands on the bank: neither needs `under_m`. What nobody told stays a plain box: a chair, until `back_deg` says which side its back is on. With `raise`, `glass` says walls of glass, `round_top` a top rounded along its length, `open` that only the frame is there (beams of a pergola, hoops of an arch), `braces` that slanting ones go from the posts to the roof, `stack` how many chairs are stacked; `look` and `cover` tell what its sides and its roof are made of when the plan does not. A `roof.over` smaller than the walls is a cover laid on a part of the roof.
- **Windows, doors, garage doors and roof windows** are two opposite corners clicked in one photo (`window`, `door`, `gate`, `skylight` in `raise`): the sights of both are followed to the nearest wall, or slope of the roof, of that thing. They are drawn level, and a door goes down to the ground. They are set back into the wall, which is cut round them (`shapes._set_back`), by the setting `window_inset_m`; on a wall of glass they stay on its face. `panes`, [across, up], draws the bars across its glass; `colour` and `frame_colour` are those of this one alone (a dark roof window over white ones). `status about` tells the openings kept, to give them again. One photo is enough, so nothing checks them: click where the wall is seen squarest.
- **Other plans of the same place** (another season) are files in `SITE.photos/plans/NAME.json`, written by hand or copied from the site file; the 3D screen then lets one choose, `GET /api/solid.glb?plan=NAME` gives them. Photos, marks and heights are common; what was told with `plan` holds for that plan only.
- **Drawn, never photographed.** Each surface of the GLB names what it is made of, and the shader of the page hints at it with a few strokes worked out on the spot (boards, tiles, stones, leaves, ripples): no image is loaded, and strokes too small for the screen fade out. One light throws soft shadows, a second one from straight above darkens what is hemmed in, and the shade is nearly neutral, so that beige, brick and wood keep their colour there; both lights are drawn once, when the plan is read, since nothing moves. What stands is drawn before the ground under it, and the picture is coarser while it turns, so that a phone follows the finger. Places, sizes and heights are those of the plan; only the side of a crown is made uneven, inwards. What is of rough stone all in one piece, as a boulder, has no joints; a wall has, even a round one.
- **The photos are not placed again.** The sight of a click is followed until it passes over the outline of the thing: its height there is the answer. Several clicks of one height are averaged, each for what it is worth; when two photos disagree by more than that, the middle is taken and the thing is doubtful.
- **A margin counts** the click, the margin of the place on the plan, how well the photo itself is held by its marks, how soft the edge is (leaves), and how well the ground under the thing is known: as far from its known places as those are off when told by their neighbours alone, and less where its corners differ. Photos are not taken as independent, since they rest on the same marks: a height is never better than its best reading. Marks may be badly known along the plan while the photos agree on heights: once eight heights were read a second time, how far these readings really are apart corrects what the marks say of the photos, never below `plan_error_m`. A thing is `done` when its heights are read in two photos and good to `height_sure_m`; else `doubtful`, with the reason, or `missing`. A click whose sight passes well beside the outline (`solid.ASIDE`) is doubted too; one on another thing before or behind it, on the same sight, cannot be told. An unknown height is never filled in: the outline stays on the ground, dashed, with a question mark.
- **Heights are told above the middle of the ground under a thing.** The ground is a survey when there is one, else it goes through the marks that stand on it. A mark far off all its neighbours is left out, and what is known beyond a stone wall counts little, since a wall may hold the ground.
- **What is kept is what was clicked**, in `site.photos/solids.json`: when the photos are adjusted again, the heights follow. The site file, and what footprint-map reads, do not change.
- **One file for all** (`model.glb`): the page draws the very GLB it lets one download, so that both show the same. In metres, `y` up; each thing is a node with its name, and its height, margin and state in `extras`.
- **The 3D always comes.** One file is asked for at a time: a plan that changes meanwhile is asked for again once this one is shown, so that an AI that draws without a pause does not keep the view empty. What is waited for, or why it failed, is said over the view, with a button to try again; a network cut or a proxy without an answer is tried again by itself.
- **Large things are looked at by squares** of 3 m (`beside._ready`): a photo shows few of those of a lawn, and the others are left out at once.
- **What did not change is not made again.** The ground cut by its walls and shores, each ground laid on it and each thing are kept with all that they were made of: a change of the plan makes again only what it touches, and what comes out is the same as made from nothing.
- **Nor is the check of the plan** (`editor.check`, `Ground`). The cells beside each line, the strips between each pair of grounds, and what each camera sees with the ground its rays met are kept, in each process and in limited number. A change works out again only the lines and pairs it touches, and the cameras that look there; the rest, quick, is done each time.
- **It follows weak machines.** The next picture is asked for only when the graphics card is done with the last one, and that time is the measure: past 50 ms twice in a row while it moves, it draws fewer pixels, without strokes, soft shadows nor names, and again until it follows. It is sharp again once it stops. Dragging the 2D plan only moves its frame.
- **No 3D library.** The page needs flat shapes, their edges and no perspective: about a hundred lines of WebGL 2. three.js (MIT, well kept, about one release a month or two) would add several hundred kilobytes to a page that is one file, and updates to follow, for what is not used here. To be weighed again if shadows, textures or a loader of others' files are ever needed. A browser without WebGL 2 paints the same faces and edges by its processor (`soft3`): flat colours, without strokes nor shadows, about 0.1 s a picture for 120,000 triangles, 0.4 s on a processor six times slower.

### Tools for an AI, shown live

An AI is good at recognising things and poor at geometry and at reading a pixel. The editor gives it tools over the [Model Context Protocol](https://modelcontextprotocol.io) at `http://127.0.0.1:PORT/mcp`; each describes itself. Pictures need Pillow (`pip install pillow`), which nothing else needs. An AI that has never seen the program works from three things only: the order of the work, told once when it connects (`ai.START`), the description of each tool, and the answers.

```mermaid
flowchart LR
  AI[AI] -- look, click, compare, draw --> E[Editor]
  E -- enlarged picture with a ruler,<br>the exact pixel of each click,<br>margins, what to do next --> AI
  E --> F[(Site, photos, marks)]
  E -- every second: files changed?<br>which part is looked at?<br>the very pictures the AI got --> P[Page of the person]
  P -- own changes --> F
```

- **A photo placed alone** (`adjust` with `only`): the marks that have a place are taken as known, each to its own margin, and only the photos named are written. A mark without a place gets none; the next whole adjustment counts these photos like the others.
- **A point at a known height** (`up_m` on a place clicked in a photo): the edge of a roof or the top of a wall is placed from one photo, where its sight comes to that height above the ground. `above` with `up_m` lays the photos at that height instead of on the ground.
- `look` enlarges any part of a photo under a ruler in pixels of the full photo; `click` answers with each click enlarged and a cross on its exact pixel, so that the AI sees its own mistakes. `look` with `views` gives a picture for each of several photos, and one `click` takes clicks in several photos: one that cannot be right is refused with its reason (`refused`) and the others are kept, except in a call that changes names (`is`), all or none: fewer calls, the same pictures to check. Each picture has a number (`view`): a click, or a place to draw or measure, can be given in pixels of that picture, refused once the photo was set right since. A click has its `at`: `foot`, `top`, `side`, or `high` for a point above the ground (the corner of a window), whose height two photos find, or `height_m` in `known` gives. With `is`, a click changes name where it stands, with others in the same call: a row clicked one post too far is set right at once. `compare` puts one mark side by side in several photos, or in all of them with the place on the ground each gives it alone, how far from the others, and why it has no place if it has none; `draw` takes several things at once, all drawn or none; `known`, `adjust`, `next`, `measure`, `erase`, `status`, `add_photos` do the rest. `camera_image` finds [the best image of a linked camera](#the-best-image-of-a-fixed-camera), `camera` places a [fixed camera](#a-fixed-camera-placed-from-its-image) and `export` gives the plan to [another program](#the-plan-for-another-program). `base` takes the official files, `lens` sets a photo right from the edges numbered on it, and `above` shows one place of the ground in several placed photos, seen from right above at one scale: the same slab looks alike in all of them. With `files`, `look` shows images before any is added, several on one sheet or one closely. `add_photos` reads any JPEG or PNG file the user running the editor can read, and nothing else; like the whole editor, the tools answer this machine only, to any program running on it, unless they are opened to another as below. `above` shows a place in every photo that sees it, as from straight above, at one scale; with `plan`, what is drawn comes first, beside the aerial image: a thing forgotten or put aside shows
- **The person sees the very pictures the AI gets**, with everything drawn on them. The last 40 are kept in memory (`ai._given`), told by `/api/live?given=N` and shown as they come; a page still open asks in vain for one that is no longer kept, or after a restart, and shows the place instead, with a legend; a line of the list of what was done goes back to its picture. The page asks for the same ones itself, without an AI, for a photo, a mark or a thing: `/api/see` runs the same tool, only those that change nothing (`ai.SHOWS`), and nobody who follows is told. So nothing is drawn twice. The legend of each picture is `SAW`, in the page. Pictures made of images of linked cameras, or of files not added yet, are served under `/api/best/`, so that a proxy that closes the images of the cameras closes them too.
- **What is missing first is told first** (`photos.step`), in `status`, `next`, `click`, `adjust` and on the page: the lens of each photo, then its place, then the drawing. A photo clicked or adjusted while its lens is not known is named in a warning; nothing is refused.
- **Other choices are tried without keeping any**: `adjust` with `tries` works out each beside the work as it is: photos or marks left out, a click left out or given another name, another lens. Compared on the gaps, the checks (`checks_off_m`), what is put aside, the marks placed and those that move most. The leaving out in turn is skipped, so no margin is told. `without_known` tries without a place or a size said to be known.
- **What a figure rests on is said**: a mark whose place was only said, and that no photo shows, is named (`no_photo_shows`), as nothing checks it; a click or a mark that nothing else checks is told as such, with what to do, instead of an error of 0 px; when an adjustment leaves margins worse than before, `margins_worse` names those marks and what changed on them; a point measured or drawn outside the extent is told (`outside_the_plan`). The top of a mark is not compared with its place before an adjustment had something to tell how tall it is.
- **Clicks to be wary of are told at once**: a foot seen nearly level, whose place one photo alone may miss by metres for a pixel or for 10 cm of ground (`foot`), with what to click instead; and after an adjustment, things less than a metre from who took the photo (`very_near`). To count such clicks for less, by the size of the thing, was tried: the check points of a real plan did not get better.
- **What is drawn again keeps its form**: a rectangle given four corners that make one, to 5 cm, stays a rectangle, with its size and its angle; the crown of a tree goes with its trunk, whether `draw` or an adjustment moves it.
- **Short answers**: figures, the worst ten and how many more there are. `status` with `list` gives every mark, photo, file, or thing drawn in the zone of the one who asks (its name, where it is, its model). With `about`, all that is kept of a thing (a wrong name is `refused`, the others are told), and what makes the ground under its middle (`ground_there`, `Scene.ground_at`): the marks around, each with its height, its margin and how much it counts. A mark badly clicked shows there. For what is laid on deep water, `water` tells whether it lies on it or goes beyond its edge and stands on the bank; `draw` says so too, and which materials of a model took its `colour`. The margins do not weigh: on a real plan of 174 marks, each hidden in turn, that brought the ground from 4.1 cm off to 3.9.
- **A mistake is told with what to do**: an argument a tool does not know, a missing one or one of the wrong kind is refused with what is expected, never passed in silence; a name that differs only by commas, dashes or spaces is the same one; a wrong name is answered with the closest ones; when several things drawn have one name, `draw` and `erase` ask which one. One thing given alone where several may be is taken as a list of one.
- **The page is made to watch.** What happens fills the screen; a few cards stand over it: how much is checked, the AIs at work, what the one followed does, and three buttons (Photos, Plan, 3D), the rest under "More". Nobody is followed until an AI is chosen among those that worked in the last five minutes. Then each thing it does waits its turn, to be seen, and the latest wins when it goes faster than the page. A photo is on the left; on the right, the plan with the place it was taken from and what it shows, close to it:

  | What the AI does | What the page shows |
  |---|---|
  | `add_photos`, `lens` | The photo as it was taken, then set right, with the lines that told how; then the photo that was added |
  | `look`, `click`, `above`, `status`, `camera_image` | The part of the photo looked at, the clicks as they come, the very picture the AI got; on the plan, the cone of that part and the marks clicked |
  | `compare` | The mark in each photo; on the plan, a line to where each was taken from |
  | `draw`, `base`, `adjust`, `erase` | The plan: what is new, the marks going to their new place with their margin that shrinks, what was taken away fading in red. The last photo stays beside when it shows that place |
  | `known`, `measure`, `next` | On the plan, the marks it is about, and lines with their metres (`on` in `acts`, `ai._shown_on_plan`) |
  | `beside` | The photo and the 3D from the same place, side by side, on the whole screen |
  | `holes` | The picture the AI got, then the holes in red on the plan and in 3D, each gone once something is drawn there |
  | `camera` | The plan with the camera |
  | `heights`, `raise` | The picture the AI got, and the thing in 3D, lit |
  | `models` | The catalogue, as the AI sees it |
  | `make_model` | The object being made, alone in 3D on the whole screen, at each try |
  | nothing | The last picture stays, with how long the AI has been thinking; or that it has finished its zone, or stopped |

  A tool that is added shows its work there too.

  An AI that has a zone is shown with its zone and nothing else, on the plan, in 3D and in the list of photos (those that show a part of it, or where something of it was clicked): little to paint, and nothing that others do beside. Looking around with a finger stays in the zone, until "All of the plan" is touched. Following only stops with its button: who turns, zooms or changes screen meanwhile is brought back by the next thing the AI does. Choosing another zone, even after "All of the plan", keeps to what was chosen: who follows goes on with the AI of that zone, who does not follow still does not. An AI that has the whole plan, or nobody followed, shows everything. The photos an AI looks at while it makes objects are shown without the plan.

  Following is left with its button, by moving the plan or the 3D, or by choosing a screen: what is on the screen stays, and nothing brings the person back. All the photos are shown at once, and one of them opens with the place it was taken from. A thing touched tells its height, whether it was checked beside its photo, and shows its photos.
- **The page is light on a weak device.** Answers are compressed; photos come at the size of a screen (`LIGHT`), the clicks being told in pixels of the whole one all the same. Under the finger the plan moves as one picture, painted sharp when it stops (`glide`). While watching, a view in which the thing is already in sight stays; what comes and goes is drawn apart, over the plan (`#top`), and a change of the plan replaces only what differs (`patch`). A device that takes more than 0.6 s to paint the plan, twice, is spared what moves and the 3D that comes by itself (`weak`).
- **Edits by hand are asked for** ("Edit by hand"), on a computer: the tools come back. An AI that starts to work leaves the page as it is. The button is not there on a small screen, nor behind a proxy that lets the page only read.
- **An AI on another machine** (`--mcp=HOST:PORT --token=FILE --files=FOLDER`; `--calls=N`, 8 by default, tools at work at the same time; a quarter of these places is kept for quick calls, and a free one goes to the AI that holds the fewest): a second address gives the tools and nothing else, to callers that hold a token. It reads only the files of that folder, which `status` lists, and sees no image of the linked cameras unless `--mcp-cameras` is said; the page stays on this machine. It speaks plain HTTP: behind a proxy or a gateway that encrypts. A calculation longer than `--within` seconds (50) goes on, and the same call made again gives its answer. The AI's own service receives the pictures it looks at.
- **Heights**: `heights` says what has none or is doubtful, and shows each in the photos that tell it best, already framed, under a gauge in metres; `raise` takes the clicks and draws the result over the photos, one of them not clicked in: the honest check. `remove` forgets what `raise` was told; `told_by` says what holds then, when the plan or a mark gives a height too.
- **Objects**: `models` is the catalogue, with the usual size of each and the things drawn with it (`used_by`), cut short in the whole list; with `names`, pictured by the faces of the 3D itself (`solid_ai.catalogued`). A plan has `models_most` (600) of its own at most; `draw` takes one as `thing`, and `front_deg`, the way its front looks. It answers with the object in 3D, and over the photos once it has a height. For something already drawn, only what changes is given: `{"name": "Seat", "thing": "bench"}`; `thing` "none" takes the model off. Of a list (`draw`, `raise`, `alike` of `beside`) what is right is done and the rest `refused`, each with its reason; outside a zone, which points, by how much, and which AI can do it. `walk` and `see_through` correct what a thing does to who walks and to the cameras (`fix` in the site): a tree drawn with its whole crown does not stop who walks under it.
- **A place is enough to model an object** (`look` with `at` and `wide_m`): it comes back framed in the placed photos that show it, one of each side first, each with the side it is seen from and its pixels per metre there. An AI that makes the models is told what is wanted and where; it looks and measures by itself.
- **A thing is finished when it looks like its photo** (`beside`, `beside.seen`): the photo, and beside it the 3D from the same place, through the same lens, in the same frame, with the edges and the strokes of materials that the page draws, what is thinner than a pixel being as faint as it is thin, and faces drawn as a perfect lens shows them, then bent as the lens of the photo does (`_made` is the shader `FACES` of `editor.html` in Python: change both), but no cast shadow, and the finest grains only up close: it has fewer pixels. The AI sets right what differs, then names what is `alike`. Only what one of these pictures has shown to that very AI since it was last changed (`site.photos/shown.json`) is taken, and only in the AI's zone; what is seen there but too small to be judged (under some 35 pixels each way) is named (`only_small_here`); it is kept in `site.photos/alike.json` with a print of the thing, its heights and its model, so that a later change makes it to be checked again. A post or a pane right before the lens is left out of the 3D on demand (`without`). The photos are those that show the thing whole and unhidden first. What none shows, once every photo that may hold a part of it was drawn in the same way, is told apart until one more is placed; found all the same `without` what hides it, it is to be checked, and shown that way again. The page counts it for the whole plan and for each zone. With `around`, one thing is seen where it stands, with no photo, from the four sides of the plan and from above: a gap under it, or a side in another thing, shows there; `hidden_from` names the sides where something stands before it. `seen_from` gives one large picture instead, from an angle and a width chosen by the AI.
- **A colour is read, never set** (`colour_of` in `look` and `beside`): the mean colour of a rectangle of the photo, in pixels of the photo or of a picture of `look` (`view`), and with `beside` that of the 3D at the same place and how it differs, lighter or darker, warmer or colder. The rectangle is drawn on the picture, which is framed on it. It is said when the colours there are too mixed for a mean to tell anything (`mixed`), and when the 3D shows nothing there, or in a part of it. The colour of the 3D has its light and shade in it, that of the photo the light of that day: the AI compares, it does not copy.
- **A place in the air is measured** by the same point clicked in two photos or more taken from different sides (`measure` with `clicks`): its height above the ground, or its distance to another place, level and up. Photos that do not agree are told (`doubtful`).
- **A note on a thing** (`draw` with `note`): `supposed`, drawn without being seen well enough, or `again`, to be made again, with the reason. It is kept on the element of the site file, `status` lists those of the zone, the page shows them on the plan and in 3D (`?` and `!`, the reason with it). It changes nothing of the thing; `again` counts it as left to check, whatever was said before, until the note is taken off, and the exported file has none. `status` with `about` gives all that is kept about a thing, and what is around it.
- **A thing is put in one go** (`draw` with `middle`; a ground too, whose corners are then truly right, and which keeps the turn of its outline when `front_deg` is not given in the same call): it takes the size told, the one it had, or that of its model, turned to `front_deg`. `tall_m` is from its own foot to its top, and `on` puts that foot on the top of another thing, right under its middle; both are kept as `raise` keeps a height. An outline that changes the shape of the model by more than 15 %, or shrinks it to stay inside, is told (`model_not_as_made`), never set right by itself. For an outline of 4 to 8 corners, `draw` and `status` with `about` say its `sides_m` and `angles_deg`, as they are.
- **A line in the air is followed** in two photos (`measure` with `line`: a leaning trunk, a branch): the clicks of one need not be those of the other. Each sight of one meets the line of the other, and what is kept goes along both without coming back (`net.followed`). The points come back with their height and margin, and as a `bar` of `make_model` takes them. Where the line runs along the sights nothing is made up: those clicks are counted (`clicks_left_out`), and when they are more than half, the pair is refused.
- **The AI fills the catalogue**: `make_model` makes a model for the plan, from nothing or from another (`like`), then changes it part by part (`change`, `add`, `drop`); each answer shows it, with the materials and edges of the page, from four sides, beside its photo (`photo`, `centre`, `wide`), and over the photos where it is already drawn. It is kept in the site file under `things`, taken back with `erase`, and refused with what to set right when it is too heavy or wrong.
- **Several AIs at once**: each gives its short name with every call (`who`). A tool that writes at once runs alone; a long one (`adjust`) puts its result on what the others wrote meanwhile (`site.moved`), and says so (`changed_meanwhile`). `erase` with `back_to` undoes one's own changes only, unless `everyone`. Each AI has a zone (`zones`, kept in `site.photos/zones.json`): there it changes everything, elsewhere nothing. A thing that stands (not a ground nor a building) belongs to the zone its middle is in, and may go beyond the edge by `zone_over_m` (1.6). The first to come has the whole plan, or the zone it says; the others are given theirs by one that is there, as large as its own or smaller, and can only look until then. An AI that only makes objects is given `objects` instead of a zone: it looks at everything, makes models, draws nothing, and its access goes to nobody else; who follows it sees its object, or the photo it looks at, never the plan nor the 3D of the rest. A zone given is always in that of its giver, so that nothing is stuck when one leaves. An AI that has not called for `ai_away_min` (10) has left: its zone is free, and the next AI takes the largest free one. A session that goes on with the work of another gives the same name, and has its zone at once: what a call changed outside is refused, and all of it put back. A name is what an AI says of itself: zones keep AIs that work together out of each other's way, they are no protection against one that lies. The page draws the zones and gives each AI its colour. One button for each shows its zone alone (its object, when it only makes objects), whatever the view; "Follow the AI" then goes where that AI is, until "Stop following": the zone stays. "All of the plan" leaves it.
- **An AI tries something in a copy** (`trial`, `trial.py`): from `start` on, all it does with the same `who` goes into `SITE.photos/trials/N/`, where the whole plan is its zone; the plan does not move, and the other AIs keep working on it. A copy takes little room (an image is a second name of the same file). `update` puts the changes of the trial on the plan as it is now, by the same comparison in three as `adjust` (`site.moved`); what both changed stays as the plan has it, and is told. `report` keeps what was found, `end` erases the copy: nothing goes to the plan by itself, the AI that asked decides. `back`, when an AI asks for it, puts what the trial drew into the plan (things, heights, models) by the same comparison, in its zone of the plan only and as one step to take back; what is out of its zone stays in the trial, and photos, clicks and marks do not come, since an adjustment moves the whole plan. What is new in a copy has an identifier that begins with `tN-`, so that it is never taken for something of the plan. On the page, that AI has a "trial" badge; following it shows its copy (`?trial=N`, which every `GET` takes), with its report once it is written; the page goes from one to the other without loading again (`copyOf`), and each button stays at its place. There is no maximum: each copy at work beside the plan costs about 80 MB for a plan of 470 things, and nothing when it is left alone.
- **Every change of an AI can be taken back**: before each one, the site, the photos, the marks and the heights are kept in `site.photos/steps/`, the last 300 (the setting `steps_kept`), and the answer says how to go back (`undo`). What the tool changed is beside them, compressed (`mine.json.gz`), and a file that did not change since the step before is the same file. An AI whose change was cut short by a stop of the program is told so by `status` (`stopped_halfway`). `erase` with `steps` lists them with the state just before each (photos and marks placed, sure ones, median margin, checks), and `back_to` puts everything back, images included; that is a change too, so it can be taken back. A size common to several marks (as tall, in line) stays for the others when one of them is erased; those that go with it are told. What someone else changed since the AI's steps goes back too: the answer says so (`also_undone`). An image takes no more room: a step holds a second name of the same file, which is replaced and never written over. A photo erased is therefore still on the disk until its step is dropped: delete `steps/` to be rid of it.
- **Nobody's work is overwritten**: `GET /api/live` gives the `version` of the files; a `PUT` with `If-Match: VERSION` is refused (412) when someone else wrote meanwhile. The page then asks which one to keep.

A script can use the same requests as the page, on this machine only:

| Request | What it does |
|---|---|
| `PUT /api/photo/ID` | Keeps an image (JPEG or PNG), upright and without what the phone wrote in it. Answers with its size, `device` and `known` focal length |
| `GET /api/photo/ID` | The image, with an `ETag`: a browser that kept it is told `304` while it has not changed. A proxy in front must pass `ETag` and `If-None-Match` on |
| `GET /api/photo/ID/small`, `/screen` | The same, at most 400 or 2000 pixels wide or high, to be looked at; the image itself without Pillow |
| `GET /api/photo/ID/taken` | The photo as it was taken, while it was set right since; 404 otherwise |
| `POST /api/lens` | Sets a kept `photo` right, with those of its device: `straight`, `upright` (lines of two ends or more), `sure`, `wrong` (numbers of edges found), `kind`, `confirm`, `undo` |
| `GET`, `PUT /api/photos` | The photos: `id`, `name`, `image` (size), `points`, `marks` (`mark`, `image`, `at`, `px`: how many pixels the click is good to), `unseen`, `device`, `known`, `centre`, `lens`, `was` (how it was set right), `settled` (whether its lens is known), `moments` (seconds since 1970) and `joins` of the image of a fixed camera |
| `GET`, `PUT /api/marks` | `marks` (`id`, `name`, `ground`, `sure_m`, `outline`, `check`, `raised`, `height_m`) and `ties` (`kind`: `apart`, `tall`, `level`, `line`, `square` or `camera`; `marks`, `metres`, `sure_m`, `even`, `photo`) |
| `GET /api/site[?has=LOT]` | The plan as it is kept, and its `models` (seen from above, size, name). `has` names the lot of models of that answer: given back, only the models changed since are sent, in `site.things` and `models`, with the `names` of all |
| `GET /api/check` | The same as below, of the plan as it is kept |
| `POST /api/check` | What is wrong with the site sent, and where a person can walk on it; with `photos` beside its parts, also the `step` that is missing first |
| `POST /api/adjust` | Adjusts what is kept, or what is sent; `"control": false` skips the leaving out. Under a minute for thirty photos with two processes (`--workers`). Writes nothing: put back the `photos`, `marks` and `elements` it returns to accept them |
| `POST /api/best` | The images proposed for a `camera`, numbered; with `choice`, takes that one as a photo, or in the place of the image of `photo` |
| `GET /api/best/CAMERA/N` | Image N of those just proposed |
| `POST /api/camera` | Places the `camera` (its name) from a placed `photo`, for an `image` size, a `part` of it, a `range_m`. Writes nothing, unless `keep`. `undo`: puts it back where it was |
| `POST /api/do` | A tool of the AI used by the person: `tool` (`raise`, `erase`), `with` its arguments. Answers as `/api/see`, with the part of each photo a picture shows (`tiles`). Sent nothing, it changes nothing: the page asks so whether a proxy lets it write, and says it only shows when it is refused (403) |
| `POST /api/sharper` | The corner or the edge close to a pixel (`image`) of a `photo`, or null |
| `GET /api/thing/ID` | What the 3D knows of a thing (`high_m`, `margin_m`, `state`), and whether it was `checked` beside a photo: `alike`, `left` or `no_photo` |
| `GET /api/solid.glb` | The plan in 3D, as it was last saved; with `?plan=NAME`, another plan of the same place; with `?zone=WHO`, only what has a part in the zone of that AI |
| `GET /api/solid.png?thing=NAME` | One object alone, as the cards of the 3D objects screen show it: kept in memory until its model changes |
| `POST /api/export` | The site sent, as another program reads it |
| `POST /api/next` | What to do next: `doubtful` clicks, `clicks` to look for (the `most` useful), `shots` to take |
| `GET /api/live?after=N` | The `version` of the files, the number of the last look (`look`), the `step` that is missing first, whether a long calculation runs, and where an AI looked since `N`. With `acted=TIME`, also the tools it called since (`acts`: `tool`, `about`, `took_s`, `error` or what came of it, `on`: the `lines` and `marks` of the plan it is about); `doing`: the one at work. With `given=N`, also the pictures given to an AI since `N` (`n`, `tool`, `about`, `size`, `href`) |
| `GET /api/given/N`, `GET /api/best/given/N` | One of those pictures, while it is kept |
| `GET /api/see?tool=NAME&with=JSON` | What an AI would get from a tool that changes nothing: `told`, and its `pictures` as data URLs. Writes nothing, and is not told to who follows |
| `GET /api/pair.svg?photo=ID&mark=ID[&at=top]` | Where a mark should be in a photo, beside the same mark where it was clicked in others |
| `POST /api/spots` | Clicks on the ground of a laid `photo` (`pixels`, `marks`) to places of the plan: `[x, y, margin]`, or null above the horizon |
| `POST /api/heights` | Keeps a survey of the ground: `grid` (the text of the file), `origin` as for the outlines, `zero` (the height counted as 0; that of `origin.plan` by default). Without `grid`, takes it off |
| `POST /api/aerial` | Where an image from above lies: `image` (its size), `where` (the text of its world file, or its edges), `origin`, `sure_m` |
| `POST /api/outlines` | GeoJSON to marks: `geojson`, `name`, `sure_m`, `origin` (`place`, `plan`, `turn_deg`) |
| `GET /api/shot.svg?photo=ID` | The photo with a grid in pixels, the clicks (green) and where the adjustment puts them (pink), in centimetres; `x`, `y`, `w` for a part |

Choices:

- **One implementation.** The editor is a local web page served by the program itself (`photo-to-plan edit site.json`). The walking model, the camera fit, the ways and the checks are computed by the program itself, not written a second time in the page: what the editor shows is what the program will do.
- **Compatible by construction.** One function says whether a site file is readable (`site.errors`): the editor saves through it, the walking model loads through it. The invented site of `examples/` is a file the editor writes, opened by the tests.
- **Local.** No account, no outside service: the page talks to the program on the same machine only. Photos are kept beside the site file, camera images stay in Frigate; the site file holds positions, not pictures.
- **Named by what things do.** The editor offers an enclosed space, a line nobody crosses, an area to go around, not a wall, a hedge or a flower bed: what a thing is called on one site does not matter, what it does to someone walking does. Its help gives examples.
- **Draw first, then check.** The plan is drawn as the site is, and the walking model is derived from it: nobody has to think like the program while drawing, and the plan stays readable.

## Recording and film

The making of a plan can be recorded, shown again and written to a video (`photo_to_plan/film.py`). It is drawn again from what was done, never captured from a screen, and by the same page that shows the work live.

```mermaid
flowchart LR
  E[Editor at work] -- "record: every second,<br>only reads" --> R[(Recording:<br>actions, states, images)]
  R --> T[What is shown, and when:<br>no idle time, length asked]
  T -- answers as the editor did then --> P[The editor's page,<br>on the clock of the film]
  P -- replay --> B[Browser]
  P -- "film: image after image" --> V[MP4]
```

- **A recording** is a folder: `actions.jsonl` (one action a line with its time `t`: a `look`, an `image`, a `state`, an `act`: a tool that was called), `states/` (the site, the photos and the marks after each change) and `images/` (each image once, and again when it was set right). `record` started again on the same folder goes on with it. What was done before it was started is not in it, except the last places an AI looked at. A recording holds the photos and the plan of the place.
- **Changes less than a second apart** are one state.
- **The length**: each action takes the time the page needs to show it, `--speed` times faster (1.5). When that is longer than `--seconds` (90), changes are shown several at a time and some looks are left out, evenly; the finished plan always comes last. A short work gives a shorter film. The caption tells how long after the start each thing was really done, and the median margin of the marks placed so far, as the adjustment gives it: it is not a measure taken on site.
- **On the plan**, only the views from above are laid under the drawing: dozens of photos taken on foot would hide it.
- **`film`** drives a Chromium or Chrome found on the machine (`--chromium=PATH`) and gives the images to ffmpeg (`--ffmpeg=PATH`), at `--size=1080x1920` and `--fps=25`. `--size=1920x1080` puts the photo beside the plan. The clock of the page waits for each image to be drawn, so a slow machine makes the same film, later: a few minutes for 90 seconds. Linux and macOS only, with `bash`; the Docker image has no browser, so it can `record` and `replay` only.
- **`replay`** answers this machine only, and refuses any change.

## Following the work

The editor is made to work in. `follow` serves another page, made to look at only (`photo_to_plan/follow.py`, `follow.html`): the photo the AI looks at, the same marks on the plan at that moment, and what it did, one line after the other. It has no button that changes anything, and refuses every request that would.

```mermaid
flowchart LR
  E[Editor at work] -- "every second,<br>only reads" --> R[(Recording)]
  R --> F["facts: one state<br>beside the next"]
  F --> P[Page: live, or<br>a moment chosen]
```

- **It is a recording** ([above](#recording-and-film)), told while it is made: started at any time, stopped and started again without touching the editor, and `replay` or `film` read the same folder. `--stopped` shows one without an editor.
- **Nothing is supposed.** Each line comes from what changed between two states (`follow.facts`), from a look, or from what a tool answered. Why a result was put back, or a call refused, is told in the words of the tool, and only when the tool said it. The page cannot know whether an AI thinks or has finished: it says how long nothing has happened. What was done before it was started is not known.
- **An editor before 0.7** does not say which tool is called: only the looks, the changes and the length of the calculations are shown.
- **The plan is drawn by the code of the editor**, taken from its page when it is served: one drawing, not two. The pictures the AI got are shown as it got them, and can be hidden ("Seen by the AI").
- **It answers this machine only**, like the editor. To see it from a phone, put behind it a proxy that knows who asks: it shows the photos and the plan. The images of the linked cameras that the AI looked at, and those of files not added yet, are shown only with `--cameras`; no other image of them is ever given.
- English or French, as the browser asks; `?lang=en` or `?lang=fr` to choose.

## How it is checked

| Level | Proves | Does not prove |
|---|---|---|
| Unit tests on the invented site of `examples/`, invented grounds and photos | The logic, and the figures given here | Anything about real photos |
| A mark known on site and left out of the adjustment (`check`) | How far the photos are from the truth, there | The rest of the plan |

Every threshold is a setting with a default, listed in [`site.py`](../photo_to_plan/site.py); a site file changes the ones it needs. A setting this program does not know is kept, because another program may read the same file; `photo-to-plan check` names it.
