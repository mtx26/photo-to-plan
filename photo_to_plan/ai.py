"""Tools for an AI, over the Model Context Protocol (`POST /mcp` of the editor): it looks and decides, the program does the
geometry and says how sure each place is. What it looks at, clicks and draws shows on the page at the same moment, by itself.

Pictures need Pillow; the rest of the program does not.
"""
import base64
import contextlib
import difflib
import filecmp
import functools
import gzip
import hashlib
import html
import io
import json
import math
import os
import re
import shutil
import statistics
import threading
import time
import types
import unicodedata
from pathlib import Path

from . import beside, compared, holes, lens, materials, net, photos, share, things, trial
from . import site as sitefile
from .ground import Ground
from .walk import between, inside, near, outline

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat
except ImportError:
    Image = None

WIDE = 1200  # pixels of a picture given to the AI
KINDS = ("JPEG", "PNG")  # nothing else is opened, whatever its name
MIXED = 40  # of 255, how far apart the colours of a place are before their mean tells little
VERY_MIXED = "several colours there: their mean may be that of nothing; take a smaller part"
PROOF = 50  # pixels of the photo shown around a click just made, to judge it
PINK, GREEN, BLUE, ORANGE = (230, 0, 122), (48, 209, 88), (100, 210, 255), (255, 159, 10)
PILLOW = "pictures need Pillow: ask the person to run pip install pillow, then to start the editor again"
SHEET = 36  # images on one sheet
SHEETS = 4  # sheets in one answer: a larger folder is looked at in parts
HOLES = 40  # told at once, the largest first
GIVEN = 40  # pictures given to an AI that are kept, the latest, for who follows to see the same
STARTED = time.time()  # nobody is taken for gone just because the program was started again
STANDS = ("line", "closed", "go_around", "covered", "movable")  # what may go a little beyond the edge of a zone
QUICK = ("models", "status", "look", "click", "measure", "known", "erase", "zones", "trial")  # done in seconds: they do not wait behind the long ones
READS = ("models", "status", "look", "above", "compare", "measure", "next", "export", "heights", "beside", "holes", "trial")  # these change nothing of the plan
REMARKS, REMARKS_OPEN = ("wrong", "settled"), 5  # said by an AI of the thing of another, and at most how many wait on one thing
BRIEF = ("known", "click", "draw", "raise", "erase", "make_model", "make_material", "zones", "trial")  # done at once: one after the other when several AIs ask together
CAMERA = ("height_m", "yaw_deg", "pitch_deg", "roll_deg", "focal_px")
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

text, number, yes = {"type": "string"}, {"type": "number"}, {"type": "boolean"}
texts, two = {"type": "array", "items": text}, {"type": "array", "items": number, "minItems": 2, "maxItems": 2}
four = {**two, "minItems": 4, "maxItems": 4}
edges = {"type": "array", "items": {"type": "array", "items": two, "minItems": 2}}
at = {"type": "string", "enum": ["foot", "top", "side", "high"], "description": "foot: a point on the ground (default). high: a point above the ground, said once (corner of a window or of a roof, sill, step): two photos or more find its height; for a low one (sill, step) one photo will do, with its `height_m` in known. top: the top of a post whose foot is this mark. side: the foot of a trunk, a post or the corner of a box is hidden, click its middle, or that edge, at any height: only left from right is told; it replaces the foot, and the foot replaces it"}
place = {"description": 'One of: {"mark": name}; {"plan": [x, y]} in metres, y down; {"photo": name, "image": [x, y]}, a point ON THE GROUND in a placed photo, or {"view": number, "image": [x, y]}, in pixels of that picture of look. A point that is not on the ground, but at a height you know (the edge of a roof, the top of a wall): give `up_m` too', "type": "object",
         "properties": {"mark": text, "plan": two, "photo": text, "image": two, "up_m": {"type": "number", "minimum": -20, "maximum": 100, "description": "Height above the ground there, in metres; the nearer to that of the photo, the less sure"}, "view": {"type": "integer"}}}
airy = {**place, "description": place["description"] + '; {"clicks": [{"photo": name, "image": [x, y]}, {"view": number, "image": [x, y]}, ...]}, a point in the air', "properties": {**place["properties"], "clicks": {"type": "array", "items": {"type": "object", "properties": {"photo": text, "view": {"type": "integer"}, "image": two}, "required": ["image"]}, "minItems": 2}}}
colour_of = {"type": "array", "items": {}, "minItems": 1, "description": "[left, top, width, height] of a part of the photo, in pixels of the full photo, or of the picture `view` of look: its mean colour is told, and the picture is framed on it, whatever `centre` and `wide` say. Or up to ten such parts of one photo, [[...], [...]]: a colour for each"}
of_view = {"type": "integer", "description": "With colour_of, instead of photo: the `view` number of a picture given by look"}
AT = {"foot": None, "high": None}  # how a click on the point itself is kept, on the ground or above it
START = """Photos in, an exact plan out. You recognise things; the program does the geometry and says how sure each place is.
A mark is one exact point (foot of a post, corner of a slab) clicked under one name in several photos: that is what ties them together.
1. status. 2. base: the size of the plan (`extent`), and official files if there are any (outlines, aerial image, heights). 3. add_photos (look with files first, to choose); lens for those it says are not known. 4. look at all the photos (views), then at each place closely (views again, `wide` 100 to 600), and click in those pictures (`view`), many at once: a click read in a whole photo is off by several pixels. The first photo needs three marks whose place is known (base, or known); without any, the corners of a flat thing of known size will do: with known, one at [0, 0], the next at [its width, 0]... 5. adjust after every four photos or so, and look again at what it doubts before clicking on: a wrong name found late has spoilt many clicks. Then next, until the marks are sure. 6. draw on marks; for an object that has a model (models), name it with `thing`, its `middle`, `front_deg` and what it stands `on`: it is then drawn as what it is, in 2D and in 3D. The models are those of this plan: when none is the very object the photos show and it matters, make_model makes it; else keep its plain shape. beside shows the photos beside the 3D: what is drawn is finished once it looks like them. To model an object, its place on the plan is enough: look with `at` shows it from every side, with the scale; measure, then make_model.
Heights and the 3D: heights, then raise, which also tells water below the ground (`deep_m`), a bare tree (part crown, look wood), a frame alone (`open`), hoops from post to post (`part` with `points`) and another season (`plan`). Do it all with the tools, never in the files: the person sees, and can take back, only what goes through them.
When a result is wrong: compare a mark in all its photos, adjust with tries, erase with back_to.
Several AIs can work on one plan at the same time. Give `who` at every call, one short name for you (what you work on: "trees", "house"): the person sees who does what, and going back undoes your own changes only. Each AI has a zone (zones): it changes all it wants in there, and nothing outside, so that adjust, which moves everything, needs the whole plan. The first to come has the whole plan, or the zone it says; it gives the next ones a zone as large as its own, or smaller. To go on with the work of an AI that was stopped, give its name. To try something without touching the plan, trial.
Pixels are those of the full photo, as the ruler of look shows them. Places are [x, y] in metres, y down the plan. Names, not identifiers. Do not guess: a wrong click harms more than a missing one."""


def _tool(use, need=(), /, **has):
    return {"description": use, "inputSchema": {"type": "object", "properties": has, "required": list(need)}}


def _with(kind, told):
    return {**kind, "description": told}


def _list(told, need, /, **has):
    return {"type": "array", "items": {"type": "object", "required": list(need), "properties": has}, **({"description": told} if told else {})}


TOOLS = {
    "status": _tool("The plan as a picture, and the state of the work: how many photos and marks have a place, how sure, the worst of them, what is drawn, and `first`, the step that is missing. Start here.", (),
                    list={"type": "array", "items": {"type": "string", "enum": ["photos", "marks", "drawn", "to_check", "never_compared", "files", "problems"]}, "description": "Instead: all of these one by one, each mark with its place and margin, the things drawn in your zone (identifier: name, middle, model; `about` tells the rest), to_check: those of your zone not yet said like their photo, and those in no photo, never_compared: photo by photo, the parts that show your zone and that nobody has looked at closely beside the 3D, the largest first, to find there what is not drawn, all that is wrong with the plan"},
                    about=_with({**texts, "maxItems": 6}, "Instead: all that is kept about these things drawn, by name (outline with its sides and angles, heights and where they come from, the ground under its middle and the marks that make its height: a bump or a sunken thing often comes from one of them, badly clicked, material, colour, model, note), and what is within a metre of each")),
    "add_photos": _tool("Adds photos. Each is set right: upright, the bend of its lens measured on the straight things it shows and taken out. Answers with what is known of each, and all of them on one picture.", ["files"],
                        files=_with(texts, "Paths of JPEG or PNG files, or of folders"), device=_with(text, "What took them, when the file does not say it: photos of one device share one lens"), from_above=_with(yes, "An aerial view, not taken on foot")),
    "camera_image": _tool("First thing to do for each of the `linked_cameras` of status. Looks through the days recorded for the images in which most can be read: nobody on them, little in front, well lit, sharp. Shows them, the best first; up to two minutes. Image 1 may be put together from several moments (`when`). Look at them, then call again with `choice`: it becomes a photo to click in. With `photo` too, it replaces the image of that photo, whose clicks stay, once checked that the camera did not move.", ["camera"],
                          camera=_with(text, "Its name in Frigate"), choice={"type": "integer", "minimum": 1, "description": "The number of the image to take, among those just shown"}, photo=_with(text, "A photo already taken by this camera, whose image is to be changed")),
    "base": _tool("Lays the sure ground everything grows from, out of official files: outlines of a land registry or a survey (each corner becomes a known mark), an aerial image that comes with its place, the heights of the ground. First, when there is any: sloping ground comes out several times more accurate with an aerial image and heights. `place` and `plan` say once where the plan is; they are kept. In the aerial image, click only what lies on the ground: roofs lean.", (),
                  place=_with(two, "A place in the coordinates of the files: [longitude, latitude], or [east, north] in metres"), plan=_with(two, "The point [x, y] of the plan it falls on"), turn_deg=_with(number, "How much the plan is turned clockwise from north up"),
                  extent=_with(two, "Width and height of the plan, in metres"), outlines=_with(text, "Path of a GeoJSON file"), heights=_with(text, "Path of an ESRI ASCII grid (.asc), in metres"), level=_with(yes, "Without a heights file: false when the ground slopes or has steps, so that the photos find how high each mark is"),
                  aerial=_with(text, "Path of a JPEG or PNG; the world file beside it (.jgw, .pgw, .wld) says where it lies"), edges=_with(four, "[west, south, east, north] of the aerial image, without a world file"), sure_m=_with(number, "How far off the files of this call may be (0.3): one call for each when they differ")),
    "above": _tool("Placed photos seen from right above, side by side at one scale: the same slab or post foot looks alike in all of them. To recognise a point from one photo to another, or to check that photos agree. Only the ground is true: what stands on it leans outwards. With `up_m` in `at`, what lies at that height is true instead: a roof, a deck, the top of a table.", ["at", "wide_m"],
                   at=place, wide_m=_with(number, "Metres shown across: 3 to 10"), photos=_with(texts, "Without it, those that see the place best"), plan=_with(yes, "What is drawn there comes first, seen from right above in the colours of the 3D: does it lie as on the aerial image, and what is missing? What is tall hides what is under it, as on the image")),
    "known": _tool("Says what is known for certain: the place of marks, real sizes (they give the scale). Without anything, lists it. `new_marks` in the answer: names no mark had, a slip perhaps.", (),
                   marks=_list("", ["mark"], mark=text, plan=_with(two, "[x, y] in metres, y down"), sure_m=_with(number, "How far off it may be (0.1; say 0.01 for what was measured with a tape: all margins rest on it)"), outline=_with(text, "Same name for the corners of one shape"), height_m=_with(number, "Its height in metres, without `plan` if that is all you know: of the ground there, or of a point clicked `at` high"),
                               check=_with(yes, "Holds nothing: adjust tells how far off the photos put it (`checks_off_m`), the honest test of the plan"), remove=_with(yes, "Its place is no longer known; the mark and its clicks stay")),
                   sizes=_list("", ["kind", "marks"], kind={"type": "string", "enum": ["apart", "rectangle", "square", "tall", "level", "line", "even", "camera"], "description": "apart: `metres` between two marks. rectangle: four corners in turn of a flat thing on the ground, with its `size` if known (a EUR pallet is 1.2 x 0.8, an A4 sheet 0.297 x 0.21): a corner no photo shows gets its place from the three others. square: a right angle at the second of three marks. tall: posts `metres` high, or equally tall without it. level: as high as each other, whatever that is (the tops of the windows of one floor). line: in line; when two of them have their place, one photo is enough for the others (windows between the corners of their wall). even: in line and evenly spaced. camera: one mark, the lens of the fixed camera that took `photo`, clicked with `at` top in other photos"},
                               marks=texts, metres=number, size=_with(two, "Of a rectangle, in metres: first corner to second, second to third"), sure_m=_with(number, "How far off it may be (0.05)"), photo=_with(text, "Of a camera: its own image"), remove=yes)),
    "look": _tool("A photo, or a part of it enlarged, with a ruler in pixels of the full photo. See it whole, then by parts: `wide` 600 is enough to click, since click answers with each click enlarged; closer for what is far or not sharp. Green: marks clicked, with their gap. Once it is placed, pink rings: where marks not clicked in it should be, to check before naming anything; blue: the plan as it should show. With `files`, looks at files before adding them: several on one sheet, or one closely.", (),
                  photo=text, views={**_list("Several looks in one call, a picture each: all the photos at first, all the places to check later", ["photo"], photo=text, centre=two, wide=number), "maxItems": 10}, files=_with(texts, "Instead of photo: paths of files or folders; nothing is added"), centre=_with(two, "Middle of the part, in pixels of the full photo"), wide=_with(number, "Pixels of the photo shown across"), colour_of=colour_of, view=of_view, bare=_with(yes, "Only the ruler drawn over it"),
                  at=_with(place, "An object there, in the placed photos that show it, from as many sides as there are, the best first: to model it or to measure it. With photo, in that one alone, whatever is drawn before it"), wide_m=_with(number, "With at: metres shown across, the foot of the object in the lower half: half more than its width, or than its height (2)")),
    "click": _tool("Puts marks in a photo. One name for one exact thing (\"fence post 3 from the gate\"), the same in all photos. Answers with each click enlarged, a cross at the exact pixel: look, and click again if it is not right on it. `sharper`, the blue cross: a sharp corner or edge close by, not taken by itself: click again with its `image` only if it is on the very thing you mean, not on its shadow or on one in front. Only what you recognise for certain. For a round thing, standing or flat (trunk, post, pot, round stepping stone), give its `sides`, for a slab its `corners`: the mark is its middle. To draw a slab, give draw its four corners as seen in one placed photo, or make a mark of each. All photos in one call, each click with its `photo`: a picture comes back for each.", ["clicks"], photo=_with(text, "Of all these clicks, when they are in one"),
                   clicks=_list("", ["mark"], mark=text, photo=text, image=_with(two, "[x, y] in pixels of the full photo, decimals allowed; with `view`, in pixels of that picture"), view=_with({"type": "integer"}, "The `view` number of a picture given by look, 1200 pixels wide: all the pixels of this click are then those of that picture. The closer the picture, the more exact the click: never a whole photo"), sides={"type": "array", "items": two, "minItems": 2, "maxItems": 2, "description": "Instead of image: its left and its right edge at the level of the ground, where its foot is widest: halfway between its near and its far edge, not at the near one"},
                                corners={"type": "array", "items": two, "minItems": 4, "maxItems": 4, "description": "Instead of image: the four corners in turn"}, at=at, px=_with(number, "How many pixels it may be off, when it is not sharp"), remove=_with(yes, "All its clicks in this photo, or only the one `at`"), **{"is": _with(text, "Its true name: the click stays where it is and changes name. A row clicked one post too far is set right in one call, all its marks together")}, unseen=_with(yes, "It cannot be seen in this photo: never proposed again"))),
    "compare": _tool("A mark in all the photos where it is clicked: the place on the ground each of them alone gives it, how far that is from the others (`off_m`), and why it has no place if it has none. To find the wrong click. With `photo`: where it should be in that photo (circle), beside where it was clicked in others, at one scale. To find the same thing.", ["mark"], mark=text, photo=text, at=at),
    "lens": _tool("Sets a photo right: what is straight in reality must be straight in it. For a photo whose lens is not known yet, or that still looks bent. Answers with the photo and the edges found in it, numbered: green, they agree on one lens; orange, they do not. Show one to three long straight things by their two ends: the edge between is followed by itself. All photos of the device are set right together, and their clicks follow.", ["photo"], photo=text,
                  straight=_with(edges, "Each: the two ends [x, y] of one long edge straight in reality (roof, wall, kerb), or a few points along it, to about ten pixels"), upright=_with(edges, "The same for edges upright in reality"),
                  sure={"type": "array", "items": {"type": "integer"}, "description": "Numbers of edges found that are straight in reality"}, wrong={"type": "array", "items": {"type": "integer"}, "description": "Numbers of those curved in reality (a path, a branch)"},
                  kind={"type": "string", "enum": ["ordinary", "cylinder", "fisheye"], "description": "When it is known: it stands. cylinder: a panorama or a camera where upright things are straight and level ones bow"},
                  confirm=_with(yes, "Its straight things look straight: take the best lens found, though the lines do not settle it"), undo=_with(yes, "Back to the image as it was taken"), device=_with(text, "What took it, when the file did not say: photos of one device share one lens"), photos=_with(texts, "With device: others taken with it, at the same zoom"),
                  cropped=_with(yes, "Cut out of a larger image: adjust works out the middle of its lens, from six marks or more")),
    "adjust": _tool("Places all photos and marks together, from the clicks and what is known; about a minute for thirty photos. `kept` false: a photo spoils the rest (`looks_like`: names it seems to mix up), or the clicks move what is known for certain (`known_moved`); set that right and adjust again. `known_contradicted`: a size or an alignment told that the photos do not follow (`found_m`): check it first. `put_aside`: photos that contradict the others, left out; correct their names. Margins (+-) are between marks of the plan; `whole_plan_may_be_off_m`: how far all of it may be shifted or turned together, which no photo tells, only a surer known place: say both. `gaps`: 1 or less is good, above 3 something is wrong. `doubtful`: clicks to look at again; with `is`, the mark it looks to be: look, and if so click both again under their right names. `things_moved`: things drawn that followed their marks, and how far. `margins_worse`: what makes marks less sure than before. `hang_on`: what many unsure marks hang on; check it first, then tie them to something else (a photo, a size). `only_lack_a_photo`: one more photo makes them sure. `photos_held_in_line`: click a mark away from that line. With `tries`, compares what other choices would give, and keeps nothing.", (), anyway=_with(yes, "Keep the result even so"), only=_with({**texts, "minItems": 1}, "Names of photos to place on the marks as they are, in a few seconds: neither the plan, nor a mark, nor another photo moves. For photos added once all the rest is sure"),
                    tries=_list("Each is one change, all else as it is; told beside `as_is`. The better one has smaller checks_off_m and gaps. How sure the marks become is not told: only adjust itself works it out (`margins_worse`), and undo goes back", (), without=_with(texts, "Photos or marks left out"), without_known={"type": "array", "items": texts, "description": "Each: one mark, whose known place is left out; or several, and the known sizes between them are"}, clicks=_list("", ["photo", "mark"], photo=text, mark=text, at=at, **{"is": _with(text, "The mark it would be instead; without it, the click is left out")}),
                                lens=_list("", ["photo"], photo=text, kind={"type": "string", "enum": ["ordinary", "cylinder", "fisheye"]}, alone=_with(yes, "A lens of its own, no longer that of its device")))),
    "next": _tool("What is most useful to do now: `first`, the step that is missing; `doubtful` clicks to look at again; `clicks`, marks to find in photos that should show them (compare, then click); `shots`, photos to take: where to stand, which mark to aim at, what to keep in the picture, and what it brings."),
    "measure": _tool("The distance between two places, with its margin; or how high one place is, alone. A place in the air (the top of a pot, the end of a branch) is told by `clicks`: the very same point in two photos or more, taken from different sides. With `line` alone: a whole line in the air (a leaning trunk, a branch, a cable, the ridge of a tarpaulin), followed in two photos taken from different sides, five to fifteen clicks in each, not the same ones: all its points with their height, and `from_its_low_end`, ready for the `points` of a `bar` of make_model.", (), a=airy, b=airy,
                     line=_list("The same line, in two photos", ["points"], photo=text, view={"type": "integer"}, points={"type": "array", "items": two, "minItems": 2, "description": "Pixels along it, from one end to the other"}),
                     pairs={**_list("Several at once, each its own a and b, or a alone: `measures` answers them in the same order", ["a"], a=airy, b=airy), "maxItems": 20}),
    "holes": _tool("Finds the holes in the ground of your zone: places where nothing is drawn and the void is seen in 3D, from a strip of 3 cm between two grounds to a corner nobody drew, each with its middle, its size and what is beside it, numbered in red on a picture; and `slits`, where the ground itself comes apart (a fault of the program: tell the person). Also `floating`: each thing, or separate piece of a model, that rests on nothing and touches nothing, with the gap below it in centimetres and what is there (what really hangs is right so); `buried`: each thing, or separate piece, with more than half of its height, and more than 5 cm, below the ground drawn there, with how deep its foot is, how much of its height is hidden and under what (a stone may be set so on purpose); `crossing`: two things that share more than 5 cm of room, with how much (leaves, wire mesh, soil, and what is under a roof or in a building are left out). Of `floating` and `buried`, a thing has one line, that of its worst piece, and `pieces` tells how many are so; `not_listed` counts what is past the first 40 of each list. These are told, never corrected: compare with the photos, then raise or move what is wrong. The person sees the holes in red. Look at the photos for what is there, then draw it, or move the edges that should touch: do not lay a ground just to hide the void. Call it when the grounds are drawn, and before you say that the zone is done", (),
                   everywhere=_with(yes, "On the whole plan, not in your zone only"), about=_with({**texts, "maxItems": 12}, "Only around these things, up to half a metre from them, wherever they are: much quicker after a change to one or a few")),
    "beside": _tool("Photos beside the 3D of the plan seen from the same place, through the same lens: does what is drawn look like what is there? Shape, size, height, colour, which way it faces, what is missing. Each picture says what it `shows`. Set right what differs, look again, then give the names of what looks like its photo in `alike`: the person sees what is left to check. Only what a picture has shown since it was last changed is taken, and what changes later is to be checked again. A zone is finished when nothing of it is left.", (),
                    things=_with({**texts, "maxItems": 4}, "Names of things drawn, each from up to three sides; without anything, those left to check that come first"), around=_with(text, "The name of one thing drawn, to turn around it where it stands: the 3D alone, from its four sides and from above, with what is beside it. Does it float, sink, go into another one, face the right way, where no photo shows it?"),
                    seen_from={"type": "object", "required": ["turn_deg", "up_deg"], "properties": {"turn_deg": _with(number, "0 from the bottom of the plan, 90 from its right, 180 from its top, 270 from its left"), "up_deg": {"type": "number", "minimum": 0, "maximum": 89, "description": "How high above the horizon"}, "wide_m": {"type": "number", "exclusiveMinimum": 0, "maximum": 100, "description": "Metres of the place that the picture shows across: small to come near, large to see what is around. Without it, the thing fills most of it"}}, "description": "With around, one large picture from where you choose, instead of the five"}, photo=_with(text, "Or a photo, all that it shows at once"), views={**_list("Several photos, or parts of them, in one call, a picture each, worked out together: what you changed seen from several sides", ["photo"], photo=text, centre=two, wide=number), "maxItems": 4}, off_subject={"type": "boolean", "description": "With photo, centre and wide: true, nothing of this part is to be drawn (sky, far beyond the place), and status, never_compared, no longer lists it; false: it is after all"}, centre=_with(two, "Middle of the part shown, in pixels of the full photo"), wide=_with(number, "Pixels of the photo shown across"), colour_of=_with(colour_of, colour_of["description"] + ". The colour of the 3D at the same place comes with it, and the gap between both"), view=of_view, outline={**_list("With photo: the 3D outline of these things, four at most, is traced on the photo in pink. With `box`, what is read in the photo, how far the 3D is from it is told: width, height and each side, in pixels, per cent and centimetres. Measure so before saying alike", ["thing"], thing=text, box=_with(four, "[left, top, width, height] of all of it as the photo shows it, in pixels of the full photo: read it in the photo (look), not in the 3D")), "maxItems": 4},
                    without=_with(texts, "Things left out of the 3D: a post, a pane or a wall right before the lens, that hides there what the photo shows. With `photo`, also for a thing said to be in no photo when one does show it"), alike=_with({**texts, "maxItems": 4}, "Names of things that look like their photo, four at most: said once you have seen each closely (`things` comes as close as it can; seen small in a whole photo is not enough), nothing is drawn. `kept_seen_in` tells the photos that showed it to you. `shows` and `only_small_here` are worked out from the 3D: check that the photo itself shows the thing, neither hidden nor blurred"), plan=_with(text, "Another plan of the same place, in summer for instance, to look at only: a wrong name tells which there are")),
    "draw": _tool("Draws things on the plan, or draws them again when their name exists: one name for each thing. A point on a mark follows it when it moves, even one known, by a centimetre or so; for corners known exactly give `plan`. Answers with the margin of each point, and what is wrong with these things, such as a narrow gap or overlap left between two grounds side by side. Buildings first: what they hide is then no longer proposed by next and look. An object that has a model (`thing`) comes back pictured in 3D and over the photos.", ["things"], things=_list("Of a thing already drawn, only what changes is needed: its points stay when none are given", ["name"], name=text,
                  rename=_with(text, "Its new name, when it is drawn already and `name` is the one it has, or its identifier: all the rest is kept, its height too"),
                  thing=_with(text, "What it is, by the name of its model, when one fits (models shows them): " + ", ".join(sitefile.THINGS) + ", or a model of this plan. On closed or go_around only, its outline being the size of the object. none: takes its model off"),
                  note={"type": "object", "required": ["is"], "properties": {"is": {"type": "string", "enum": [*sitefile.NOTES, "none", *REMARKS]}, "why": text, "photo": text, "at": two, "n": {"type": "integer", "minimum": 1}}, "description": "A mark on it that the person sees, and status lists. supposed: drawn without being seen well enough; again: to be made again, or said alike by mistake: it counts as left to check until the note is off; with `why`, short. none: takes it off, once it is settled. On a thing that is not yours, which stays as it is: wrong, what you find wrong in it, with `why` and the `photo` that shows it, `at` [x, y] there in pixels of the full photo; the AI whose thing it is gets it with its next answer, and the person sees it. That AI sets it right, then gives settled, with `n`, `why` (what it did) and the `photo` it checked it in. These two go alone, with `name`"},
                  middle=_with(place, "Instead of points, for a thing, a slab, a terrace, a building, or one drawn already: the middle of it. It takes the size of its model, `size_m` when given, or the size it had, turned to `front_deg`, any angle: a true rectangle"),
                  size_m={"type": "array", "items": number, "minItems": 2, "maxItems": 2, "description": "With middle: [its length across, seen from its front, and its depth], in metres. Without `front_deg`, the length goes along x"},
                  tall_m=_with(number, "How tall it is, from its own foot to its top: raise is not needed then. Read it (measure, raise by clicks), never guess"),
                  on=_with(text, "The name of what it stands on (a table, a low wall, a slab): its foot is put on top of that, right under its middle"),
                  front_deg=_with(number, "Where the front of that model looks: 0 along x, 90 down the plan, 180, 270. For a ground, where its paving looks, any angle: rows of setts go across that, boards along it (90 when not told); its outline only turns when `middle` is given too"),
                  walk={"type": "string", "enum": [*sitefile.WALKS, "none"], "description": "When who walks there does otherwise than `does` tells. free: under the crown of a tree, whose outline is wide; closed: nobody goes; none: as usual again"}, colour=_with(text, "The colour its material has there, as #2f3b2c, when the usual one is too light or too dark: its texture stays. On a model whose parts have colours of their own, that of its largest part. none: the usual one"), material=_with(text, "What it is made of, by the name of a material of this plan (make_material makes them), on all that is of its main material: a ground, a wall, a model. Told again with another `look`, or none, it is taken off"), pieces={"type": "object", "properties": {"size_m": {"type": "array", "items": number, "minItems": 2, "maxItems": 2, "description": "Of one: [along its row, across it], in metres"}, "joint_m": _with(number, "How wide a joint is"), "joint": _with(text, "Its colour, as #2a2a28")}, "description": "Of a ground that looks setts or paving: its pieces, when they are not of the usual size (setts 0.24 x 0.18, paving 0.8 x 0.8). Measured, or counted along a known length. `colour` stays that of the whole, joints included. {}: the usual ones"}, see_through={"type": "boolean", "description": "Whether a camera sees through it, when that is not as usual"},
                  does={"type": "string", "enum": ["enclosed", "line", "closed", "go_around", "covered", "ground", "movable", "opening"], "description": "enclosed: a building; line: fence, wall; closed: nobody walks through (hedge, big furniture); go_around: flower bed, pond; covered: a roof on posts of its own, drawn at its corners (carport, pergola); a roof that only goes beyond the walls of a building is part of that building, not a thing to draw; ground: lawn, path, terrace; movable: parked cars, chairs; opening: a door or a gate in a line or an enclosed outline: its two sides, or its middle and `width_m`"},
                  roof_to=_with({"type": "array", "items": place, "minItems": 4, "maxItems": 4}, "For a building whose roof goes beyond its walls: the four corners of all the roof, in turn (marks clicked `at` high). points stay those of the walls"),
                  roof=_with({"type": "string", "enum": list(sitefile.ROOFS)}, "With roof_to: its form (gable: two slopes)"),
                  panels_off=_with({"type": "array", "items": two}, "Solar panels to take off the roof of a building, nothing else of it changing: a place [x, y] on each field of them, or [] for all"),
                  over=_with(text, "For a ground: the name of the ground it goes over where both lie"), under=_with(text, "The same, for the ground that goes over it. Without these, what is drawn last goes over"),
                  points={"type": "array", "items": {**place, "description": place["description"] + '. {"along": name}, between two points: from one to the other the edge is that of this thing drawn, the shorter way round, and both points are brought onto it. No gap nor overlap is left between them', "properties": {**place["properties"], "along": text}}}, round={"type": "string", "enum": ["ellipse", "circle"], "description": "The points are on the edge of a round thing, spread round it: five for an ellipse, three for a circle; or one point, its middle, and `width_m`"}, look={"type": "string", "enum": list(sitefile.LOOKS)}, width_m=_with(number, "Of an opening told by its middle (0.9), or across a round thing told by its middle"))),
    "camera": _tool("Places a fixed camera of the plan from its image, a photo clicked and adjusted. Answers with its place, how far off each figure may be (`margin`), and `left_out_px`: how far the image shows a mark from where all the rest puts it, the honest measure; good when about 1. `look_again`: clicks to check; `find`: marks to click in this image to hold it better; `bare`: parts of it nothing holds. `shown_in`: photos where the camera itself should be seen: click its lens there (`at` top) as a mark, say so with known (kind camera), adjust; `outside` then says how far apart the two are. Not kept while a click is doubtful, unless `anyway`.", ["camera"],
                    camera=_with(text, "Its name on the plan; for a new one, the name the program that reads the images gives it"), photo=_with(text, "Its image, an adjusted photo"), image={"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 2, "maxItems": 2, "description": "Width and height of the image people are detected in, when it is not the one clicked"},
                    part=_with(four, "When that image shows only a part of the photo: [left, top, width, height] of this part, in pixels of the image as the camera gave it"), range_m=_with(number, "How far it sees people, in metres"), anyway=_with(yes, "Keep it even so"), undo=_with(yes, "Back where it was before")),
    "export": _tool("The plan as the file another program reads, such as footprint-map, which follows people with these cameras. Names the cameras that are not fitted."),
    "zones": _tool("Which AI works where, when several share the plan. Without anything, lists the zones, who is at work, and the zones left free by an AI that no longer calls: the next one to come takes the largest. An AI gives others a zone as large as its own, or smaller: there they can change everything, elsewhere nothing; what stands with its middle there may go a little beyond the edge. It can make its own smaller too.", (),
                   set=_list("", ["who"], who=_with(text, "Its short name, the one it gives with each call"), zone=_with({"type": "array", "items": two, "minItems": 3, "maxItems": 100}, "The outline of its zone, [x, y] in metres"), whole=_with(yes, "The whole plan again, instead of a zone"), things=_with(texts, "Names of things drawn that you may change: they are its own from now on, wherever they stand, and nobody else's, not even in the zone that holds them; it may move them within your zone or its own. Alone, or with a zone. Give your own name to take back what stands in your zone"), objects=_with(yes, "Instead of a zone: it makes objects and materials (make_model, make_material), looks at everything and draws nothing. Who follows it sees its object, or the photo it looks at, never the plan")),
                   remove=_with(texts, "Names to take off the list, of AIs that will not come back: what they drew stays. Theirs must be as large as your zone, or smaller")),
    "trial": _tool("To try something (materials, another way to draw a place) without touching the plan. `start`: a copy of the plan is yours, and from then on all you do with the same `who` goes into it, all of it being your zone; the plan does not move, and the person sees you at work with a trial badge. When done, `report` what you found, and tell the AI that asked for it: it decides what to do in the plan, nothing goes there by itself: `back` puts there what you drew, when you are asked to or your zone is yours to draw. Without anything: the trials with their reports, what yours changed, and what of it `back` would leave in the trial, with the reason (`back_would_leave`): look before back, or a thing can come without its other half.", (),
                   start=_with(yes, "A copy of the plan as it is now, for you"), update=_with(yes, "Your copy brought up to date: the plan as it is now, with your changes on it. `plan_stands`: what both changed, left as the plan has it. The steps before this can no longer be taken back"),
                   back=_with(yes, "What you drew in your trial goes into the plan: things, their heights, models, in your zone of the plan only. What others changed meanwhile stays as they left it (`plan_stands`), and what is out of your zone stays in the trial. Look at it first (beside)"),
                   report=_with(text, "What the trial showed, in short: kept with it"), end=_with(text, "The `who` of the trial to end, when its report was read: its copy is erased for good, and that AI works on the plan again. Yours, or any when your zone is the whole plan")),
    "erase": _tool("Takes a thing off the plan, a photo with its clicks, or a mark with all its clicks. Or goes back: all is kept before each change, and `back_to` puts plan, photos and marks as they were then; that can be taken back too.", (),
                   name=text, names=_with(texts, "Several at once, in one step to take back; when one is wrong, none is taken off"), back_to={"type": "integer", "description": "The step that `undo` of an answer gives, or `steps`"}, everyone=_with(yes, "With back_to: undoes what the others changed since then too. Ask the person first"), steps=_with(yes, "Lists the changes that can be taken back, with the state just before each")),
}
# What to do about an error told by the rest of the program, by the words it holds.
ADVICE = {"do not hold the photo": "click more: each photo needs three marks or more, not in line, that have a place or that other photos show too",
          "no photo can be placed": "give the place of three marks of one photo with known, or lay outlines with base, and click them",
          "accept the result first": "call adjust; when it answers kept false, set right what it tells",
          "is outside this photo": "compare without photo shows where it was clicked",
          "is not in the image": "pixels are those of the full photo, as the ruler of look shows them",
          "on the edge of one round thing": "give more points, all round it, or draw its corners without round",
          "not a photo that can be read": "a JPEG or a PNG is needed",
          "no mark ": "status with list marks gives their names"}


JSON_IS = {"string": str, "object": dict, "array": list, "number": (int, float), "integer": int, "boolean": bool}


def _is(v, kind):
    return isinstance(v, JSON_IS[kind]) and isinstance(v, bool) == (kind == "boolean")


def _read_as(v, s):
    """The same argument, read from its JSON when text came for something else: a program that learnt the tools before an option was added
    sends that option as text. What is not of the kind expected stays the text it is, and is refused as such; a name is never read."""
    kind, one = s.get("type"), s.get("items", {}).get("type")
    if not isinstance(v, str) or kind in (None, "string"):
        return v
    try:
        told = json.loads(v)
    except (ValueError, RecursionError):
        return v
    if kind == "array" and one == "string":  # a name alone may look like a list
        return told if isinstance(told, list) and all(isinstance(o, str) for o in told) else v
    return told if _is(told, kind) or kind == "array" and one == "object" and isinstance(told, dict) else v


def _listed(v, s):
    """The same argument, one thing given alone where several may be being a list of one, and text read where something else is expected."""
    v = _read_as(v, s)
    if s.get("type") == "array":
        v = [v] if isinstance(v, {"string": str, "object": dict}.get(s["items"].get("type"), ())) else v
        return [_listed(o, s["items"]) for o in v] if isinstance(v, list) else v
    has = s.get("properties", {})
    return {k: _listed(o, has[k]) if k in has else o for k, o in v.items()} if isinstance(v, dict) else v


def _wrong(v, s, name):
    """What is wrong in an argument, from what its tool says of it: a word misspelt must not be passed in silence."""
    kind = JSON_IS.get(s.get("type"))
    if kind and not _is(v, s["type"]):
        return f"{name}: {s['type']} expected"
    if kind in (int, (int, float)) and not abs(v) <= 1e12:  # no pixel, metre or map coordinate is that large; drawing would fail on it
        return f"{name}: too large a number"
    if (low := s.get("minimum", s.get("exclusiveMinimum"))) is not None and (v < low or v == low and "minimum" not in s or v > s.get("maximum", math.inf)):
        return f"{name}: {low if 'minimum' in s else f'above {low}'}{f' to {top}' if (top := s.get('maximum')) else ' or more' if 'minimum' in s else ''} expected, not {v:g}"
    if "enum" in s and v not in s["enum"]:
        return f"{name}: one of {', '.join(s['enum'])}"
    if kind is dict and "properties" in s:  # else the tool itself says what it may hold
        has = s["properties"]
        if more := [k for k in v if k not in has]:
            goes = next((f"; {k} is a {p}: {json.dumps({p: k})}" for k in more for p, o in has.items() if k in o.get("enum", ())), "; compare shows a mark closely, in each photo" if name == "look" and "mark" in more else "")
            return f"{name}: no {', '.join(more)} here; there is {', '.join(has) or 'nothing to give'}{goes}"
        if lack := [k for k in s.get("required", ()) if k not in v]:
            return f"{name}: {', '.join(lack)} missing"
        return next((e for k in v if (e := _wrong(v[k], has[k], k if name in TOOLS else f"{name}.{k}"))), None)
    if kind is list:
        low, high = s.get("minItems", 0), s.get("maxItems", math.inf)
        if not low <= len(v) <= high:
            return f"{name}: {low if low == high else f'{low} or more' if len(v) < low else f'{high} or fewer'} expected, not {len(v)}"
        return next((e for n, o in enumerate(v) if (e := _wrong(o, s["items"], f"{name}[{n}]"))), None)


def _asked(name, asked):
    """The arguments of a tool, checked: what is given as null is not given."""
    if isinstance(asked, dict):
        asked = _listed({k: v for k, v in asked.items() if v is not None}, TOOLS[name]["inputSchema"])
    if e := _wrong(asked, TOOLS[name]["inputSchema"], name):
        raise ValueError(e)
    return asked


def _advised(e):
    said = f"missing: {e}" if isinstance(e, KeyError) else str(e) or type(e).__name__
    return "; ".join([said, *(do for words, do in ADVICE.items() if words in said)])


SHOWS = ("models", "look", "above", "compare", "measure", "heights")  # what the page asks to see what an AI would: they write nothing, not even what was seen, and read no file
DOES = ("raise", "erase")  # what the person does on the page with the tool of the AI


def shown(h, name, asked, does=()):
    """A tool asked by the page itself, to look only unless it is one of `does`: the answer and the very pictures an AI gets,
    with the part of each photo they show (`tiles`). Nobody follows it."""
    if name not in (*SHOWS, *does) and (name, asked) != ("erase", {"steps": True}) or "files" in asked:
        raise ValueError(f"the page does not show {name}")
    h.quiet, h.who = [], "the page"
    out = _done(h, name, _asked(name, asked))
    return {"tiles": [{"photo": o["id"], "tile": o["tile"]} for o in h.quiet if "tile" in o], "told": [o for o in out if o.get("type") != "image"], "pictures": [f"data:{o['mimeType']};base64,{o['data']}" for o in out if o.get("type") == "image"]}


def answer(h, b):
    """One message of the protocol; `h` is the request of the editor. None: nothing to answer."""
    if not isinstance(b, dict) or "id" not in b:
        return None
    ask, p = b.get("method"), b["params"] if isinstance(b.get("params"), dict) else {}
    if ask == "initialize":
        r = {"protocolVersion": p.get("protocolVersion") if p.get("protocolVersion") in VERSIONS else VERSIONS[1], "capabilities": {"tools": {}}, "serverInfo": {"name": "photo-to-plan", "version": "1"}, "instructions": START}
    elif ask == "ping":
        r = {}
    elif ask == "tools/list":
        # a program may send those that only read several at once, instead of one after another: not `beside`, which keeps what was seen, nor `trial`
        r = {"tools": [{"name": k, **v, **({"annotations": {"readOnlyHint": True}} if k in READS and k not in ("beside", "trial") else {})} for k, v in TOOLS.items() if k != "camera_image" or h.frigate]}
    elif ask == "tools/call" and isinstance(p.get("name"), str) and p["name"] in TOOLS:
        try:
            asked = _asked(p["name"], p.get("arguments") or {})
            h.who = " ".join(str(asked.pop("who", "")).split())[:24]
            if p["name"] not in ("trial", "zones") and (n := _trial_of(h, h.who)):  # all it does goes into its copy; who works where is of the plan
                h.enter(n)
            out = h.timely(p["name"], {**asked, "who": h.who}, lambda: _noted(h, p["name"], asked))
            if out[0].get("type") != "image" and (said := _remarks_for(h)):
                out = [{**out[0], **said}, *out[1:]]
            r = {"content": [{"type": "text", "text": json.dumps(o, ensure_ascii=False)} if o.get("type") != "image" else o for o in out]}
        except (ArithmeticError, AttributeError, IndexError, KeyError, OSError, StopIteration, TypeError, ValueError) as e:  # told to the AI, which can set it right
            r = {"content": [{"type": "text", "text": _advised(e)}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": b["id"], "error": {"code": -32601, "message": f"no {ask} {p.get('name', '')}"}}
    return {"jsonrpc": "2.0", "id": b["id"], "result": r}


SAID = ("kept", "why", "known_contradicted", "lens_looks", "known_moved", "put_aside", "odd", "row_may_be_shifted", "sure", "to_confirm", "gaps", "erased", "from")  # of an answer: why the work goes as it does


def _given(h, name, about, out, files):
    """The pictures of an answer, kept for who follows. Those of cameras and files not chosen yet stay under the address of those images."""
    said = {}
    for o in out:
        if o.get("type") != "image":
            said = o
            continue
        data = base64.b64decode(o["data"])
        with h.giving:
            n = max(int(time.time()), h.given[-1]["n"] + 1 if h.given else 0)
            h.given.append({"n": n, "t": round(time.time(), 2), "tool": name, **({"who": h.who} if h.who else {}), "about": [said["photo"]] if name == "look" and "photo" in said else about[:12], "size": Image.open(io.BytesIO(data)).size,
                            "href": f"/api/{'best/given' if name == 'camera_image' or files else 'given'}/{n}", "data": data})
            del h.given[:-GIVEN]


def _shown_on_plan(name, b, out):
    """What a tool that gives no picture is about, for who follows to see it on the plan: lines between marks or places, and marks."""
    if name == "known":
        L = [{"between": o["marks"], **({"said": f"{o['metres']} m"} if o.get("metres") else {})} for o in b.get("sizes") or [] if o.get("marks")]
        return {"on": {"lines": L[:12], "marks": [o["mark"] for o in (b.get("marks") or [])][:40]}} if L or b.get("marks") else {}
    if name == "measure" and "line" in out:
        L = [p["at"] for p in out["line"]]
        return {"about": [q["photo"] for q in b["line"] if "photo" in q], "on": {"lines": [{"between": [p, q]} for p, q in zip(L, L[1:])], "marks": []}}
    if name == "measure" and (L := [o for o in out.get("measures", [out]) if "b" in o and isinstance(o["a"], list)]):
        return {"on": {"lines": [{"between": [o["a"], o["b"]], "said": f"{o['metres']:.2f} m" + (f" +-{o['margin_m']}" if o.get("margin_m") is not None else "")} for o in L], "marks": []}}
    if name == "next":
        return {"on": {"lines": [], "marks": list(dict.fromkeys(o["mark"] for k in ("doubtful", "clicks") for o in out.get(k) or [] if isinstance(o, dict) and "mark" in o))[:40]}}
    if name == "add_photos":
        return {"about": [o["name"] for o in out["added"]][:12]}
    return {}


def _noted(h, name, b):
    """A tool at work, told to who follows (`/api/live`): what it is about and, once done, how long it took and what came of it."""
    about = list(dict.fromkeys(str(v) for o in [b, *(o for k in ("views", "clicks", "things", "more") for o in b.get(k) or [] if isinstance(o, dict)), *({"name": o} for k in ("things", "names") for o in b.get(k) or [] if isinstance(o, str))] for k in ("photo", "mark", "name", *(() if name == "draw" else ("thing",)), "camera") if (v := o.get(k))))
    now, came = {"tool": name, "since": time.time(), **({"who": h.who} if h.who else {}), **({"about": about[:200]} if about else {}), **({"tries": len(b["tries"])} if b.get("tries") else {})}, {}
    h.doing.append(now)
    try:
        out = _done(h, name, {k: v for k, v in b.items() if k != "beside" or name not in LOOKS_AFTER})
        if name in LOOKS_AFTER and b.get("beside"):
            try:
                out = [*out, *solid_ai._beside(h, b["beside"])]
            except (ArithmeticError, LookupError, OSError, TypeError, ValueError) as e:  # what was drawn stays
                out = [*out, {"beside": f"what you gave is kept, only this view failed: {e}"}]
        elif name in LOOKS_AFTER and (name != "make_model" or "drawn_with_it" in out[0]) and any(map(photos.laid, photos.load(h.path_of_site))):  # who learnt the tools before `beside` was added does not know it
            out = [{**out[0], "next_time": "`beside` {photo, centre, wide} in this same call shows the change beside its photo at once"}, *out[1:]]
        came = {**{k: out[0][k] for k in SAID if k in out[0]}, **_shown_on_plan(name, b, out[0])}
        _given(h, name, came.get("about", about), out, "files" in b)
        return out
    except (ArithmeticError, AttributeError, LookupError, OSError, StopIteration, TypeError, ValueError) as e:
        came = {"error": str(e) or type(e).__name__}
        raise
    finally:
        h.doing.remove(now)
        t = time.time()
        h.acts.append({"t": max(t, h.acts[-1]["t"] + 1e-4) if h.acts else t, "took_s": round(t - now["since"], 1), **{k: v for k, v in now.items() if k != "since"}, **came})
        del h.acts[:-2000]


# --- what is kept before each change, to go back to it

def _files(h):
    """The files that hold the work, each under the name it has in a step."""
    site, folder = Path(h.path_of_site), photos.folder(h.path_of_site)
    try:
        with os.scandir(folder) as L:  # each look at the disk makes a call wait for all the others at work: one for the folder, not one for each photo
            names = [o.name for o in L if o.is_file()]
    except (FileNotFoundError, NotADirectoryError):
        names = []
    return {**({"site.json": site} if site.is_file() else {}), **{f"site.photos/{n}": Path(folder, n) for n in names if not n.endswith(".new") and n not in ("zones.json", "lent.json", "remarks.json", "alike.json", "shown.json", "compared.json")}}  # who works where, what was looked at, checked and said of it, are no change of the plan


def _same(a, b):
    """One file in the place of another. An image is never written over, only replaced: a second name for it is enough, and takes no room."""
    b = Path(os.path.realpath(b))  # through a link, the file it points to
    if b.exists() and os.path.samefile(a, b):
        return
    new = b.with_name(b.name + ".new")
    new.unlink(missing_ok=True)
    try:
        if a.suffix == ".json" or b.suffix == ".json":
            raise OSError
        os.link(a, new)
    except OSError:  # or no second name on this disk
        shutil.copy2(a, new)
    os.replace(new, b)


KEPT = (("the plan", "site.json"), ("the photos and their clicks", "site.photos/photos.json"), ("the marks", "site.photos/marks.json"), ("the materials", "site.photos/materials.json"))


def _now(h):
    """What the work is, file by file, to know later whether someone else changed it."""
    files = _files(h)
    return {what: hashlib.sha1(_bytes(files[k])).hexdigest() for what, k in KEPT if k in files}


def _done(h, name, b):
    """A tool at work. When it changes something, what was there before is kept, and its answer says how to go back."""
    if name == "draw" and (notes := [t["note"] for t in b["things"] if "note" in t]):
        if any(n["is"] in REMARKS for n in notes):
            return _remark(h, b)
        if any({"photo", "at", "n"} & set(n) for n in notes):
            raise ValueError("photo, at and n go with a note that is wrong or settled; nothing was drawn")
    if name in READS and not b.get("back") or b.get("steps") or name == "zones" and not (b.get("set") or b.get("remove")):
        return globals()["_" + name](h, b)
    if h.quiet is None:  # what the person does on the page has no zone
        with h.lock:
            _place(h, name)
    if (zone := _zoned(h).get(h.who)) == [] and not (name in ("draw", "raise", "erase") and any(o["to"] == h.who for o in getattr(zone, "lent", {}).values())) and name not in ("make_model", "make_material", "zones", "trial") and not b.get("back_to"):
        raise ValueError(f"{h.who} makes objects and draws nothing ({name}): ask the AI whose zone holds the place; nothing was changed")
    if _zoned(h).get(h.who) and name not in (*BRIEF, "add_photos") and not (name == "adjust" and b.get("tries")):
        raise ValueError(f"{name} changes the whole plan, which is larger than the zone of {h.who}: ask an AI whose zone is the whole plan; nothing was changed")
    with h.lock if name in BRIEF else contextlib.nullcontext():
        out = _kept(h, name, b)
    if not callable(out):
        return out
    try:  # what it answers takes longer than what it wrote: the others need not wait for it
        return out()
    except (ArithmeticError, LookupError, OSError, TypeError, ValueError) as e:
        raise ValueError(f"what you gave is kept, only its answer failed: {e}") from e


def _kept(h, name, b):
    began = time.time()
    steps, stamp = Path(photos.folder(h.path_of_site), "steps"), lambda: {n: _bytes(p) if n.endswith(".json") else name in BRIEF and name != "erase" or p.stat().st_mtime_ns for n, p in _files(h).items()}  # each look at the disk makes a call wait for all the others at work: none for the images where the tool changes none
    with h.lock:
        old = sorted(steps.glob("[0-9]*"))
        n = int(old[-1].name) + 1 if old else 1
        to = steps / f"{n:06}"
        (to / "site.photos").mkdir(parents=True)
        for k, p in _files(h).items():
            if k.endswith(".json") and old and (had := old[-1] / k).exists() and filecmp.cmp(had, p, shallow=False):
                with contextlib.suppress(OSError):  # the steps are never written over: what did not change is one file for all of them
                    os.link(had, to / k)
                    continue
            if not k.endswith(".json"):
                with contextlib.suppress(OSError):  # nothing is there yet: straight away
                    os.link(p, to / k)
                    continue
            _same(p, to / k)
        (to / "about.json").write_text(json.dumps({"before": " ".join([name, *(str(b[k]) for k in ("name", "photo", "camera", "back_to") if b.get(k)), *b.get("names", [])[:3]]), "when": began, "who": h.who}), encoding="utf-8")
        before = stamp()
        mine, others = sitefile.WATCH[threading.get_ident()] = set(), set()

    def put_back():  # nobody wrote meanwhile: these tools hold the plan
        for k in {k for k in {*before, *_files(h)} if k.endswith(".json") or k not in _files(h)}:
            path = Path(h.path_of_site) if k == "site.json" else Path(photos.folder(h.path_of_site), k.split("/", 1)[1])
            _same(to / k, path) if (to / k).exists() else path.unlink(missing_ok=True)
    try:
        try:
            zone = _zoned(h).get(h.who) if name in BRIEF else None  # as it was given, before the tool works
            out = globals()["_" + name](h, b)
            far = zone is not None and _outside_zone(to, _files(h), zone)
        except Exception:
            if name in BRIEF and (mine or "back_to" in b):  # stopped halfway, or what it did could not be checked: nothing of it stays
                put_back()
            raise
        if far:
            put_back()
            raise ValueError(f"outside the zone of {h.who}: {'; '.join(far[:8])}. Nothing was changed; ask an AI whose zone holds it, or whose thing it is")
    finally:
        full = False
        with h.lock:
            del sitefile.WATCH[threading.get_ident()]
            if same := not mine and "back_to" not in b or (after := stamp()) == before:  # what someone else wrote meanwhile is not a change of this tool
                shutil.rmtree(to)
            else:
                about, files = json.loads((to / "about.json").read_text(encoding="utf-8")), _files(h)
                try:
                    (to / "mine.json.gz").write_bytes(gzip.compress(_own_steps(h, steps, to, began, before, after), 3))
                    sitefile.write(str(to / "about.json"), json.dumps({**about, "ended": time.time(), **({"changed": _touched(before, after)} if name in BRIEF else {}), "left": _now(h), "others": [what for what, k in KEPT if k in files and os.path.realpath(files[k]) in others]}))
                except OSError:  # the disk is full: what the tool did is done all the same, and must not be done twice
                    full = True
                    shutil.rmtree(to, ignore_errors=True)
            if not same:
                for p in old[:max(0, len(old) + 1 - max(1, int({**sitefile.SETTINGS, **_site(h).get("settings", {})}["steps_kept"])))]:
                    shutil.rmtree(p, ignore_errors=True)
    undo = lambda L: L if same else [{**L[0], "undo": "this change is kept but cannot be taken back: the disk is full. Tell the person" if full else f"erase, back_to {n}"}, *L[1:]]
    return (lambda: undo(out())) if callable(out) else undo(out)


class _Zone(list):
    """The outline of a zone that knows whose it is, and the things given one by one (`_lent`), which win over any outline."""
    who, lent = "", {}


def _beside_plan(h, name):
    p = Path(photos.folder(h.path_of_site), name)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _zoned(h):
    """{name of an AI: the outline it may change things in, None for the whole plan, empty when it only makes objects}."""
    zones = _beside_plan(h, "zones.json")
    if lent := {i: o for i, o in _beside_plan(h, "lent.json").items() if o["to"] in zones}:
        for w, P in zones.items():
            if P is not None:
                zones[w] = _Zone(P)
                zones[w].who, zones[w].lent = w, lent
    return zones


def _plan(h):
    """The plan itself, also for who works in a copy of it."""
    return types.SimpleNamespace(path_of_site=getattr(type(h), "path_of_site", h.path_of_site), who=h.who, lock=getattr(type(h), "lock", h.lock))


def _whose(h):
    """What tells whose a thing drawn is: who was given it, else those whose zone holds it, else those who have the whole plan."""
    zones, lent, s = _zoned(h), _beside_plan(h, "lent.json"), _site(h)
    over = max(.05, {**sitefile.SETTINGS, **s.get("settings", {})}["zone_over_m"])
    boxes = {w: [(min(v) - over, max(v) + over) for v in zip(*Z)] for w, Z in zones.items() if Z}

    def of(e):
        if (o := lent.get(e["id"])) and o["to"] in zones:
            return [o["to"]]
        box = [(min(v), max(v)) for v in zip(*_spots(e))]
        return [w for w, B in boxes.items() if all(a >= low and b <= high for (a, b), (low, high) in zip(box, B)) and of_zone(zones[w], e, s)] or [w for w, Z in zones.items() if Z is None]
    return of


def _keep_beside(h, name, o):
    path = os.path.join(photos.folder(h.path_of_site), name)
    if o or os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        sitefile.write(path, json.dumps(o, ensure_ascii=False))


def _zones_kept(h, zones):
    _keep_beside(h, "zones.json", zones)


def _heard(h):
    """{an AI: when a tool of it last ended} and those with a tool at work, in the plan or in a copy: who works in a trial has not left."""
    places = [(type(h).acts, type(h).doing), *((t["state"]["acts"], t["state"]["doing"]) for t in list(h.trials.values()))]
    return dict(sorted(((a.get("who", ""), a["t"]) for acts, _ in places for a in list(acts)), key=lambda q: q[1])), {a.get("who", "") for _, doing in places for a in list(doing)}


def _free(h, zones):
    """The AIs that left, the largest zone first: nothing tells when one is stopped, only that it no longer calls. Then those that are there."""
    last, busy = _heard(h)
    limit = 60 * {**sitefile.SETTINGS, **_site(h).get("settings", {})}["ai_away_min"]
    gone = [w for w in zones if w not in busy and time.time() - max(last.get(w, 0), STARTED) > limit]
    size = lambda P: math.inf if P is None else abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1])))
    return sorted(gone, key=lambda w: -size(zones[w])), [w for w in zones if w not in gone and w != h.who]


def _place(h, name):
    """The zone of an AI that is to change something: its own, all the plan when it is alone, or that of one that left."""
    zones = _zoned(h)
    if h.who and h.who in zones:
        return
    makers = {w: P for w, P in zones.items() if P == []}  # they have no place that another could want
    zones = {w: P for w, P in zones.items() if w not in makers}
    gone, here = _free(h, zones)
    if here and not h.who:
        raise ValueError(f"{', '.join(here)} work on this plan, each in its zone: give `who`, your short name; nothing was changed")
    if here and not gone:
        raise ValueError(f"{', '.join(here)} work on this plan and {h.who} has no zone yet: ask one of them to give you one (zones, set). To go on with the work of one that was stopped, give its name as `who`. Nothing was changed; you can look at everything meanwhile")
    if here:
        zones[h.who] = zones.pop(gone[0])
        _keep_beside(h, "lent.json", {i: {**o, "to": h.who} if o["to"] == gone[0] else o for i, o in _beside_plan(h, "lent.json").items()})
    elif h.who:
        zones = {h.who: None}
    if h.who:
        _zones_kept(h, {**makers, **zones})


def _within(P, zone):
    """Whether an outline is all in a zone, its sides too: a zone may have a hollow. None is the whole plan."""
    if zone is None or P is None:
        return zone is None
    if not zone:
        return not P
    ring = [*zone, zone[0]]
    held = lambda x, y: inside(zone, x, y) or near(ring, x, y) < .05
    return all(held(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for a, b in zip(P, P[1:] + P[:1]) for n in [min(500, max(1, math.ceil(math.dist(a, b) / .1)))] for i in range(n))


def _spots(o):
    return outline(o["shape"]) + (outline(o["crown"]) if "crown" in o else []) if "shape" in o else [(o["x"], o["y"])] if "x" in o else [o["plan"]] if "plan" in o else []


def of_zone(zone, o, s):
    """Whether a thing or a mark is in a zone. One that stands belongs to it by its middle, and may go beyond the edge by `zone_over_m`; a ground stops there."""
    if one := getattr(zone, "lent", {}).get(o.get("id")):
        if one["to"] != zone.who:
            return False
        if of_zone(one["zone"], o, s):
            return True
    if not zone:
        return zone is None
    P, ring, over = [p[:2] for p in _spots(o)], [*zone, zone[0]], {**sitefile.SETTINGS, **s.get("settings", {})}["zone_over_m"]
    most = max(.05, over)
    if any(p[k] < min(v) - most or p[k] > max(v) + most for k, v in enumerate(zip(*zone)) for p in P):  # told at once for nearly all of them
        return False
    if not (out := [p for p in P if not inside(zone, *p)]):
        return True
    beyond = o.get("does") in STANDS and inside(zone, *(statistics.mean(v) for v in zip(*P)))  # first: most are told by it, sooner than by how far each corner is
    return all((d := near(ring, *p)) < .05 or beyond and d <= over for p in out)


def _bytes(path):
    """What a file holds, read once for all who ask until it is written again; None when there is none. Each look at the disk makes a call wait for all the others at work."""
    return _held(str(path), was) if (was := _version(path)) else None


@functools.lru_cache(16)  # the files of the plan and of a copy or two: some are of megabytes, and quick to read again
def _held(path, _was):
    return Path(path).read_bytes()


def kept_now(h):
    """All that is kept of the work, as written: read only when something changed (`_parts`), for each call takes one."""
    folder = Path(photos.folder(h.path_of_site))
    return [_bytes(p) or b"" for p in (Path(h.path_of_site), folder / "marks.json", folder / "photos.json", Path(solid_ai.solid.path(h.path_of_site)), folder / "materials.json", folder / "later.json")]


@functools.lru_cache(12)  # two changes in a row leave most files as they were
def _loaded(text):
    return json.loads(text)


@functools.lru_cache(4)  # each answer compares the work as it was with the work as it is, and what it is now serves the next one
def _parts(kept):
    """Each part of the work by its kind and its identifier. Only to be read."""
    s, (m, P, H, stuffs, later) = sitefile.parsed(kept[0].decode()) if kept[0] else {}, (_loaded(t) if t else none for t, none in zip(kept[1:], ({}, [], [], {}, [])))
    s, H = sitefile.whole(s, stuffs), solid_ai.solid.whole(H, later)
    big = ("elements", "openings", "spaces", "cameras")
    return {**{(k, o["id"]): o for k in big for o in s.get(k, [])}, **{("mark", o["id"]): o for o in m.get("marks", [])}, **{("photo", c["id"]): c for c in P},
            **{("height", o["id"], o.get("part"), o.get("plan")): o for o in H}, **{("model", n): o for n, o in s.get("things", {}).items()}, **{("material", n): o for n, o in s.get("materials", {}).items()}, ("sizes", ""): m.get("ties", []), ("plan", ""): {k: v for k, v in s.items() if k not in (*big, "things", "materials")}}


def changed_since(h, was):
    """What changed since, by name, that who asks may care about: with a zone, only what touches it, or has no place of its own."""
    was, now, zone, out = _parts(tuple(was)), _parts(tuple(kept_now(h))), _zoned(h).get(h.who), {}
    for k in {**was, **now}:
        a, b = was.get(k), now.get(k)
        if a == b:
            continue
        things = [q for d in (was, now) if (q := d.get(("elements", k[1]) if k[0] == "height" else k))]
        if k[0] == "material" and zone:  # who draws with it sees its things change
            continue
        if k[0] == "model" and not (things := [e for q, e in now.items() if q[0] == "elements" and e.get("thing") == k[1]]):  # drawn nowhere yet
            continue
        P = [_spots(q) for q in things if isinstance(q, dict)] if k[0] not in ("photo", "plan") else []
        if zone and any(P) and getattr(zone, "lent", {}).get(k[1], {}).get("to") != h.who and not any(inside(zone, *p[:2]) for L in P for p in L) and not any(len(L) > 2 and any(inside(L, *q) for q in zone) for L in P):
            continue
        out[things[0].get("name", k[1]) if things and isinstance(things[0], dict) and k[0] != "plan" else {"plan": "the plan itself", "sizes": "known sizes"}.get(k[0], k[1])] = 1
    return sorted(out)


def _past(h, zone, *things):
    """Which points of these things are out of a zone, how far, and the AIs whose zone holds them all; nothing when all is in it."""
    if other := next((f"{o.get('name', o['id'])} is the thing of {one['to']}, whatever zone it is in: tell that AI with a note (wrong)" for o in things if o and (one := getattr(zone, "lent", {}).get(o.get("id"))) and one["to"] != h.who), ""):
        return other
    P, ring = list(dict.fromkeys(tuple(p[:2]) for o in things if o and not of_zone(zone, o, _site(h)) for p in _spots(o))), zone and [*zone, zone[0]]
    far = [] if zone is None else [(p, near(ring, *p) if zone else 0) for p in P if not zone or not inside(zone, *p) and near(ring, *p) >= .05]
    if not far:
        return ""
    can = [w for w, Z in _zoned(h).items() if w != h.who and (Z is None or Z and all(inside(Z, *p) or near([*Z, Z[0]], *p) < .05 for p in P))]
    return f"outside the zone of {h.who}: " + ", ".join(f"[{p[0]:.2f}, {p[1]:.2f}] by {d:.2f} m" for p, d in far[:6]) + (f" and {len(far) - 6} more" if len(far) > 6 else "") + (f". {', '.join(can[:3])} can do it" if can else "") + f". What stands with its middle in the zone may go beyond it by {({**sitefile.SETTINGS, **_site(h).get('settings', {})})['zone_over_m']:g} m"


def _outside_zone(was, files, zone):
    """What changed and is not all in this zone, by name: things, marks, clicks of marks and heights, as they were and as they are."""
    by = {"site.json": sitefile.raw, "site.photos/solids.json": solid_ai.solid.raw}
    read = lambda d, k, none: by.get(k, lambda p: json.loads(Path(p).read_text(encoding="utf-8")))(str(d)) if d and d.exists() else none
    both = lambda k, none: [read(was / k, k, none), read(files.get(k), k, none)]
    S, M, P, H = (both(k, none) for k, none in (("site.json", sitefile.EMPTY), ("site.photos/marks.json", {"marks": [], "ties": []}), ("site.photos/photos.json", []), ("site.photos/solids.json", [])))
    held = lambda o: of_zone(zone, o, S[1])
    things = [{o["id"]: o for part in ("elements", "openings", "spaces", "cameras") for o in s.get(part, [])} for s in S]
    marks = [{m["id"]: m for m in k["marks"]} for k in M]
    out = [o.get("name", i) for a, z in (things, marks, reversed(things), reversed(marks)) for i, o in a.items() if o != z.get(i) and not held(o)]
    far = lambda i: any(not held(d[i]) for d in (*things, *marks) if i in d)
    out += [marks[1].get(i, {"name": i})["name"] for a, z in (M, M[::-1]) for t in a["ties"] if t not in z["ties"] for i in t["marks"] if far(i)]
    clicks = [{(c["id"], json.dumps(p, sort_keys=True)): p["mark"] for c in L for p in [*c.get("marks", []), *c.get("unseen", [])]} for L in P]
    out += [marks[1].get(i, {"name": i})["name"] for a, z in (clicks, clicks[::-1]) for k, i in a.items() if k not in z and far(i)]
    out += [f"photo {c['name']}" for c in P[0] if c["id"] not in {c["id"] for c in P[1]}]
    out += [things[1].get(o["id"], {"name": o["id"]})["name"] for a, z in (H, H[::-1]) for o in a if o not in z and (far(o["id"]) or "shape" in o and not held({**things[1].get(o["id"], {}), "shape": o["shape"]}))]
    own = [sitefile.kept(s).get("things", {}) if zone else {} for s in S]  # who makes objects changes them wherever they stand
    out += [o["name"] for o in things[1].values() if (k := o.get("thing")) and own[0].get(k) != own[1].get(k) and not held(o)]
    if zone and S[0].get("materials") != S[1].get("materials"):  # another roof is told with the heights, another model above
        H = [[o for o in L if "cover_material" in o] for L in H]
        out += [o["name"] for o in things[1].values() if materials.of(S[0], o, H[0]) != materials.of(S[1], o, H[1]) and not held(o)]
    return list(dict.fromkeys(out))


def _changes(d):
    """What the tool of this step made of each file, {file: [from, to]}, or None when that was not kept. An older version kept it in full, in mine.json."""
    p, was = next((p for n in ("mine.json.gz", "mine.json") if (p := d / n).exists()), None), lambda k: json.loads((d / k).read_text(encoding="utf-8")) if (d / k).exists() else sitefile.ASIDE.get(k)
    return p and {k: L if len(L) == 2 else [was(k), *L] for k, L in json.loads(gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()).items()}


def _own_steps(h, steps, to, began, before, after):
    """What this change made of each file, from and to, as JSON: without what other tools finished while it was at work. When none did, where it comes from is in the step already."""
    out, others = [], []
    for d in sorted(steps.glob("[0-9]*")):
        if d != to and h.ended.get(d.name, math.inf) > began and (d / "about.json").exists():
            if ended := json.loads((d / "about.json").read_text(encoding="utf-8")).get("ended", 0):
                h.ended[d.name] = ended  # it no longer changes: hundreds of them are not opened again after each change
            if ended > began:
                others.append(_changes(d) or {})
    none = {k: json.dumps(v).encode() for k, v in sitefile.ASIDE.items()}
    for k in {k for k in {**before, **after} if k.endswith(".json") and before.get(k) != after.get(k)}:
        now = after.get(k, none.get(k, b"null"))  # as the file has it: to read all of a plan only to write it again takes longer than the change
        if L := [o[k] for o in others if o.get(k)]:
            was = json.loads(before.get(k, none.get(k, b"null")))
            for its in L:
                was = sitefile.moved(was, *its, [])
            now = json.dumps(was).encode() + b", " + now
        out.append(json.dumps(k).encode() + b": [" + now + b"]")
    return b"{" + b", ".join(out) + b"}"


def _state(path, s=None):
    """The work in a few figures, now or as a step kept it. `s`: the plan, when it is read already."""
    P, M, s = photos.load(path), net.load(path)["marks"], s or (sitefile.load(path) if os.path.exists(path) else sitefile.EMPTY)
    at = [m for m in M if "x" in m]
    return {"photos": f"{sum(map(photos.laid, P))} of {len(P)} placed", "marks": f"{len(at)} of {len(M)} placed, {sum(m.get('sure', False) for m in at)} sure", "clicks": sum(len(c.get("marks", [])) for c in P),
            **({"median_margin_m": round(statistics.median(m["margin_m"] for m in at if "margin_m" in m), 2)} if any("margin_m" in m for m in at) else {}),
            **({"checks_off_m": off} if (off := {m["name"]: m["off_m"] for m in M if "off_m" in m}) else {}), "drawn": len(s["elements"]) + len(s["openings"])}


def _touched(before, after):
    """The names of what a change touched, from the files before and after it."""
    was, now = (_parts(tuple(L.get(k) or b"" for k in ("site.json", *(f"site.photos/{n}.json" for n in ("marks", "photos", "solids", "materials", "later"))))) for L in (before, after))
    out = {}
    for k in {**was, **now}:
        if was.get(k) != now.get(k):
            o = next((q for d in (now, was) if isinstance(q := d.get(("elements", k[1]) if k[0] == "height" else k), dict)), {})
            out[f"{k[0]} {k[1]}" if k[0] in ("model", "material") else {"plan": "the plan itself", "sizes": "known sizes"}.get(k[0]) or o.get("name", k[1])] = 1
    return sorted(out)


def _steps(h, most=30):
    """The latest changes, those of one kind in a row told as one."""
    out = []
    for d in sorted(Path(photos.folder(h.path_of_site), "steps").glob("[0-9]*"), reverse=True):
        if not (d / "about.json").exists():  # stopped while it was being kept
            continue
        about, n = json.loads((d / "about.json").read_text(encoding="utf-8")), int(d.name)
        if "ended" not in about and time.time() - about["when"] < 600:  # its tool is at work: the step goes away if nothing changes
            continue
        if out and out[-1]["before"].split()[0] == about["before"].split()[0] and out[-1].get("who", "") == about.get("who", ""):
            out[-1].update(step=n, and_to=out[-1].get("and_to", out[-1]["step"]))
        elif len(out) == most:
            break
        else:
            out.append({"step": n})
        out[-1].update(**({"who": about["who"]} if about.get("who") else {}), before=about["before"], when=time.strftime("%m-%d %H:%M", time.localtime(about["when"])), was=d)
        out[-1].setdefault("changed", {}).update(dict.fromkeys(about.get("changed", [])))
    return [{**{k: v for k, v in o.items() if k != "changed"}, **({"changed": _some([*o["changed"]], 20)} if o["changed"] else {}), "was": _state(str(o["was"] / "site.json"))} for o in out]


def _cut_short(h):
    """The last change of this AI, when the program was stopped in the middle of it."""
    for d in sorted(Path(photos.folder(h.path_of_site), "steps").glob("[0-9]*"), reverse=True):
        about = json.loads((d / "about.json").read_text(encoding="utf-8")) if (d / "about.json").exists() else {}
        if about and about.get("who") == h.who:
            return {} if "ended" in about or about["when"] > STARTED else {"stopped_halfway": f"{about['before']} (step {int(d.name)}): the program was stopped during it, and it may be half done. Look at what it was to change, then do it again or finish it"}
    return {}


def _back(h, n, everyone):
    d = Path(photos.folder(h.path_of_site), "steps", f"{n:06}")
    with h.lock:
        if not (d / "about.json").exists():
            raise ValueError(f"no step {n} is kept: call erase with steps true, it lists them")
        kept, live = [k for k in ("site.json", *(f"site.photos/{p.name}" for p in (d / "site.photos").iterdir())) if (d / k).exists()], _files(h)
        others, left = set(), None
        for e in [*sorted(p for p in d.parent.glob("[0-9]*") if int(p.name) >= n), None]:  # between two changes of the tools, nothing should have moved
            here = _now(h) if e is None else {what: hashlib.sha1((e / k).read_bytes()).hexdigest() for what, k in KEPT if (e / k).exists()}
            others |= {what for what in {**(left or {}), **here} if left is not None and left.get(what) != here.get(what)}
            about = json.loads((e / "about.json").read_text(encoding="utf-8")) if e and (e / "about.json").exists() else {}
            left, others = about.get("left"), others | set(about.get("others", []))
        since = [(e, json.loads((e / "about.json").read_text(encoding="utf-8"))) for e in sorted(p for p in d.parent.glob("[0-9]*") if int(p.name) >= n) if (e / "about.json").exists()]
        kept_whose = lambda e: any((e / k).exists() for k in ("mine.json.gz", "mine.json"))
        after = [(e, a) for e, a in since if kept_whose(e)]
        who = sorted({a.get("who") or "an AI without a name" for _, a in after if a.get("who", "") != h.who})
        if (who or others) and not everyone:
            if any("left" in a and not kept_whose(e) for e, a in since):
                raise ValueError("an older version kept some of these steps without telling whose they are: everyone goes back all the same, once the person agrees")
            return _back_alone(h, n, [e for e, a in after if a.get("who", "") == h.who], [*who, *(["the page"] if others else [])])
        named = {f"site.photos/{c['id']}{end}" for c in photos.load(h.path_of_site) for end in ("", ".asis")}
        for k in kept:
            _same(d / k, Path(h.path_of_site) if k == "site.json" else Path(photos.folder(h.path_of_site), k.split("/", 1)[1]))
        for k in live.keys() - set(kept):
            if k.endswith(".json") or k in named:  # another image was just sent by the page, which has not saved its list yet
                live[k].unlink()
    return [{"back_to": n, "now": _state(h.path_of_site, _site(h)), **({"also_undone": f"someone else, on the page perhaps, had changed {', '.join(sorted(others))} since then: that is undone too. Tell the person, or take this back with `undo`"} if others else {})}]


def _back_alone(h, n, steps, others):
    """Only what this AI changed since step `n` is undone, the last first; what the others did stays."""
    if not steps:
        raise ValueError(f"since step {n} only others changed the plan ({', '.join(others)}): nothing of yours to undo. everyone undoes theirs, once the person agrees")
    files, now, lost = _files(h), {}, []
    for d in reversed(steps):
        for k, (old, new) in _changes(d).items():
            if k not in now:
                now[k] = json.loads(files[k].read_text(encoding="utf-8")) if k in files else sitefile.ASIDE.get(k)
            now[k] = sitefile.moved(now[k], new, old, lost)
    P0, L = photos.load(h.path_of_site), now.get("site.photos/photos.json")
    P = P0 if L is None else L
    if e := trial.sound(h.path_of_site, now):
        raise ValueError(f"what the others did since rests on it ({'; '.join(e[:3])}): nothing was undone")
    folder, was = Path(photos.folder(h.path_of_site)), {c["id"]: c for c in P0}
    for c in P:  # its image goes with it: as it was before the first of these changes that touched it
        if (old := was.pop(c["id"], None)) is None or old.get("was") != c.get("was") or old["image"] != c["image"]:
            for end in ("", ".asis"):
                kept = next((p for d in steps if (p := d / "site.photos" / (c["id"] + end)).exists()), None)
                _same(kept, folder / (c["id"] + end)) if kept else (folder / (c["id"] + end)).unlink(missing_ok=True) if end else None
    trial.put(h.path_of_site, now)
    for i in was:
        for end in ("", ".asis"):
            (folder / (i + end)).unlink(missing_ok=True)
    return [{"back_to": n, "now": _state(h.path_of_site, _site(h)), "others_kept": f"{', '.join(others)} changed the plan since: that stays", **({"not_undone": lost, "why": "changed by someone else since"} if lost else {})}]


# --- what the tools share

def _grounds(site):
    """A `Ground` only to ask what `hides` what. The rest weighs six times as much, and each call at work holds one."""
    g = Ground(json.loads(site), views=False)
    del g.site, g.zone, g.parked
    return g


@share.once(2)
def _hiding(site, workers):  # by its text: worked out again only when the plan changes
    return share.run(workers, _grounds, site)


def _ground(h, s):
    return _hiding(json.dumps({k: v for k, v in s.items() if k != "things"}), h.workers)  # models hide nothing here, and are nearly all the weight of a plan


def _bare(name):
    """A name without its accents, nor the codes some programs send in their place (&#244;)."""
    return "".join(c for c in unicodedata.normalize("NFKD", html.unescape(name)) if not unicodedata.combining(c))


def _same_name(L, name):
    """What has this identifier or this name; else the only one whose name differs by its commas, dashes or spaces."""
    name, loose = str(name).strip(), lambda k: [v for v in re.split(r"[\s,._-]+", k.lower()) if v]
    alike = [o for o in L if loose(o["name"]) == loose(name)] or [o for o in L if loose(_bare(o["name"])) == loose(_bare(name))]
    return next((o for o in L if o["id"] == name), None) or next((o for o in L if o["name"].strip().lower() == name.lower()), None) or (alike[0] if len(alike) == 1 else None)


def _nearest(name, names):
    """What a name nobody has may be meant for, each once: several things may have the same name."""
    by = {n.lower(): n for n in names}
    near = difflib.get_close_matches(name.strip().lower(), by, 5, .5)
    return f"the closest: {', '.join(by[k] for k in near)}" if near else f"there are: {', '.join(_some(list(by.values()), 20)) or 'none'}"


def _find(L, name, what):
    name, found = str(name).strip(), _same_name(L, name)
    if not found and what in ("photo", "placed photo") and len(name) > 5 and len(part := [o for o in L if name.lower() in o["name"].lower()]) == 1:
        found = part[0]  # the names of photos are those of long files
    if not found:
        raise ValueError(f"no {what} {name}; {_nearest(name, [o['name'] for o in L])}")
    return found


def _file(h, path):
    """A file named by the AI. One that calls from elsewhere has one folder, and nothing outside it, links included."""
    if not h.files:
        return os.path.expanduser(path)
    root = os.path.realpath(h.files)
    p = os.path.realpath(os.path.join(root, path))
    if os.path.commonpath((root, p)) != root:
        raise ValueError("only the files that status lists can be read: status with list files")
    return p


FIRST = {"lens": "the lens of these photos is not known: what is clicked in them may be read wrong. Before clicking, call lens for each: show long straight things; or say that it has the device of others already set right; or its kind; or confirm when its straight things look straight",
         "place": "these photos have no place yet: click in them three marks or more that have one, or that are known, then adjust",
         "draw": "the photos are placed: draw the plan"}


def _first(h, *only):
    """What is missing first, told with the answer of a tool: lens, then place, then drawing."""
    P = photos.load(h.path_of_site)
    s = photos.step(P, _site(h), Image is not None)
    return {"first": {"do": FIRST[s["do"]], **({"photos": [c["name"] for c in P if c["id"] in s["photos"]]} if s["photos"] else {})}} if s and (not only or s["do"] in only) else {}


_lately = {}  # the plan read last


@share.once(beside.PLANS)  # the plan, and the copies where something is tried
def _read(path, was):
    global _lately
    s = sitefile.load(path)
    known = lambda part: {o["id"]: o for o in _lately.get(part, [])}
    alike = lambda o, had: had if had == o else o  # a copy of the plan is nearly the same: kept once
    s["elements"] = [alike(e, had.get(e["id"])) for had in [known("elements")] for e in s["elements"]]
    if "things" in s:
        s["things"] = things.shared({n: alike(m, _lately.get("things", {}).get(n)) for n, m in s["things"].items()})
    _lately = s
    return s


def _site(h):
    """The plan as its file is now, read once for all who ask: never to be changed, only copied."""
    return _read(h.path_of_site, was) if (was := _version(h.path_of_site)) else sitefile.EMPTY


def _version(path):
    """Another one as soon as the file is written again; nothing when there is none."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_size


def _jpeg(im):
    f = io.BytesIO()
    im.save(f, "JPEG", quality=95)
    return f.getvalue()


def _store(im, folder, c):  # beside, then in its place: a step may hold the one that was there
    path = os.path.join(folder, c["id"])
    sitefile.write(path, _jpeg(im))


def _picture(im):
    f = io.BytesIO()
    im.save(f, "PNG" if im.width < 700 else "JPEG", quality=92)
    return {"type": "image", "data": base64.b64encode(f.getvalue()).decode(), "mimeType": "image/png" if im.width < 700 else "image/jpeg"}


def _open(h, c):
    if Image is None:
        raise ValueError(PILLOW)
    return lens.stored(os.path.join(photos.folder(h.path_of_site), c["id"]))


def _part(im, box, size):
    """A part of an image, [left, top, width, height], enlarged to `size` across; what is beyond the edges is black."""
    x, y, w, hi = box
    k = size / w
    # An affine reading keeps the fractions of a pixel: a crop would round them, and shift what is read by the ruler.
    shrink = max(1, int(w / size))
    src = im.reduce(shrink) if shrink > 1 else im
    return src.transform((round(size), round(hi * k)), Image.AFFINE, (w / size / shrink, 0, x / shrink, 0, w / size / shrink, y / shrink), Image.BICUBIC), k


def _swatch(h, b):
    """What is asked with `colour_of`: that part in pixels of the full photo, and the picture framed on it."""
    if "colour_of" not in b:
        raise ValueError("view goes with colour_of: which part of that picture? [left, top, width, height]")
    if more := {"files", "views", "at", "things"} & set(b):
        raise ValueError(f"colour_of goes with photo or view, without {', '.join(sorted(more))}")
    if not {"photo", "view"} & set(b):
        raise ValueError("colour_of: in which photo? photo, or view")
    asked, parts = b["colour_of"], []
    asked = asked if isinstance(asked[0], list) else [asked]
    if len(asked) > 10 or not all(isinstance(o, list) and len(o) == 4 and all(type(v) in (int, float) and math.isfinite(v) for v in o) for o in asked):
        raise ValueError("colour_of is [left, top, width, height], or up to ten of them")
    for x, y, w, hi in asked:
        q = _in_photo(h, {"mark": "colour_of", "corners": [[x, y], [x + w, y + hi]], **{k: b[k] for k in ("photo", "view") if k in b}})
        c, ((x, y), (r, s)) = _find(photos.load(h.path_of_site), q["photo"], "photo"), q["corners"]
        W, H = c["image"]
        if not (0 <= x < r <= W and 0 <= y < s <= H):
            raise ValueError(f"colour_of is [left, top, width, height], inside the photo: {W} x {H} pixels")
        parts.append([x, y, r - x, s - y])
    x, y, r, s = min(o[0] for o in parts), min(o[1] for o in parts), max(o[0] + o[2] for o in parts), max(o[1] + o[3] for o in parts)
    return {**{k: v for k, v in b.items() if k != "view"}, "photo": c["name"], "colour_of": parts, "centre": [(x + r) / 2, (y + s) / 2], "wide": max(40, 4 * max(r - x, (s - y) * W / H))}


def _mean(im, part):
    """The mean colour of a part of an image, [left, top, width, height], and whether it is very mixed."""
    x, y, w, hi = part
    S = ImageStat.Stat(im.crop((math.floor(x), math.floor(y), min(im.width, math.ceil(x + w)), min(im.height, math.ceil(y + hi)))))
    return S.mean, max(S.stddev) > MIXED


def _hex(c):
    return "#" + "".join(f"{round(v):02x}" for v in c)


def _write(d, xy, said, colour, size=16):
    said = unicodedata.normalize("NFKD", said).encode("ascii", "ignore").decode()  # the font that comes with Pillow has no accents
    d.text(xy, said, fill=colour, font=ImageFont.load_default(size), stroke_width=2, stroke_fill=(0, 0, 0))


def _ruler(im, x, y, k):
    """Thin lines, numbered in pixels of the full photo."""
    over = Image.new("RGBA", im.size)
    d, w = ImageDraw.Draw(over), im.width / k
    step = next((s for s in (2, 5, 10, 20, 50, 100, 200, 500) if s >= w / 12), 1000)
    for a, long, start in ((0, im.width, x), (1, im.height, y)):
        for g in range(math.ceil(start / step) * step, int(start + long / k) + 1, step):
            q = (g - start) * k
            d.line((q, 0, q, im.height) if a == 0 else (0, q, im.width, q), fill=(255, 255, 255, 90))
            _write(d, (q + 3, 2) if a == 0 else (3, q + 1), str(g), (255, 255, 255, 255), 14)
    im.paste(over, (0, 0), over)


def _cross(d, x, y, colour, r=9):  # open in the middle: what is under the click stays visible
    for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        d.line((x + 3 * a, y + 3 * b, x + (3 + r) * a, y + (3 + r) * b), fill=colour, width=2)


def _spot(h, p):
    """A place told in one of the three ways: x, y and margin in metres."""
    if "plan" in p:
        return float(p["plan"][0]), float(p["plan"][1]), None  # as typed: nothing says how sure
    kept = net.load(h.path_of_site)["marks"]
    if "mark" in p:
        m = _find(kept, p["mark"], "mark")
        if "x" not in m:
            raise ValueError(f"{m['name']} has no place yet: click it in photos, then adjust")
        return m["x"], m["y"], m.get("margin_m", 0)
    p = _in_photo(h, p)
    if not {"photo", "image"} <= set(p):
        raise ValueError("a place is told by mark, by plan, or by image with its photo or its view")
    c = _find(photos.load(h.path_of_site), p["photo"], "photo")
    if not photos.laid(c):
        raise ValueError(f"{c['name']} is not placed yet: click in it three marks or more that have a place, then adjust")
    q = photos.spots(c, [p["image"]], kept, _site(h).get("settings"), up := p.get("up_m", 0))[0]
    if q is None and up:
        raise ValueError(f"{p['image']} in {c['name']}: its sight never comes to {up:g} m above the ground. Give the height of that very point, or click it in two photos (measure, clicks)")
    if q is None:
        raise ValueError(f"{p['image']} in {c['name']} is not on the ground: it is above the horizon of this photo. If its foot does show there, this photo is placed or tilted wrong, or the ground rises: click other marks in it, then adjust")
    held = sorted(m["margin_m"] for m in kept if "margin_m" in m and m["id"] in {k["mark"] for k in c.get("marks", [])})
    return q[0], q[1], math.hypot(q[2], held[len(held) // 2] if held else 0)  # the click, and what holds the photo itself


def _outside(h, P):
    """Whether places are beyond the plan: read too close to the horizon, or the plan is too small."""
    e = _site(h)["extent"]
    out = [p for p in P if not (-.01 <= p[0] <= e["width_m"] + .01 and -.01 <= p[1] <= e["height_m"] + .01)]
    return {"outside_the_plan": f"{len(out)} of these points: the plan is {e['width_m']:g} x {e['height_m']:g} m. A point clicked close to the horizon is read far too far; if it is right, base with extent makes the plan larger"} if out else {}


# --- the tools

def _told_only(M):
    """The marks that have a place because someone said so, and that no photo shows: nothing checks them."""
    shown = [m["name"] for m in M if "ground" in m and "outline" not in m and not m.get("views")]
    return {"no_photo_shows": {"marks": _some(shown), "then": "their place is only what was said with known, and nothing checks it. Measured on site or read from an official file: fine. Worked out, or supposed because such things are often so: take it off (known, remove) and say that it is not known, no place is better than one made up"}} if shown else {}


def _some(L, n=10):
    """The first of a long list, and how many more there are."""
    return L if len(L) <= n else [*L[:n], f"and {len(L) - n} more"]


def _said(m, hangs=None):
    """All there is to know of a mark, in a few words; `hangs` is what it moves most without."""
    place = lambda p: f"{p[0]:.2f}, {p[1]:.2f}"
    ground = f", +-{m['ground_margin_m']:.2f} m on the ground" if "ground_margin_m" in m else ""
    return ", ".join([f"at {place((m['x'], m['y']))} +-{m.get('margin_m', 0):.2f} m{' sure' if m.get('sure') else ''} beside the other marks{ground}, {m.get('views', 0)} photos" if "x" in m else "no place", *([f"{m['z']:.2f} m high"] if "x" in m and m.get("raised") else [f"ground at {m['z']:.2f} m"] if "x" in m and abs(m.get("z", 0)) >= .05 else []), *([f"{'to check' if m.get('check') else 'known'} at {place(m['ground'])}"] if "ground" in m else []), *([f"off by {m['off_m']} m"] if "off_m" in m else []), *([f"moves most without {hangs}"] if hangs else [])])


def _amid(o):
    return (o["x"], o["y"]) if "x" in o else [sum(v) / len(v) for v in zip(*outline(o["shape"]))]


@functools.lru_cache(1 << 12)
def _lettered(said):
    """The room a name takes in a picture."""
    return ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), said)


def _status(h, b):
    s, P, kept = _site(h), photos.load(h.path_of_site), net.load(h.path_of_site)
    M, drawn, now = kept["marks"], [*s["elements"], *s["openings"]], _state(h.path_of_site, s)
    if h.files:
        files = sorted(os.path.relpath(os.path.join(d, n), h.files) for d, _, N in os.walk(h.files) for n in N if not n.startswith("."))[:500]
    weak, names = sorted((m for m in M if "x" in m and not m.get("sure")), key=lambda m: -m.get("margin_m", 0)), [o["name"] for o in drawn]
    whole = {"photos": lambda: [{"name": c["name"], "size": c["image"], "placed": photos.laid(c), "marks": len(c.get("marks", [])), **({"device": c["device"]} if "device" in c else {}), **({"set_right": True} if "was" in c else {}), **({"put_together_from": len(c["moments"])} if "joins" in c else {})} for c in P],
             "marks": lambda: {m["name"]: _said(m, _hangs(h, kept, m)) for m in M}, "files": lambda: files if h.files else "any file of this computer can be read, by its path",
             "drawn": lambda: {does: {o["id"]: f"{o['name']} [{x:.1f}, {y:.1f}]" + (f" {o['thing']}" if "thing" in o else "") + (f", of {', '.join(owner(o))}" if several else "") for o in L for x, y in [_amid(o)]} for does in dict.fromkeys(o.get("does", "opening") for o in mine) for L in [[o for o in mine if o.get("does", "opening") == does]]},
             "to_check": lambda: solid_ai.to_check(h, lambda e: not (zone and _past(h, zone, e))),
             "never_compared": lambda: compared.never(h, s, zone),
             "problems": lambda: [p["en"] for p in _problems(h, s)]}
    owner, said = _whose(_plan(h)), _open_remarks(h)
    if b.get("about"):
        r = solid_ai.record(h, b["about"])
        return [{**r, "about": [{**o, "of": owner({**o, "shape": o["outline"]}), **({"remarks": said[o["id"]]} if o["id"] in said else {})} for o in r["about"]]}]
    asked, zone, several = b.get("list", []), _zoned(h).get(h.who), len(_zoned(_plan(h))) > 1
    mine = [o for o in drawn if not (zone and _past(h, zone, o))]
    notes = [{"name": e["name"], **e["note"]} for e in mine if "note" in e]
    out = {**_cut_short(h), **(_first(h) if P else {"first": {"do": "say the size of the plan with base (extent), then add photos with add_photos"}}), "extent": s["extent"], **now, "photo_names": [c["name"] for c in P], "photos_without_place": [c["name"] for c in P if not photos.laid(c)], "least_sure": _some([f"{m['name']} +-{m.get('margin_m', 0)} m" for m in weak]), "marks_without_place": _some([m["name"] for m in M if "x" not in m]), **({"why_without_place": "compare with one of these marks says it"} if any("x" not in m for m in M) else {}),
           "grounds_in_usual_colour": _some(sorted({e["name"] for e in mine if e.get("does") == "ground" and not {"colour", "material"} & set(e) and e["look"] not in ("invisible", "steps")}), 40),
           "notes": _some(notes, 40), "remarks": _some([{"thing": e["name"], **r} for e in drawn for r in said.get(e["id"], []) if e in mine or r["from"] == h.who], 40), "drawn": list(dict.fromkeys(names)), "same_name": sorted({n for n in names if names.count(n) > 1}), **({"files": _some(files, 20)} if h.files else {})}
    out = {k: v for k, v in out.items() if v != []}
    if asked:
        out = {k: whole[k]() for k in asked}
        if "drawn" in asked and len(mine) < len(drawn):
            out["out_of_your_zone"] = len(drawn) - len(mine)
    elif len(M) > 10:
        out["more"] = "with list: every mark, photo, thing drawn or file"
    elif M:
        out["each_mark"] = whole["marks"]()
    if h.frigate and not asked:
        try:
            out["linked_cameras"] = [{"camera": c["name"], "photos": [o["name"] for o in P if o.get("device") == c["name"]]} for c in h.cameras()]
            if new := [c["camera"] for c in out["linked_cameras"] if not c["photos"]]:
                out["first"] = {"do": f"find the best image of {', '.join(new)}, with camera_image"}
        except (OSError, ValueError) as e:  # the rest of the work does not need it
            out["linked_cameras"] = f"Frigate does not answer: {e}"
    if Image is None or asked:
        return [out]
    k = min(1000 / s["extent"]["width_m"], 1000 / s["extent"]["height_m"])
    im = Image.new("RGB", (round(s["extent"]["width_m"] * k), round(s["extent"]["height_m"] * k)), (245, 246, 243))
    d, on, taken = ImageDraw.Draw(im), lambda p: (p[0] * k, p[1] * k), []

    def name(x, y, said, fill):  # left out where another one is: all of them are in the answer, and none could be read
        left, top, right, foot = _lettered(said)
        box = x + left, y + top, x + right, y + foot
        if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken):
            taken.append(box)
            d.text((x, y), said, fill=fill)
    step = next(v for v in (1, 2, 5, 10, 20, 50, 100, 1000) if v * k >= 60)
    for g in range(0, 10000, step):
        if g * k > max(im.size):
            break
        d.line((g * k, 0, g * k, im.height), fill=(222, 225, 220))
        d.line((0, g * k, im.width, g * k), fill=(222, 225, 220))
        d.text((g * k + 2, 1), str(g), fill=(120, 120, 120))
        d.text((2, g * k + 1), str(g), fill=(120, 120, 120))
    for e in sorted(s["elements"], key=lambda e: e["does"] != "ground"):
        pts = [on(p) for p in outline(e["shape"])]
        d.line(pts + ([] if e["does"] == "line" else pts[:1]), fill=(70, 90, 70), width=3 if e["does"] in ("line", "enclosed") else 1)
        name(sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts), e["name"], (70, 90, 70))
    for o in s["openings"]:
        x, y = on((o["x"], o["y"]))
        d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=(200, 60, 40))
        name(x + 6, y + 4, o["name"], (200, 60, 40))
    for c in P:
        if photos.laid(c) and c.get("view") != "above":
            a, (x, y) = math.radians(c["yaw_deg"]), on((c["x"], c["y"]))
            d.polygon([(x, y)] + [(x + 22 * math.sin(a + t), y - 22 * math.cos(a + t)) for t in (-.5, .5)], outline=(10, 100, 220))
            name(x + 4, y + 4, c["name"], (10, 100, 220))
    shapes = {}
    for m in kept["marks"]:
        if "ground" in m:
            shapes.setdefault(m.get("outline", m["id"]), []).append(on(m["ground"]))
    for pts in shapes.values():  # what is known for certain, before anything is adjusted
        d.line(pts + pts[:1], fill=(120, 60, 200), width=2)
        for x, y in pts:
            d.rectangle((x - 2, y - 2, x + 2, y + 2), fill=(120, 60, 200))
    for m in kept["marks"]:
        if "x" in m:
            (x, y), r, col = on((m["x"], m["y"])), max(3, m.get("margin_m", 0) * k), (11, 143, 77) if m.get("sure") else (224, 122, 0)
            d.ellipse((x - r, y - r, x + r, y + r), outline=col, width=2)
            name(x + r + 2, y - 6, m["name"], col)
    return [out, _picture(im)]


def _pictures(h, files):
    """The images named, those of the folders among them included."""
    L = [_file(h, p) for path in (_file(h, p) for p in files) for p in (sorted(os.path.join(path, n) for n in os.listdir(path) if n.lower().endswith((".jpg", ".jpeg", ".png"))) if os.path.isdir(path) else [path])]
    if not L:
        raise ValueError("no JPEG or PNG in this folder: give the paths of the files, or another folder")
    return L


def _add_photos(h, b):
    if Image is None:
        raise ValueError(PILLOW)
    new = []
    for path in _pictures(h, b["files"]):  # each kept as its file, not as its pixels: ten times less memory
        im, told = lens.read(path)
        new.append((os.path.splitext(os.path.basename(path))[0], im.size, _jpeg(im), told))
    if len({n.lower() for n, *_ in new}) < len(new):
        raise ValueError("two of these files have the same name, and a photo is named after its file: add one of them after renaming it")
    with h.lock:
        P, folder, added = photos.load(h.path_of_site), photos.folder(h.path_of_site), []
        if used := {c["name"].lower() for c in P} & {n.lower() for n, *_ in new}:
            raise ValueError(f"already added: {', '.join(sorted(used))}. Leave them out, or rename the file if it is another photo; none was added")
        os.makedirs(folder, exist_ok=True)
        for name, (w, high), data, told in new:
            c = {"id": photos.new_id(h.path_of_site, P, h.tag), "name": name, "image": [w, high], "points": []}
            if b.get("from_above"):
                wide = _site(h)["extent"]["width_m"]
                c.update(view="above", x=wide / 2, y=wide / 2 * high / w, metres_px=wide / w, turn_deg=0)
            else:
                c.update({k: v for k, v in told.items() if k != "shrunk"}, **({"device": b["device"]} if b.get("device") else {}))
            sitefile.write(os.path.join(folder, c["id"]), data)
            P.append(c)
            added.append(c)
        photos.save(h.path_of_site, P)
    if b.get("from_above"):
        return [{"added": [{"name": c["name"], "size": c["image"]} for c in added]}]
    done = {}
    for c in added:  # before anything is clicked in them, all are set right: once for a device
        if c["id"] not in done:
            r = h.long(h.settle, {"photo": c["id"]})
            done.update({i: r for i in (c["id"], *r["with"])})
    P = {c["id"]: c for c in photos.load(h.path_of_site)}
    how = lambda r: ("set right" if r["corrected"] else "straight already") if r["settled"] else "not known: too few straight things found, see lens"
    alone = [c["name"] for c in added if "device" not in c]
    return [{**({"device_not_told": alone, "then": "which of them come from the same camera? say it with lens (device, photos)"} if len(alone) > 1 else {}), "added": [{"name": c["name"], "size": P[c["id"]]["image"], "device": c.get("device"), "focal_px": P[c["id"]].get("known", {}).get("focal_px", [None])[0], "lens": how(done[c["id"]])} for c in added]}, *_sheets([(c["name"], os.path.join(photos.folder(h.path_of_site), c["id"])) for c in added])]


def _sheets(L):
    """All these images, (name, path), on as few pictures as can be, each under its name: what a large batch shows, at one glance."""
    out = []
    for first in range(0, min(len(L), SHEET * SHEETS), SHEET):
        part = L[first:first + SHEET]
        n = max(2, min(6, math.ceil(math.sqrt(len(part)))))
        w = WIDE // n
        sheet = Image.new("RGB", (WIDE, math.ceil(len(part) / n) * w))
        d = ImageDraw.Draw(sheet)
        for i, (name, path) in enumerate(part):
            im = Image.open(path, formats=KINDS)
            im.draft("RGB", (w, w))
            im.thumbnail((w - 6, w - 6))
            sheet.paste(ImageOps.exif_transpose(im), (i % n * w, i // n * w))
            _write(d, (i % n * w + 5, i // n * w + 4), name, (255, 255, 255), 14)
        out.append(_picture(sheet))
    return out


def _unadded(h, b):
    """Files looked at before any is added: all on one sheet, or one of them closely, in the pixels it will have once added."""
    files = _pictures(h, b["files"])
    if len(files) > 1:
        return [{"files": [os.path.basename(p) for p in files[:SHEET * SHEETS]], **({"not_shown": [os.path.basename(p) for p in files[SHEET * SHEETS:]]} if len(files) > SHEET * SHEETS else {}), "then": "look with one file to see it closely; add_photos adds those chosen"}, *_sheets([(os.path.basename(p), p) for p in files])]
    im, told = lens.read(files[0])
    (W, H), w = im.size, max(8, min(im.width, float(b.get("wide") or im.width)))
    u, v = _middle_of(b, os.path.basename(files[0]), W, H)
    part, k = _part(im, (u - w / 2, v - w * H / W / 2, w, w * H / W), WIDE)
    _ruler(part, u - w / 2, v - w * H / W / 2, k)
    return [{"file": os.path.basename(files[0]), "size": [W, H], "device": told.get("device"), "added": False}, _picture(part)]


def _known(h, b):
    shown, told = {p["mark"] for c in photos.load(h.path_of_site) for p in c.get("marks", [])}, set()
    with h.lock:
        kept = net.load(h.path_of_site)
        had, sizes, echo = {m["id"] for m in kept["marks"]}, len(kept["ties"]), []

        def mark(name):
            try:
                return _find(kept["marks"], name, "mark")
            except ValueError:
                used = {m["id"] for m in kept["marks"]}
                kept["marks"].append({"id": next(k for k in (f"{h.tag}mark-{n}" for n in range(1, len(used) + 2)) if k not in used), "name": str(name).strip()})
                return kept["marks"][-1]
        for q in b.get("marks", []):
            if q.get("remove"):
                m = _find(kept["marks"], q["mark"], "mark")
                for k in ("ground", "sure_m", "outline", "check", "height_m"):
                    m.pop(k, None)
                continue
            m = mark(q["mark"])
            same = lambda k, a, b: k in q and k not in m and "x" in m and all(round(v, 2) == round(w, 2) for v, w in zip(a, b))
            if same("height_m", [q.get("height_m")], [m.get("z")]) or "ground" not in m and same("plan", q.get("plan", ()), [m.get("x"), m.get("y")]):
                echo.append(m["name"])
            if "plan" not in q:
                if "height_m" not in q:
                    raise ValueError(f"{q['mark']}: what is known of it? plan, height_m, or remove")
                m["height_m"] = q["height_m"]
                continue
            m["ground"] = q["plan"]
            told.add(m["id"])
            for k in ("sure_m", "outline", "check", "height_m"):
                if q.get(k) or k in q and k == "height_m":
                    m[k] = q[k]
                else:
                    m.pop(k, None)
        same_size = lambda t: (t["kind"], sorted(t["marks"]) if t["kind"] in ("apart", "tall", "level") else t["marks"])  # told in any order
        flat = lambda q: [{**{k: v for k, v in q.items() if k != "size"}, "kind": "apart", "marks": [q["marks"][i], q["marks"][j]], "metres": round(m, 4)} for i, j, m in zip((0, 2, 1, 3, 0, 1), (1, 3, 2, 0, 2, 3), (q["size"][0],) * 2 + (q["size"][1],) * 2 + (math.hypot(*q["size"]),) * 2)]
        square = lambda q: [{**{k: v for k, v in q.items() if k != "size"}, "kind": "square", "marks": [q["marks"][i] for i in c]} for c in ((0, 1, 2), (1, 2, 3), (2, 3, 0))]
        for q in [r for q in b.get("sizes", []) for r in ([q] if q["kind"] != "rectangle" else flat(q) if "size" in q else flat({**q, "size": (1, 1)}) + square(q) if q.get("remove") else square(q))]:
            t = {"kind": "line" if q["kind"] == "even" else q["kind"], "marks": [mark(n)["id"] for n in q["marks"]], **({"even": True} if q["kind"] == "even" else {}), **{k: q[k] for k in ("metres", "sure_m") if k in q}, **({"photo": _find(photos.load(h.path_of_site), q["photo"], "photo")["id"]} if q.get("photo") else {})}
            kept["ties"] = [o for o in kept["ties"] if same_size(o) != same_size(t)] + ([] if q.get("remove") else [t])
        if b.get("sizes"):
            for m in kept["marks"]:  # it is told by its rank among the sizes, which has just changed
                if m.get("by", [None])[0] == "tie":
                    del m["by"]
        if sizes == len(kept["ties"]) and b.get("sizes") and all(q.get("remove") for q in b["sizes"]):
            raise ValueError("no such size is known, nothing was changed: known without anything lists them")
        if b.get("marks") or b.get("sizes"):  # only asked: nothing is written, the page has nothing to read again
            net.save(h.path_of_site, kept)
    if b.get("marks") or b.get("sizes"):
        return [{"marks_known": sum("ground" in m for m in kept["marks"]), "sizes_known": len(kept["ties"]), **({"new_marks": new} if had and (new := [m["name"] for m in kept["marks"] if m["id"] not in had]) else {}),
                 **({"worked_out_by_adjust": echo, "then": "these places or heights are what adjust read from the clicks: given back as known they prove nothing, and every margin that rests on them looks better than it is. Take them off (remove) unless you know them from elsewhere; for things as high as each other use the size level"} if echo else {}), **_told_only([m for m in kept["marks"] if m["id"] in told and m["id"] not in shown])}]
    name = {o["id"]: o["name"] for o in photos.load(h.path_of_site) + kept["marks"]}
    return [{"marks": [{"mark": m["name"], "plan": m["ground"], **{k: m[k] for k in ("sure_m", "outline", "height_m", "check") if k in m}} for m in kept["marks"] if "ground" in m],
             **({"heights": high} if (high := {m["name"]: m["height_m"] for m in kept["marks"] if "height_m" in m and "ground" not in m}) else {}),
             "sizes": [{**t, "marks": [name[k] for k in t["marks"]], **({"photo": name.get(t["photo"], t["photo"])} if "photo" in t else {})} for t in kept["ties"]]}]


def _base(h, b):
    folder = photos.folder(h.path_of_site)
    path, out = os.path.join(folder, "base.json"), {}
    read = lambda p: Path(_file(h, p)).read_text(encoding="utf-8-sig")
    with h.lock:
        try:
            origin = json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            origin = {}
        origin.update({k: b[k] for k in ("place", "plan", "turn_deg") if k in b})
        s, save = _site(h), []  # nothing is written before all is read and right
        if "extent" in b:
            s = {**s, "extent": dict(zip(("width_m", "height_m"), b["extent"]))}
        if "level" in b:
            s = {**s, "settings": {**s.get("settings", {}), "ground_level_m": sitefile.SETTINGS["ground_level_m"] if b["level"] else .5}}
        if e := sitefile.errors(s):
            raise ValueError("; ".join(e))
        if {"extent", "level"} & set(b):
            save.append(lambda: sitefile.save(h.path_of_site, s))
        extent, sure = s["extent"], b.get("sure_m", .3)
        if {"outlines", "heights", "aerial"} & set(b) and not {"place", "plan"} <= set(origin):
            raise ValueError("where is the plan? give place, in the coordinates of these files, and plan, the point it falls on")
        if "outlines" in b:
            name = os.path.splitext(os.path.basename(b["outlines"]))[0]
            r, kept = net.outlines(json.loads(read(b["outlines"])), origin, name, sure), net.load(h.path_of_site)
            if not any(-extent["width_m"] < m["ground"][0] < 2 * extent["width_m"] and -extent["height_m"] < m["ground"][1] < 2 * extent["height_m"] for m in r["marks"]):
                raise ValueError("these outlines fall beside the plan: is the place told in the same coordinates?")
            new = {m["id"] for m in r["marks"]}
            kept["marks"] = [m for m in kept["marks"] if m["id"] not in new] + r["marks"]
            if e := net.errors(kept):
                raise ValueError("; ".join(e))
            save.append(lambda: net.save(h.path_of_site, kept))
            out["outlines"] = [{"name": o["name"], "corners": [m["name"] for m in r["marks"] if m["outline"] == o["name"]], "points": [[round(v, 2) for v in p] for p in o["points"]]} for o in r["outlines"]]
        if "heights" in b:
            g = net.survey(read(b["heights"]), origin, extent)
            save.append(lambda: net.keep_heights(h.path_of_site, g))
            Z = [v - g["zero"] for r in g["rows"] for v in r]
            out["heights"] = {"lowest_m": round(min(Z), 2), "highest_m": round(max(Z), 2), "every_m": g["step_m"]}
        if "aerial" in b:
            file = _file(h, b["aerial"])
            stem, end = os.path.splitext(file)
            worlds = [p for p in (stem + end[:2] + end[-1:] + "w", stem + ".wld", file + "w") if os.path.exists(p)]
            if not worlds and "edges" not in b:
                raise ValueError("where does this image lie? no world file is beside it: give edges, or add it with add_photos and click known marks in it")
            im, told = lens.read(file)
            k, P, name = told.get("shrunk", 1), photos.load(h.path_of_site), os.path.splitext(os.path.basename(file))[0]
            lies = net.aerial([round(v / k) for v in im.size], b["edges"] if "edges" in b else read(worlds[0]), origin, sure, extent, k)
            old = next((c for c in P if c["name"].lower() == name.lower()), None)
            if old and old["image"] != list(im.size):
                raise ValueError(f"another photo is named {name}: rename the file of the aerial image and its world file")
            c = {"points": [], **(old or {"id": next(i for i in (f"{h.tag}aerial-{n}" for n in range(1, 999)) if all(c["id"] != i for c in P))}), "name": name, "image": list(im.size), **lies}
            P = [c if o is old else o for o in P] if old else [*P, c]
            if e := photos.errors(P):
                raise ValueError("; ".join(e))
            save += [lambda: _store(im, folder, c), lambda: photos.save(h.path_of_site, P)]
            out["aerial"] = {"photo": name, "wide_m": round(im.width * lies["metres_px"], 1), "cm_a_pixel": round(100 * lies["metres_px"], 1)}
        os.makedirs(folder, exist_ok=True)
        for f in save:
            f()
        sitefile.write(path, json.dumps(origin))
    return [{"base": origin, "extent": extent, "ground": "its survey" if net.heights(h.path_of_site) else f"level to {up} m" if (up := _site(h).get("settings", {}).get("ground_level_m", sitefile.SETTINGS["ground_level_m"])) <= sitefile.SETTINGS["ground_level_m"] else f"not level, as told: the photos find how high each mark is, about {up} m more or less", **out}, *_status(h, {})[1:]]


def _unseen(h, placed, x, y, do, far=math.inf, up=.05):
    """Why no photo shows a place: the closest that have it in their picture are named, each with what is wrong. `far`: those farther are not used."""
    if not placed:
        return f"no placed photo shows this place: none is placed yet, adjust first; or {do}"
    z = photos.relief(net.load(h.path_of_site)["marks"])(x, y)
    near_by = sorted((math.dist((x, y), (c["x"], c["y"])), c["id"], c) for c in placed if c.get("view") != "above" and (uv := photos.eye(c).project(x, y, z)) and all(0 < v < w for v, w in zip(uv, c["image"])))
    g, s = _ground(h, _site(h)), _site(h)
    read = {o["id"]: L for o in solid_ai.solid.load(h.path_of_site) if (L := [r["metres"] for r in o.get("reads", []) if "metres" in r])}

    def wrong(c, d):
        if d >= far or not (p := g.hides(c, x, y, up)):
            return "too far" if d >= far else "too near"

        def off(e):
            P, line = outline(e["shape"]), e["does"] == "line"
            return 0 if not line and inside(P, *p) else max(0, near(P if line else [*P, P[0]], *p) - g.step)

        def tall(e):
            low = g.made.get(e["id"], {}).get("see_through")
            return max(read[e["id"]]) if e["id"] in read else e.get("height_m", g.set.get(f"height_{e['does']}_m", 0) if low else math.inf)
        who = min((e for e in s["elements"] if e["does"] in solid_ai.solid.STANDS), key=lambda e: (off(e), -tall(e)), default=None)  # of those that touch there, the tallest
        return f"{who['name'] if who else 'something drawn'} stands before it"
    why = "in " + ", in ".join(f"{c['name']}, {d:.0f} m away, {wrong(c, d)}" for d, _, c in near_by[:3]) if near_by else f"it is out of the picture in all {len(placed)} of them"
    return f"no placed photo shows this place: {why}; or {do}"


def _above(h, b):
    P, kept, s = [c for c in photos.load(h.path_of_site) if photos.laid(c)], net.load(h.path_of_site)["marks"], _site(h)
    if not .1 <= b["wide_m"] <= 100:
        raise ValueError("wide_m is 0.1 to 100 metres")
    x, y, _ = _spot(h, b["at"])
    up, ground = b["at"].get("up_m", 0), photos.relief(kept)
    relief = lambda X, Y: ground(X, Y) + up
    wide, g, size, seen = float(b["wide_m"]), _ground(h, s), 390, []
    if b.get("photos"):
        P = [_find(P, n, "placed photo") for n in b["photos"]]
    for c in P:
        uv, far = photos.eye(c).project(x, y, relief(x, y)), 0 if c.get("view") == "above" else math.dist((x, y), (c["x"], c["y"]))
        if uv and all(0 < v < w for v, w in zip(uv, c["image"])) and (b.get("photos") or not far or far < 40 and not g.hides(c, x, y, up + .05)):
            seen.append((far / c["focal_px"] * max(c["image"]) if far else 0, c["id"], c, uv))
    if not seen:
        raise ValueError(_unseen(h, P, x, y, "name the photos to look in", 40, up + .05))
    first = 1 if b.get("plan") else 0
    seen = sorted(seen, key=lambda q: q[:2])[:6 - first]
    n, cols = 13, min(3, len(seen) + first)
    sheet = Image.new("RGB", (cols * (size + 6), math.ceil((len(seen) + first) / cols) * (size + 6)))
    if first:
        tile = solid_ai.from_above(h, x, y, wide, size)
        _write(ImageDraw.Draw(tile), (6, 4), "the plan", (255, 255, 255), 14)
        sheet.paste(tile, (0, 0))
    for i, (_, _, c, uv) in enumerate(seen, first):
        eye, k = photos.eye(c), size / wide
        on = lambda px, py: (lambda X, Y: eye.project(X, Y, relief(X, Y)) or (-9999, -9999))(x + (px - size / 2) / k, y + (py - size / 2) / k)
        X = [round(size * j / (n - 1)) for j in range(n)]
        at = [[on(px, py) for px in X] for py in X]
        tile = _open(h, c).transform((size, size), Image.MESH, [((X[p], X[q], X[p + 1], X[q + 1]), (*at[q][p], *at[q + 1][p], *at[q + 1][p + 1], *at[q][p + 1])) for p in range(n - 1) for q in range(n - 1)], Image.BICUBIC)
        d, near = ImageDraw.Draw(tile), {p["mark"] for p in c.get("marks", [])}
        for m in kept:
            if "x" in m and abs(m["x"] - x) < wide / 2 and abs(m["y"] - y) < wide / 2 and not m.get("raised"):
                q = (m["x"] - x) * k + size / 2, (m["y"] - y) * k + size / 2
                _cross(d, *q, GREEN if m["id"] in near else PINK)
                _write(d, (q[0] + 8, q[1] - 16), m["name"], GREEN if m["id"] in near else PINK, 13)
        step = next(v for v in (.1, .2, .5, 1, 2, 5, 10, 50) if v * k > 50)
        d.line((10, size - 10, 10 + step * k, size - 10), fill=(255, 255, 255), width=3)
        _write(d, (12, size - 30), f"{step:g} m", (255, 255, 255), 13)
        _write(d, (6, 4), c["name"], (255, 255, 255), 14)
        sheet.paste(tile, (i % cols * (size + 6), i // cols * (size + 6)))
        w = c["image"][0] / 4
        h.looked(c, "/api/photo/" + c["id"], (uv[0] - w / 2, uv[1] - w * c["image"][1] / c["image"][0] / 2, w))
    return [{"middle": [round(x, 2), round(y, 2)], **({"up_m": up} if up else {}), "wide_m": wide, "photos": [c["name"] for _, _, c, _ in seen]}, _picture(sheet)]


def _middle_of(b, name, W, H):
    """The middle asked for of a picture, in pixels of the full photo: past its edges, there is only black."""
    u, v = b.get("centre") or (W / 2, H / 2)
    if not (0 <= u <= W and 0 <= v <= H):
        raise ValueError(f"centre {[u, v]} is not in {name}, {W} x {H} pixels: it is told in pixels of the full photo")
    return u, v


def _look(h, b):
    from .editor import view as laid_over
    if Image is None:
        raise ValueError(PILLOW)
    if {"colour_of", "view"} & set(b):
        b = _swatch(h, b)
    if b.get("files"):
        return _unadded(h, b)
    if b.get("views"):
        return [o for v in b["views"] for o in _look(h, {**v, "bare": b.get("bare")})]
    if b.get("at"):
        return _around(h, b)
    if not b.get("photo"):
        raise ValueError("look at what? photo, one already added, views for several, or files")
    c, kept, s = _find(photos.load(h.path_of_site), b["photo"], "photo"), net.load(h.path_of_site)["marks"], _site(h)
    W, H = c["image"]
    w = max(8, min(W, float(b.get("wide") or W)))
    u, v = _middle_of(b, c["name"], W, H)
    x, y, tall = u - w / 2, v - w * H / W / 2, w * H / W
    view = h.looked(c, "/api/photo/" + c["id"], (x, y, w), taken=[c["image"], c.get("was")]).get("n")
    whole = _open(h, c)
    im, k = _part(whole, (x, y, w, tall), WIDE)
    d, on = ImageDraw.Draw(im), lambda p: ((p[0] - x) * k, (p[1] - y) * k)
    out = {"photo": c["name"], "view": view, "shown": {"left": round(x, 1), "top": round(y, 1), "wide": round(w, 1), "enlarged": round(k, 2)}, "placed": photos.laid(c)}
    if part := b.get("colour_of"):
        L = [{"of": [round(v, 1) for v in o], "photo": _hex(mean), **({"mixed": VERY_MIXED} if mixed else {})} for o in part for mean, mixed in [_mean(whole, o)]]
        out["colour"] = L[0] if len(L) == 1 else L
        for o in part:
            d.rectangle((*on(o), *on((o[0] + o[2], o[1] + o[3]))), outline=(255, 255, 0), width=2)
    if not b.get("bare"):
        for p in laid_over(s, c, photos.relief(kept))["plan"]:
            d.line([on(q) for q in p["points"]], fill=BLUE, width=2)
        gaps, name = {(g["mark"], g.get("at")): g for g in net.seen(c, kept, s.get("settings"))}, {m["id"]: m["name"] for m in kept}
        for p in c.get("marks", []):
            q, g = on(p["image"]), gaps.get((p["mark"], p.get("at")), {})
            if g.get("seen"):
                d.line([q, on(g["seen"])], fill=PINK, width=2)
            _cross(d, *q, GREEN)
            _write(d, (q[0] + 8, q[1] - 22), name.get(p["mark"], p["mark"]) + (" (top)" if p.get("at") == "top" else "") + (f" · {g['cm']:.0f} cm" if "cm" in g else ""), GREEN)
        if photos.laid(c):
            eye, near, said = photos.eye(c), [], {(p["mark"], p.get("at")) for p in [*c.get("marks", []), *c.get("unseen", [])]}
            said |= {(k, None) for k, how in said if how == "side"}  # its foot is hidden, it was said
            tops = {p["mark"] for o in photos.load(h.path_of_site) for p in o.get("marks", []) if p.get("at") == "top"}
            g = _ground(h, s) if c.get("view") != "above" else None
            for m in kept:
                for how in (None, "top") if "x" in m and c.get("view") != "above" and m["id"] in tops else (None,) if "x" in m else ():
                    z = m["top"] if how else m["z"]
                    q = None if (m["id"], how) in said else eye.project(m["x"], m["y"], z)
                    if q and x < q[0] < x + w and y < q[1] < y + tall and 0 < q[0] < W and 0 < q[1] < H and not (g and g.hides(c, m["x"], m["y"], z)):
                        near.append({"mark": m["name"], **({"at": how} if how else {}), "image": [round(v, 1) for v in q]})
                        (a, b2) = on(q)
                        d.ellipse((a - 9, b2 - 9, a + 9, b2 + 9), outline=PINK, width=2)
                        _write(d, (a + 11, b2 - 8), m["name"] + (" (top)" if how else ""), (255, 150, 205), 14)
            if near:
                out["expected_not_clicked"] = near
    _ruler(im, x, y, k)
    if view is not None:
        _write(ImageDraw.Draw(im), (im.width - 140, im.height - 26), f"view {view}", (255, 255, 0))  # whoever only sees the picture can click in it
    return [out, _picture(im)]


def _sides(h, x, y, up, reach, only=None, through=False):
    """The placed photos that show what is `up` above a place, one of each side first, then the closest ones: [(pixels a metre takes there,
    the side it is seen from, its pixel, the photo)]. What is drawn there goes as far as `reach` round it, and does not hide itself.
    `only`: in that photo alone. `through`: whatever is drawn before it."""
    z, g, best = photos.relief(net.load(h.path_of_site)["marks"])(x, y), _ground(h, _site(h)), []
    for c in photos.load(h.path_of_site):
        if not photos.laid(c) or c.get("view") == "above" or only not in (None, c["name"]):
            continue
        far = math.dist((x, y, z), (c["x"], c["y"], z + c["height_m"]))
        uv = photos.eye(c).project(x, y, z + up)
        if far > .3 and uv and all(0 < v < w for v, w in zip(uv, c["image"])) and (through or not g.hides(c, *(p + (q - p) * min(1, reach / far) for p, q in ((x, c["x"]), (y, c["y"]))), up)):
            best.append((c["focal_px"] / far, math.degrees(math.atan2(c["y"] - y, c["x"] - x)) % 360, uv, c["name"]))
    best.sort(key=lambda q: -q[0])
    sides = [int(q[1] // 45) for q in best]
    return [best[i] for i in sorted(range(len(best)), key=lambda i: (sides[:i].count(sides[i]), i))]


def _around(h, b):
    """An object told by its place alone, in the photos that show it: who models it needs all its sides, and the scale of each picture."""
    wide, out = float(b.get("wide_m") or 2), []
    if not .05 <= wide <= 50:
        raise ValueError("wide_m is 0.05 to 50 metres")
    x, y, _ = _spot(h, b["at"])
    P = [c for c in photos.load(h.path_of_site) if photos.laid(c) and c.get("view") != "above"]
    only, hidden = _find(P, b["photo"], "placed photo")["name"] if b.get("photo") else None, {}
    if not (best := _sides(h, x, y, wide / 5, wide / 2, only, through=only is not None)):
        why = lambda do: _unseen(h, [c for c in P if only in (None, c["name"])], x, y, do, up=wide / 5)
        if not (best := _sides(h, x, y, wide / 5, wide / 2, only, through=True)):
            raise ValueError(why("look at the photos one by one"))
        best, hidden = best[:2], {"hidden": why("what is drawn is wrong: the closest are shown all the same, judge by them")}
    for k, way, uv, name in best[:8]:
        said, im = _look(h, {"photo": name, "centre": [round(v, 1) for v in uv], "wide": round(max(40, wide * k)), "bare": b.get("bare")})
        out += [{**said, "seen_from_deg": round(way), "pixels_per_metre": round(k, 1)}, im]
    out[0] = {"place": [round(x, 2), round(y, 2)], "how": "seen_from_deg: on which side of the object the photo was taken, 0 along x, 90 down the plan, as front_deg. pixels_per_metre: of the full photo, at that place, for a size across the view; measure gives a distance on the ground", **({"also_in": [q[3] for q in best[8:]]} if len(best) > 8 else {}), **hidden, **out[0]}
    return out


def _middle(q):
    """A click told by the sides of a round thing, or by the four corners of a flat one: its middle, as the photo shows it."""
    if "is" in q:
        if more := {"image", "sides", "corners", "remove", "unseen"} & set(q):
            raise ValueError(f"{q['mark']}: `is` renames a click where it stands, without {', '.join(sorted(more))}; none of these clicks was kept")
        return q
    if "sides" in q:
        a, b = q["sides"]
        q = {**q, "image": [round((a[k] + b[k]) / 2, 2) for k in (0, 1)]}
    elif "corners" in q:
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = q["corners"]  # where the diagonals cross: not the mean, what is far looks smaller
        det = (cx - ax) * (dy - by) - (cy - ay) * (dx - bx)
        t = ((bx - ax) * (dy - by) - (by - ay) * (dx - bx)) / det if det else -1
        if not 0 < t < 1:
            raise ValueError("the four corners must be given in turn, going round")
        q = {**q, "image": [round(ax + t * (cx - ax), 2), round(ay + t * (cy - ay), 2)]}
    if "image" not in q and not q.get("remove") and not q.get("unseen"):
        raise ValueError(f"{q['mark']}: where? give image, sides or corners; none of these clicks was kept")
    return {k: v for k, v in q.items() if k not in ("sides", "corners")}


def _in_photo(h, q):
    """A click, or a place, told in a picture of look, brought back to the pixels of the photo."""
    if "view" not in q:
        return q
    who = q.get("mark", "a place")
    o = next((o for o in h.looks if o["n"] == q["view"] and "taken" in o), None)
    if not o:
        raise ValueError(f"{who}: no picture kept has the number {q['view']}: it is the `view` of a picture given by look, and they are forgotten when the editor starts again; look again; nothing was kept")
    if not (c := next((c for c in photos.load(h.path_of_site) if [c["id"], c["image"], c.get("was")] == [o["id"], *o.get("taken", ())]), None)):
        raise ValueError(f"{who}: the photo of view {q['view']} was set right or changed since, its pixels are others: look again and give its number; nothing was kept")
    if "photo" in q:
        _find([c], q["photo"], f"view {q['view']} of")
    (x, y, w), (W, H) = o["box"], c["image"]
    high = WIDE * H / W

    def back(p):
        if not (0 <= p[0] <= WIDE and 0 <= p[1] <= high):
            raise ValueError(f"{who}: {p} is not in view {q['view']}, {WIDE} x {high:.0f} pixels; without `view`, pixels are those of the full photo. Nothing was kept")
        return [round(x + p[0] * w / WIDE, 2), round(y + p[1] * w / WIDE, 2)]
    return {**{k: v for k, v in q.items() if k != "view"}, "photo": c["name"], **({"image": back(q["image"])} if "image" in q else {}), **{k: [back(p) for p in q[k]] for k in ("sides", "corners", "points") if k in q}}


def _click(h, b):
    P, kept, by = photos.load(h.path_of_site), net.load(h.path_of_site)["marks"], {}
    known = {str(m[k]).strip().lower() for m in kept for k in ("id", "name")} | {q["mark"].strip().lower() for q in b["clicks"] if not q.get("remove") and not q.get("unseen")}
    if b.get("photo"):
        _find(P, b["photo"], "photo")
    refused, twice, seen = [], [], {}

    def put(q):
        if m := _same_name(kept, q["mark"]):
            q = {**q, "mark": m["name"]}
        if "is" in q and (m := _same_name(kept, q["is"])):
            q = {**q, "is": m["name"]}
        given = _in_photo(h, q)
        if not (name := given.get("photo") or b.get("photo")):
            raise ValueError(f"{q['mark']}: in which photo? No click was kept")
        c, q = _find(P, name, "photo"), _middle(given)
        if (q.get("remove") or q.get("unseen") or "is" in q) and q["mark"].strip().lower() not in known:
            _find(kept, q["mark"], "mark")
        if "image" in q and not all(0 <= v <= size for v, size in zip(q["image"], c["image"])):
            raise ValueError(f"{q['mark']}: {q['image']} is not in the image of {c['name']}, {c['image'][0]} x {c['image'][1]}; no click was kept")
        if not q.get("px", 1) > 0:
            raise ValueError(f"{q['mark']}: px is how many pixels the click may be off, more than 0; no click was kept")
        if "image" in q and q.get("at") != "top":
            if (key := (c["id"], q["mark"].strip().lower())) in seen:
                twice.append(f"{q['mark']} in {c['name']}: {seen[key]}, then {q.get('at', 'foot')}")
            seen[key] = q.get("at", "foot")
        by.setdefault(c["id"], []).append((q, given))

    whole = any("is" in q for q in b["clicks"])  # names exchanged go together, or not at all
    for q in b["clicks"]:
        try:
            put(q)
        except ValueError as e:
            if whole or len(b["clicks"]) == 1:
                raise
            refused.append({"mark": q["mark"], "why": re.sub(r"[;.] (no|nothing)[ \w]* was kept", "", str(e), flags=re.I)})
    if not by:
        raise ValueError("; ".join(o["why"] for o in refused) + "; no click was kept")
    told, out, sheets = iter(h.clicks({"clicks": [{**q, "photo": k} for k, L in by.items() for q, _ in L]})["clicks"]), [], []
    told = {k: [next(told) for _ in L] for k, L in by.items()}
    for c in P:
        if c["id"] in by:
            r, sheet = _clicked(h, c, told[c["id"]], *zip(*by[c["id"]]))
            out += [{**({"photo": c["name"]} if len(by) > 1 else {}), **o} for o in r]
            sheets += sheet
    bent = {i for c in P if c["id"] in by for i in (photos.step([c], sitefile.EMPTY, Image is not None) or {"photos": ()})["photos"]}
    return [{**(_first(h, "lens") if bent else {}), "clicks": out, **({"refused": refused, "kept": "all the others"} if refused else {}), **({"given_twice": twice, "then": "a mark has one click in a photo, beside its top: only the last was kept"} if twice else {})}, *sheets]


def _top_known(h, c, k):
    """Whether the last adjustment had something to tell how tall a mark is: before that, its top is only a guess."""
    kept = net.load(h.path_of_site)
    m = next(m for m in kept["marks"] if m["id"] == k)
    said = [t["metres"] for t in kept["ties"] if t["kind"] == "tall" and "metres" in t and k in t["marks"]]
    if said:
        return abs(m["top"] - m["z"] - said[0]) < .1
    return any(p["mark"] == k and p.get("at") == "top" for o in photos.load(h.path_of_site) if o["id"] != c["id"] for p in o.get("marks", []))


def _flat(c, uv, s):
    """How far the place of a foot goes when its click is a click's worth lower, or its ground 10 cm higher, when that is much: a foot
    seen nearly level tells its place from one photo only as well as that. None when it is seen well."""
    if not photos.laid(c) or c.get("view") == "above":
        return None
    eye, px = photos.eye(c), net._worth(c, s)
    z = c["height_m"] - s["photo_height_m"]  # the ground where the photo was taken
    at, *beside = eye.ground(*uv, z), eye.ground(uv[0], uv[1] + px, z), eye.ground(*uv, z + .1)
    if not at:
        return "above the horizon of this photo as it is placed now. If the foot does show there, the photo is placed or tilted wrong, or the ground rises: click other marks in it, then adjust"
    far = [math.dist(at[:2], q[:2]) if q else math.inf for q in beside]
    return f"seen nearly level, {at[2]:.0f} m away: this photo alone may put it {far[0]:.1f} m off for one click's worth of pixels, {far[1]:.1f} m if it stands 10 cm higher" if max(far) > s["mark_lost_m"] / 2 else None


def _clicked(h, c, r, asked, clicks):
    """The clicks just kept in one photo: what is told of each, and the picture that shows them enlarged."""
    had = {p["mark"]: p.get("at", "foot") for p in c.get("marks", []) if p.get("at") != "top"}
    for q, o in zip(asked, r):
        if "image" in q and not q.get("remove") and not q.get("unseen") and (now := o.get("at", "foot")) != "top" and had.get(o["mark"], now) != now:
            o["replaces"] = f"its {had[o['mark']]} in this photo"
    s = {**sitefile.SETTINGS, **_site(h).get("settings", {})}
    raised = {m["name"] for m in net.load(h.path_of_site)["marks"] if m.get("raised")}
    for q, o in zip(asked, r):
        if "image" in q and not (q.get("remove") or q.get("unseen") or o.get("at") or o["name"] in raised) and (told := _flat(c, q["image"], s)):
            o["foot"] = told + ". Is its foot really seen, not hidden by grass or a crest? If not: `at` side, or top. On a terrace or a step: `at` high. Else click it in a photo taken closer"
    shown = [(q, o, given) for q, o, given in zip(asked, r, clicks) if "image" in q and not q.get("remove") and not q.get("unseen")]
    for o in r:
        o["id"], o["mark"] = o["mark"], o.pop("name")
        if o.get("doubt"):
            o["doubt"] = "far from where the last adjustment expects it: the same thing?"
        if o.get("at") == "top" and "px" in o and not _top_known(h, c, o["id"]):
            for k in ("px", "cm", "doubt"):
                o.pop(k, None)
            o["not_compared"] = "how tall it is was not known at the last adjust: adjust, then see"
        del o["id"]
    if not shown or Image is None:
        return r, []
    im, n, size, reach = _open(h, c), min(4, len(shown)), 300, {**sitefile.SETTINGS, **_site(h).get("settings", {})}["click_sharper_px"]
    sheet = Image.new("RGB", (n * (size + 6), math.ceil(len(shown) / n) * (size + 6)))
    for i, (q, o, given) in enumerate(shown):
        (u, v), shape = q["image"], given.get("sides") or given.get("corners") or [q["image"]]
        wide = max(PROOF * max(1, c["image"][0] / 2000), 2.6 * max(math.dist((u, v), p) for p in shape))
        part, k = _part(im, (u - wide / 2, v - wide / 2, wide, wide), size)
        d = ImageDraw.Draw(part)
        _ruler(part, u - wide / 2, v - wide / 2, k)
        if len(shape) > 1:
            d.line([((x - u) * k + size / 2, (y - v) * k + size / 2) for x, y in (*shape, shape[0])], fill=BLUE, width=1)
        if "image" in given and c.get("view") != "above" and (s := lens.sharper(im, (u, v), reach)) and s["moved_px"] >= 1:
            o["sharper"] = s
            _cross(d, (s["image"][0] - u) * k + size / 2, (s["image"][1] - v) * k + size / 2, BLUE, 16)
        _cross(d, size / 2, size / 2, PINK, 16)
        _write(d, (40, size - 24), o["mark"], (255, 255, 255), 15)
        sheet.paste(part, (i % n * (size + 6), i // n * (size + 6)))
    return r, [_picture(sheet)]


def _lens(h, b):
    c = _find(photos.load(h.path_of_site), b["photo"], "photo")
    if "cropped" in b:
        with h.lock:
            P = photos.load(h.path_of_site)
            c = _find(P, c["id"], "photo")
            c.pop("centre", None)
            c.pop("cropped", None)
            if b["cropped"]:
                c["cropped"] = True
            photos.save(h.path_of_site, P)
        if b["cropped"]:
            return [{"photo": c["name"], "then": "the middle of its lens is worked out by adjust: six marks or more in this photo"}]
    if b.get("device"):
        with h.lock:
            P = photos.load(h.path_of_site)
            for name in {c["name"], *b.get("photos", [])}:
                _find(P, name, "photo")["device"] = b["device"]
            photos.save(h.path_of_site, P)
    r = h.long(h.settle, {**{k: b[k] for k in ("straight", "upright", "sure", "wrong", "confirm", "undo") if k in b}, **({"kind": {"ordinary": "flat"}.get(b["kind"], b["kind"])} if b.get("kind") else {}), "photo": c["id"]})
    c = _find(photos.load(h.path_of_site), c["id"], "photo")
    im, k = _part(_open(h, c), (0, 0, *c["image"]), WIDE)
    d, given = ImageDraw.Draw(im), c.get("lines", []) + c.get("uprights", [])
    for L in r["found"]:
        P, colour = [(x * k, y * k) for x, y in L["points"]], GREEN if L["agrees"] else ORANGE
        d.line(P, fill=colour, width=2)
        _write(d, (P[len(P) // 2][0] + 4, P[len(P) // 2][1] - 8), str(L["n"]), colour, 14)
    for L in given:
        P = [(x * k, y * k) for x, y in L]
        d.line((P[0], P[-1]), fill=PINK, width=1)  # what it should be, and what the image shows
        for x, y in P:
            d.ellipse((x - 2, y - 2, x + 2, y + 2), outline=BLUE)
    name = {o["id"]: o["name"] for o in photos.load(h.path_of_site)}
    out = {"photo": c["name"], "settled": r["settled"], "set_right": r["corrected"], "size": c["image"], "same_device": [name[i] for i in r["with"]], **{k: r[k] for k in ("lens", "distortion", "bent_px", "left_px") if k in r},
           "lines_that_agree": f"{r['lines']} of {r['of']}", "may_be_wrong_by_px": round(r["doubt"] * max(c["image"])) if "doubt" in r else 0, **({"click_px": r["click_px"]} if "click_px" in r else {})}
    if "click_px" in r:
        out["poor_image"] = f"small or blurred: a click in it is good to {r['click_px']} px at best; give that as its px, or take a sharper photo"
    if "told" in r:
        out["then"] = f"kept as {b.get('kind') or r['told']}: the lines do not tell how strong it is, adjust finds it from the marks, six or more in this photo"
    if not r["settled"]:
        out["then"] = "show one to three long things straight in reality, best near the edges of the image, by their two ends (straight), or numbers of green lines you are certain of (sure); wrong: those that are curved in reality"
        if r.get("odd"):
            out["then"] = "many straight things are left bent a little by every lens known here: it is best left as it is, its clicks near the edges of the image worth less; confirm only if the picture looks straighter with it"
    return [out, _picture(im)]


def _everywhere(h, P, kept, m):
    """One mark in all the photos where it is clicked, and where each of them alone puts it: a place on the ground for its foot, for the
    rest the line of sight."""
    marks = kept["marks"]
    s, rows, feet, lines = {**sitefile.SETTINGS, **_site(h).get("settings", {})}, [], [], {}
    for c in P:
        for p in c.get("marks", []):
            if p["mark"] == m["id"]:
                rows.append((c, p, o := {"photo": c["name"], **({"at": p["at"]} if "at" in p else {})}))
                if not photos.laid(c):
                    o["photo_without_place"] = True
                elif c.get("view") == "above" or not p.get("at") and not m.get("raised"):
                    if q := photos.spots(c, [p["image"]], marks, s)[0]:
                        o.update(plan=q[:2], margin_m=q[2])
                        feet.append(q[:2])
                else:
                    lines.setdefault(p.get("at"), []).append((photos.eye(c), p["image"]))
    crossed = next((q[:2] for how, L in lines.items() if len(L) > 1 and (q := net._crossed(L, how == "side"))), None)
    at = (m["x"], m["y"]) if "x" in m else [statistics.median(q[k] for q in feet) for k in (0, 1)] if feet else crossed
    for c, p, o in rows if at else ():
        if "plan" in o:
            o["off_m"] = round(math.dist(o["plan"], at), 2)
        elif photos.laid(c) and c.get("view") != "above":
            (dx, dy, _), x, y = photos.eye(c)._sight(*p["image"]), at[0] - c["x"], at[1] - c["y"]
            o["sight_passes_m"] = round(abs(dx * y - dy * x) / (math.hypot(dx, dy) or 1), 2)
    out = {"mark": m["name"], "place": _said(m, _hangs(h, kept, m)), "photos": [o for *_, o in rows], **({"sights_cross_at": [round(v, 2) for v in crossed]} if crossed else {})}
    if "x" not in m:
        far = max((math.dist(a, b) for a in feet for b in feet), default=0)
        amiss = max((o for *_, o in rows if "sight_passes_m" in o), key=lambda o: o["sight_passes_m"], default={"sight_passes_m": 0})
        out["no_place_because"] = ("it is clicked in no photo" if not rows else "none of these photos has a place yet: a photo needs three marks that have one, then adjust" if not feet and not lines else
                                   f"these photos put it up to {far:.1f} m apart: not the same thing in all of them, or its foot is hidden and was guessed, or it stands on something raised (a terrace, a step), where one photo alone goes wrong: then `at` high. Where off_m is large, click it again, or `at` side if its foot cannot be seen" if far > s["mark_lost_m"] else
                                   "it is seen from one side only and its foot is not clicked: click it in a photo taken from elsewhere" if not feet and not crossed else
                                   f"its click{' at ' + amiss['at'] if 'at' in amiss else ''} in {amiss['photo']} looks {amiss['sight_passes_m']} m beside the place the others give it: one of them shows something else, look at both again" if amiss["sight_passes_m"] > s["mark_sure_m"] else
                                   f"adjust was not run since it was clicked; or else its place would be good to more than {s['mark_lost_m']} m only: click it in one more photo, closer, from another side")
    if Image is None or not rows:
        return [out]
    size, shown = 390, rows[:12]
    sheet = Image.new("RGB", (min(3, len(shown)) * (size + 6), math.ceil(len(shown) / 3) * (size + 6)))
    for i, (c, p, o) in enumerate(shown):
        (u, v), wide = p["image"], c["image"][0] / 8
        if at and photos.laid(c):  # the same metres across in all of them
            wide = 2.5 / (c["metres_px"] if c.get("view") == "above" else max(1, math.dist(at, (c["x"], c["y"]))) / c["focal_px"])
        part, _k = _part(_open(h, c), (u - wide / 2, v - wide / 2, wide, wide), size)
        d = ImageDraw.Draw(part)
        _cross(d, size / 2, size / 2, GREEN, 14)
        off = o.get("off_m", o.get("sight_passes_m"))
        _write(d, (6, size - 24), c["name"] + (f" ({o['at']})" if "at" in o else "") + (f" · {off} m" if off is not None else ""), (255, 255, 255))
        sheet.paste(part, (i % 3 * (size + 6), i // 3 * (size + 6)))
        h.looked(c, "/api/photo/" + c["id"], (u - wide / 2, v - wide * c["image"][1] / c["image"][0] / 2, wide), mark=m["id"])
    return [{**out, **({"pictures": "the first 12"} if len(rows) > 12 else {})}, _picture(sheet)]


def _compare(h, b):
    P, how, kept = photos.load(h.path_of_site), AT.get(b.get("at"), b.get("at")), net.load(h.path_of_site)
    marks = kept["marks"]
    m, c = _find(marks, b["mark"], "mark"), _find(P, b["photo"], "photo") if b.get("photo") else None
    if not c or "x" not in m or not photos.laid(c):  # nothing says where it should be: what is known of it is told instead
        return _everywhere(h, P, kept, m)
    shown = h.beside({"photo": c["id"], "mark": m["id"], "at": how})
    sheet = Image.new("RGB", (606 * len(shown), 600)) if Image else None
    for n, (o, (u, v), w, r) in enumerate(shown):
        part, k = _part(_open(h, o), (u - w / 2, v - w / 2, w, w), 600)
        d = ImageDraw.Draw(part)
        if n == 0:
            d.ellipse((300 - r * k, 300 - r * k, 300 + r * k, 300 + r * k), outline=PINK, width=2)
            for p in o.get("marks", []):
                if (p["mark"], p.get("at")) == (m["id"], how):
                    _cross(d, (p["image"][0] - u + w / 2) * k, (p["image"][1] - v + w / 2) * k, GREEN)
            _ruler(part, u - w / 2, v - w / 2, k)
        else:
            _cross(d, 300, 300, GREEN, 14)
        _write(d, (40, 575), o["name"], (255, 255, 255))
        sheet.paste(part, (606 * n, 0))
    return [{"expected": [round(v, 1) for v in shown[0][1]], "clicked_elsewhere": [o["name"] for o, *_ in shown[1:]]}, _picture(sheet)]


def _named(h, r, *keys):
    """Names instead of identifiers: what the AI gave, and gives back."""
    name = {o["id"]: o["name"] for o in photos.load(h.path_of_site) + net.load(h.path_of_site)["marks"]}
    return [{k: name.get(v, v) if k in ("photo", "mark", "aim", "is") else [name.get(i, i) for i in v] if k == "with" else _named(h, v) if k == "gains" else v for k, v in g.items() if k not in ("seen", "doubt")} for g in r]


def _worst(h, clicks):
    """The clicks that do not agree with the others, the farthest off first."""
    return _some(_named(h, sorted((g for g in clicks if not g.get("unchecked")), key=lambda g: -g.get("alone_cm", math.inf))))


def _alone(h, clicks):
    """Those that nothing else checks: how far off they are cannot be told, and a figure would only mislead."""
    L = [f"{g['mark']} in {g['photo']}" for g in _named(h, clicks) if g.get("unchecked")]
    return {"checked_by_nothing": _some(L), "then": "whether these clicks are right cannot be told: click each of these marks in one more photo, or more marks in that photo"} if L else {}


def _left(h, ids):
    """Why a photo has no place: how many of its marks have one."""
    at = {m["id"]: m["name"] for m in net.load(h.path_of_site)["marks"] if "x" in m or "ground" in m}
    return [{"photo": c["name"], "marks_with_a_place": [at[p["mark"]] for p in c.get("marks", []) if p["mark"] in at and p.get("at") != "side"], "needs": 2 if c.get("view") == "above" else 3, **({"not_counted": f"{n} at side: such a click does not hold a photo, one at foot, top or high does"} if (n := sum(p.get("at") == "side" for p in c.get("marks", []))) else {})} for c in photos.load(h.path_of_site) if c["id"] in ids]


def _hangs(h, kept, m):
    """What the margin of a mark comes from: the photo, the known place or the size without which it moves most, in words."""
    if "x" not in m or not m.get("by"):
        return None
    name = {**{o["id"]: o["name"] for o in kept["marks"]}, **{c["id"]: c["name"] for c in photos.load(h.path_of_site)}}
    (kind, what), = _support(name, kept, *m["by"]).items()
    return f"{kind} {what}" if kind != "size" else f"the size {what['kind']} {' - '.join(what['marks'])}"


def _support(name, kept, kind, k):
    """A photo, a known mark, an outline or a known size, by its name."""
    if kind != "tie":
        return {kind: name.get(k, k)}
    t = kept["ties"][k]
    return {"size": {"kind": t["kind"], "marks": [name[i] for i in t["marks"]], **({"metres": t["metres"]} if "metres" in t else {})}}


def _worse(h, before):
    """The marks less sure than before the adjustment, by what moves each the most when it is left out."""
    kept, on = net.load(h.path_of_site), {}
    name = {o["id"]: o["name"] for o in photos.load(h.path_of_site) + kept["marks"]}
    for m in kept["marks"]:
        if m.get("by") and (old := before.get(m["id"])) is not None and m["margin_m"] > max(old + .02, 1.3 * old):
            on.setdefault(tuple(m["by"]), []).append(f"{m['name']} {old} -> {m['margin_m']} m")
    return {"margins_worse": _some([{"moves_most_without": _support(name, kept, *k), "marks": _some(M, 5)} for k, M in sorted(on.items(), key=lambda q: -len(q[1]))], 5)} if on else {}


def _very_near(h):
    """What was clicked less than a metre from who took the photo: the smallest slip, or a window in between, bends the plan the most there."""
    at = {m["id"]: m for m in net.load(h.path_of_site)["marks"] if "x" in m}
    near = [f"{at[p['mark']]['name']} in {c['name']}" for c in photos.load(h.path_of_site) if photos.laid(c) and c.get("view") != "above" for p in c.get("marks", []) if p["mark"] in at and math.dist([c["x"], c["y"]], [at[p["mark"]][k] for k in "xy"]) < 1]
    return {"very_near": {"clicks": _some(list(dict.fromkeys(near))), "then": "less than a metre from who took the photo: if gaps or margins grew, take these off first (click, remove), above all through a window. Things a few metres away hold the photo better"}} if near else {}


def _hang(h, weak):
    """What the unsure marks hang on: what moves the most of them when it is left out comes first. One look there tells about all."""
    kept, s = net.load(h.path_of_site), {**sitefile.SETTINGS, **_site(h).get("settings", {})}
    name, on = {o["id"]: o["name"] for o in photos.load(h.path_of_site) + kept["marks"]}, {}
    for m in weak:
        if m.get("by") and m["margin_m"] > s["mark_sure_m"]:
            on.setdefault(tuple(m["by"]), []).append(m["name"])

    most = sorted(on.items(), key=lambda q: -len(q[1]))
    short = [m["name"] for m in weak if m["margin_m"] <= s["mark_sure_m"]]
    return {**({"hang_on": [{**_support(name, kept, *k), "holds": len(M), "marks": M[:5]} for k, M in most[:5] if len(M) > 1]} if most and len(most[0][1]) > 1 else {}), **({"only_lack_a_photo": _some(short)} if short else {})}


def _shrunk(t, gone):
    """What a size still says without some of its marks, or None: a fence is still as tall, or in line, without one post."""
    left = [k for k in t["marks"] if k not in gone]
    if t.get("photo") in gone or len(left) < len(t["marks"]) and (t["kind"] not in ("tall", "level", "line") or len(left) < (3 if t["kind"] == "line" else 1 if "metres" in t else 2)):
        return None
    first = t["marks"].index(left[0])
    whole = left == t["marks"][first:first + len(left)]  # a gap in the row: no longer evenly spaced
    return {**{k: v for k, v in t.items() if k != "even" or whole}, "marks": left}


def _taken_off(P, kept, gone):
    """The photos, and the marks with what ties them, without those of these identifiers."""
    clean = lambda c: {**c, **{k: [p for p in c[k] if p["mark"] not in gone] for k in ("marks", "unseen") if k in c}}
    return [clean(c) for c in P if c["id"] not in gone], {"marks": [m for m in kept["marks"] if m["id"] not in gone], "ties": [s for t in kept["ties"] if (s := _shrunk(t, gone))]}


def _changed(P, kept, t):
    """The work with one of the `tries` done to it."""
    mark = lambda n: _find(kept["marks"], n, "mark")["id"]
    P, all_photos = json.loads(json.dumps(P)), P
    for q in t.get("lens", []):
        c = _find(P, q["photo"], "photo")
        if "was" in c and "kind" in q:
            raise ValueError(f"{c['name']} was set right from its own lines: use lens with this kind, adjust, and go back (`undo`) if it is worse")
        if q.get("alone"):
            c.pop("device", None)
        for o in P if "kind" in q else ():
            if o is c or c.get("device") and o.get("device") == c["device"] and "was" not in o:
                o.pop("lens", None)
                if q["kind"] != "ordinary":
                    o.update({"lens": q["kind"]}, **({"distortion": 0} if "distortion" in o else {}))
    swaps = {}
    for q in t.get("clicks", []):
        swaps[_find(P, q["photo"], "photo")["id"], mark(q["mark"]), AT.get(q.get("at"), q.get("at"))] = mark(q["is"]) if "is" in q else None
    for k, i, how in swaps:
        c = next(c for c in P if c["id"] == k)
        if all((p["mark"], p.get("at")) != (i, how) for p in c.get("marks", [])):
            raise ValueError(f"{_find(kept['marks'], i, 'mark')['name']} is not clicked{f' (at {how})' if how else ''} in {c['name']}")
    for c in P:
        c["marks"] = [{**p, "mark": to} for p in c.get("marks", []) if (to := swaps.get((c["id"], p["mark"], p.get("at")), p["mark"]))]
    for names in t.get("without_known", []):
        ids, before = {mark(n) for n in names}, json.dumps(kept)
        if len(ids) == 1:
            kept = {**kept, "marks": [{k: v for k, v in m.items() if m["id"] not in ids or k not in ("ground", "outline", "sure_m", "check")} for m in kept["marks"]]}
        else:
            kept = {**kept, "ties": [o for o in kept["ties"] if not set(o["marks"]) <= ids]}
        if json.dumps(kept) == before:
            raise ValueError(f"nothing is known of {', '.join(names)}: known without anything lists what is")
    return _taken_off(P, kept, {_find(all_photos + kept["marks"], n, "photo or mark")["id"] for n in t.get("without", [])})


def _tried(h, tries):
    P, kept, out, there = photos.load(h.path_of_site), net.load(h.path_of_site), [], {}
    name = {o["id"]: o["name"] for o in P + kept["marks"]}
    all_, works = [{}, *tries], {}
    for n, t in enumerate(all_):
        try:
            Q, K = _changed(P, kept, t)
            works[n] = (Q, K["marks"], K["ties"], _site(h).get("settings"), False, net.heights(h.path_of_site))
        except ValueError as e:
            works[n] = str(e)
    done = dict(zip([n for n, w in works.items() if not isinstance(w, str)], net.choices([w for w in works.values() if not isinstance(w, str)], h.workers)))
    for n, t in enumerate(all_):
        r = done.get(n, works[n])
        if isinstance(r, str):
            out.append({"tried": t or "as_is", "failed": r})
            continue
        at = {m["id"]: (m["x"], m["y"]) for m in r["marks"] if "x" in m}
        moved = sorted(((math.dist(at[k], p), k) for k, p in there.items() if k in at), reverse=True)
        there = there or at
        clicks = [g for G in r["clicks"].values() for g in G]
        told = {"gaps": round(r["misfit"] / 2 / max(1, len(clicks)), 2), "clicks": len(clicks), "doubtful": sum(g["doubt"] for g in clicks), "marks_placed": len(at), "checks_off_m": {name[m["id"]]: m["off_m"] for m in r["marks"] if "off_m" in m},
                "put_aside": [name[a["photo"]] for a in r["aside"]], "photos_not_placed": [name[i] for i in r["left"]], "known_moved": {name.get(o["name"], o["name"]): o["off_m"] for o in r["strayed"]}, "moves_most": [f"{name[k]} {d:.2f} m" for d, k in moved[:5] if d >= .02]}
        out.append({"tried": t or "as_is", **{k: v for k, v in told.items() if v not in ({}, [])}})
    return [{"kept": False, "tries": out}]


def _shifted(old, new):
    """The things of the plan that are no longer where they were, the farthest first."""
    was = {e["id"]: outline(e["shape"]) for e in old["elements"]}
    far = {e["name"]: max(map(math.dist, was[e["id"]], P)) for e in new["elements"] if len(P := outline(e["shape"])) == len(was.get(e["id"], ()))}
    return [f"{n} {d:.2f} m" for n, d in sorted(far.items(), key=lambda q: -q[1]) if d >= .01]


def _alone_placed(h, names, anyway):
    """These photos placed on the marks as they are: nothing else moves, neither the marks nor the other photos."""
    P, kept = photos.load(h.path_of_site), net.load(h.path_of_site)
    asked = {_find(P, n, "photo")["id"] for n in names}
    marks = [{"id": m["id"], "name": m["name"], "ground": [m["x"], m["y"]], "sure_m": max(.01, m.get("margin_m", 0)), "height_m": m.get("z", 0), **({"raised": True} if m.get("raised") else {})} for m in kept["marks"] if "x" in m]
    held = {m["id"] for m in marks}
    took = [{**{k: v for k, v in c.items() if k not in photos.FOUND}, "marks": [p for p in c.get("marks", []) if p["mark"] in held]} for c in P if c["id"] in asked]
    r = h.long(lambda b: net.adjust(took, marks, [], b, False, net.heights(h.path_of_site)), _site(h).get("settings", {}))
    found = {c["id"]: {k: v for k, v in c.items() if k in (*photos.FOUND, *photos.ABOVE)} for c in r["photos"] if photos.laid(c)}
    doubt = [{"photo": i, **g} for i, G in r["clicks"].items() for g in G if g["doubt"]]
    out = {"doubtful": _worst(h, doubt), **_alone(h, doubt), "photos_not_placed": _left(h, [i for i in asked if i not in found])}
    if len(found) < len(asked) or doubt and not anyway:
        return [{"kept": False, "why": "these clicks do not agree with the marks as they are" if len(found) == len(asked) else "too few clicks on marks that have a place, or they contradict each other", **out}]
    with h.lock:
        now = photos.load(h.path_of_site)
        if [c for c in now if c["id"] in asked] != [c for c in P if c["id"] in asked]:
            raise ValueError("these photos changed during the calculation: nothing was written, ask again")
        photos.save(h.path_of_site, [{**{k: v for k, v in c.items() if k not in photos.FOUND}, **found[c["id"]]} if c["id"] in asked else c for c in now])
    return [{"kept": True, "placed": [c["name"] for c in P if c["id"] in asked], "nothing_else_moved": True, **out, "then": "marks without a place got none from these photos: adjust without only, once it may move the rest"}]


def _adjust(h, b):
    if "only" in b:
        if b.get("tries"):
            raise ValueError("only goes without tries")
        return _alone_placed(h, b["only"], b.get("anyway"))
    if b.get("tries"):
        return h.long(lambda tries: _tried(h, tries), b["tries"])
    was = _site(h)
    bent, before = _first(h, "lens"), {m["id"]: m["margin_m"] for m in net.load(h.path_of_site)["marks"] if "margin_m" in m}
    r = h.long(h.adjust, {"keep": "anyway" if b.get("anyway") else True})
    name = {o["id"]: o["name"] for o in photos.load(h.path_of_site) + net.load(h.path_of_site)["marks"]}
    told = lambda a: {**({"farthest_clicks": _named(h, a["worst"])} if a.get("worst") else {}), "photo": _named(h, [a])[0]["photo"], "looks_like": [{"clicked_as": q["mark"], "is": q["is"], **({"at": q["at"]} if "at" in q else {})} for q in _named(h, a["names"])]}
    odd = r["odd"] and told(r["odd"])
    moved = [{**{k: v for k, v in o.items() if k != "kind"}, "name": o["name"] if o["kind"] == "outline" else _named(h, [{"mark": o["name"]}])[0]["mark"], **({"photo": _named(h, [o])[0]["photo"]} if "photo" in o else {}), **({"size": {**o["tie"], "marks": [name.get(k, k) for k in o["tie"]["marks"]]}} if "tie" in o else {})} for o in r["strayed"]]
    for o in moved:
        o.pop("tie", None)
    if r["contradicted"]:  # a tape misread, or two marks taken for one another: without this, the photos would be blamed
        bent["known_contradicted"] = [{**{k: v for k, v in t.items() if k not in ("marks", "photo")}, "marks": [name.get(k, k) for k in t["marks"]]} for t in r["contradicted"]]
    if r["shiftable"]:
        both = {}
        for o in r["shiftable"]:
            both.setdefault((tuple(o["marks"]), tuple(o["photos"])), []).append(o)
        bent["row_may_be_shifted"] = {"rows": [{"row": f"{name[row[0]]} to {name[row[-1]]}", "photos": [name[k] for k in pics], "fits_as_well": [f"one place {'farther' if o['by'] > 0 else 'back'}{', better even' if o['gap'] < -8 else ''}" for o in L]} for (row, pics), L in both.items()],
                                      "then": "in these photos the things of the row, all alike, may be counted from the wrong one, and no gap would show it. Click there two or three other things that another photo shows too, best near the row; or find in them one thing of the row that is not like the others (the end, a gate, what stands beside)"}
    if o := r["lens_looks"]:
        bent["lens_looks"] = {"photo": name[o["photo"]], "kind": o["kind"], "then": "its clicks fit this kind of lens much better: lens with this kind and confirm, then adjust"}
    if "kept" not in r and moved:
        return [{**bent, "kept": False, "why": "the clicks move what is known for certain", "known_moved": moved, **({"odd": odd} if odd else {}), "then": ("without this size, what is known goes back to its place: it is probably wrong, or between other marks. Measure it another way, or take it off (known, remove)" if any("size" in o for o in moved) else "look again at the clicks of that photo, first those on what is known; or give what is known its true margin (sure_m)")}]
    if "kept" not in r:
        return [{**bent, "kept": False, "why": f"all agree but for {odd['photo']}: look at it again", **odd, "then": "remove the wrong clicks, click them under the right names, adjust again"}]
    return [{**bent, "sure": r["sure"], "whole_plan_may_be_off_m": r["whole_m"], "sure_within_m": {**sitefile.SETTINGS, **_site(h).get("settings", {})}["mark_sure_m"], "margins": "+- is beside the other marks, where a distance on the plan counts; on the ground, add how far the whole plan may be off: status gives both. compare with a mark says what its margin comes from", "to_confirm": len(r["to_confirm"]), "least_sure": _some([f"{m['name']} +-{m['margin_m']} m, {m.get('views')} photos" for m in r["to_confirm"]]), **_hang(h, r["to_confirm"]), **_worse(h, before), "not_placed": _some([name[i] for i in r["not_placed"]]),
             **({"changed_meanwhile": r["changed_meanwhile"]} if "changed_meanwhile" in r else {}), **({"things_moved": _some(L)} if (L := _shifted(was, _site(h))) else {}), "photos_not_placed": _left(h, r["photos_not_placed"]), "doubtful": _worst(h, r["doubtful"]), **_alone(h, r["doubtful"]), "gaps": round(r["misfit"] / 2 / max(1, r["clicks"]), 1), **({"photos_held_in_line": [name[i] for i in r["in_line"]]} if r["in_line"] else {}), **({"odd": odd} if odd else {}), **({"put_aside": [told(a) for a in r["aside"]]} if r["aside"] else {}), **({"known_moved": moved} if moved else {}), **({"checks_off_m": {name[k]: v for k, v in r["checks"].items()}} if r["checks"] else {}), **_told_only(net.load(h.path_of_site)["marks"]), **_very_near(h)}]


def _next(h, _b):
    if (first := _first(h, "lens", "place")) and not any(photos.laid(c) and c.get("view") != "above" for c in photos.load(h.path_of_site)):
        return [first]
    r = h.long(h.following, {"most": 15})
    return [{**_first(h), **r, "photos_not_placed": _left(h, r["photos_not_placed"]), "doubtful": _worst(h, r["doubtful"]), **_alone(h, r["doubtful"]), **{k: _named(h, r[k]) for k in ("clicks", "shots")}}]


def _aloft(h, q):
    """A point of the air clicked in several photos: x, y, its height, and how far from it the sights pass."""
    P, sights = photos.load(h.path_of_site), []
    for k in q["clicks"]:
        k = _in_photo(h, k)
        c = _find(P, k.get("photo", ""), "photo")
        if not photos.laid(c) or c.get("view") == "above":
            raise ValueError(f"{c['name']} is not a placed photo taken from the ground: click in others")
        sights.append((photos.eye(c), k["image"]))
    if len({(e.x, e.y) for e, _ in sights}) < 2 or not (at := net._crossed(sights)):
        raise ValueError("these photos see it from one side only: click the same point in one taken from another side")
    seen = [e.project(*at) for e, _ in sights]
    if None in seen:
        raise ValueError("these clicks are not of the same point: their sights do not meet before the photos")
    off = max(math.dist(uv, s) * math.dist(at, (e.x, e.y, e.height)) / e.focal for (e, uv), s in zip(sights, seen))
    return *at, off


def _line(h, L):
    """A line of the air followed in two photos: its points from its low end, and the same as a model has them."""
    if len(L) != 2:
        raise ValueError("a line is followed in two photos")
    P, seen = photos.load(h.path_of_site), []
    for q in L:
        q = _in_photo(h, q)
        c = _find(P, q.get("photo", ""), "photo")
        if not photos.laid(c) or c.get("view") == "above":
            raise ValueError(f"{c['name']} is not a placed photo taken from the ground: follow it in another")
        seen.append((photos.eye(c), q["points"]))
    if len(at := net.followed(*seen)) < max(2, sum(len(p) for _, p in seen) / 2):
        raise ValueError("the line does not come together from these two photos: they see it from the same side or from opposite ones, it runs along the sights, or it is not the same line. Take a photo from another side")
    ground = photos.relief(net.load(h.path_of_site)["marks"])
    if at[-1][2] < at[0][2]:
        at.reverse()
    x, y, z, _ = at[0]
    left = sum(len(p) for _, p in seen) - len(at)
    return [{"line": [{"at": [round(p[0], 2), round(p[1], 2)], "above_ground_m": round(p[2] - ground(*p[:2]), 2), "margin_m": round(p[3], 2)} for p in at], "length_m": round(sum(math.dist(p[:3], q[:3]) for p, q in zip(at, at[1:])), 2),
             "from_its_low_end": [[round(p[0] - x, 3), round(p[1] - y, 3), round(p[2] - z, 3)] for p in at], "how": "from_its_low_end: x along the plan, y down it, z up, in metres: the points of a bar, for a model drawn with front_deg 90. beside shows whether it follows the photo",
             **({"clicks_left_out": left, "why": "past the end of the line in the other photo, or where the line runs along the sights"} if left else {}), **({"doubtful": "margins are large: the two photos look at it from nearly the same side"} if any(p[3] > .15 for p in at) else {}), **_outside(h, at)}]


def _measure(h, b):
    if "pairs" in b:
        if {"a", "b", "line"} & set(b):
            raise ValueError("pairs goes alone, without a, b nor line")
        out, numbered = [], list(enumerate(b["pairs"], 1))
        refused = _each(numbered, lambda q: f"pair {q[0]}", lambda q: out.append({"pair": q[0], **_measure(h, q[1])[0]}), "nothing was measured")
        return [{"measures": out, **refused}]
    if "line" in b:
        if "a" in b or "b" in b:
            raise ValueError("line goes alone, without a nor b")
        return _line(h, b["line"])
    if "a" not in b:
        raise ValueError("a is missing: a place, or line for a whole line in the air")
    if "b" not in b or any({"clicks", "up_m"} & set(b[k]) for k in ("a", "b")):
        ground = photos.relief(net.load(h.path_of_site)["marks"])

        def at(q):
            if "clicks" in q:
                return _aloft(h, q)
            x, y, off = _spot(h, q)
            return x, y, ground(x, y) + q.get("up_m", 0), off
        P = [at(b[k]) for k in ("a", "b") if k in b]
        out = {k: {"at": [round(v, 2) for v in p[:2]], "above_ground_m": round(p[2] - ground(*p[:2]), 2), **({"margin_m": round(p[3], 2)} if p[3] is not None else {})} for k, p in zip("ab", P)}
        if len(P) > 1:
            p, q = P
            out = {"metres": round(math.dist(p[:3], q[:3]), 3), "level_m": round(math.dist(p[:2], q[:2]), 3), "up_m": round(q[2] - p[2], 3), **out}
        return [{**out, **({"doubtful": "the photos do not agree on a point: look closer, and click the very same one"} if any((p[3] or 0) > .15 for p in P) else {}), **_outside(h, P)}]
    p, q = _spot(h, b["a"]), _spot(h, b["b"])
    return [{"metres": round(math.dist(p[:2], q[:2]), 3), "margin_m": None if None in (p[2], q[2]) else round(math.hypot(p[2], q[2]), 2), "a": [round(v, 2) for v in p[:2]], "b": [round(v, 2) for v in q[:2]], **_outside(h, [p, q])}]


def _drawn(s, name, parts=("elements", "openings")):
    """The thing drawn that has this name, or this identifier; when several have it, which one is asked."""
    L = [o for part in parts for o in s[part]]
    found = [o for o in L if o["id"] == name] or [o for o in L if o["name"].strip().lower() == name.strip().lower()]
    if len(found) > 1:
        at = lambda o: [round(statistics.mean(v), 1) for v in zip(*outline(o["shape"]))] if "shape" in o else [o["x"], o["y"]]
        raise ValueError(f"{len(found)} things drawn are named {name}: give as name the identifier of the one you mean ({', '.join(o['id'] + f' at {at(o)}' for o in found)}), or a new name for another thing")
    return found[0] if found else None


def _each(L, name, work, none):
    """Does each of a list by itself: what is wrong is refused and told, the rest is done. When all is wrong nothing is, and that is an error."""
    refused = []
    for q in L:
        try:
            work(q)
        except ValueError as e:
            refused.append({"name": name(q), "why": str(e).removesuffix(f"; {none}")})
    if refused and len(refused) == len(L):
        raise ValueError("; ".join([*dict.fromkeys(o["why"] for o in refused), none]))
    return {"refused": refused, "then": "the rest is done: send again only these, set right"} if refused else {}


def _sized(s, t, old, at):
    """The outline of a thing told by its middle: of the size told, of the one it had, or of that of its model."""
    move = lambda v: [round(k, 3) for k in v]
    if old and not {"size_m", "front_deg", "thing"} & set(t):
        shape, P = old["shape"], outline(old["shape"])
        if shape["form"] != "points":
            return {**shape, **dict(zip("xy", move(at[:2])))}
        (x, y), _ = things.frame(shape, P, True)[:2]
        return {**shape, "points": [move((p[0] + at[0] - x, p[1] + at[1] - y)) for p in shape["points"]]}
    model, turned = things.of(s, t.get("thing") or (old or {}).get("thing")), 0
    if old and "thing" not in t:
        long = (lambda q: q[0] >= q[1])(things.usual(model)) if model else True
        front = None if t["does"] == "ground" else old.get("front_deg")  # that of a ground is of its paving, not of its outline
        _, turned, *had = things.frame(old["shape"], outline(old["shape"]), long, front)
        turned = turned if front is None else front - 90
    if "front_deg" in t:
        turned = t["front_deg"] - 90
    if "size_m" in t:
        size = t["size_m"]
    elif old and "thing" not in t:
        size = had
    elif model:
        size = things.usual(model)[:2]
    else:
        raise ValueError(f"{t['name']}: with middle, say its size too (size_m), or a thing that has a model; nothing was drawn")
    round_ = old and "thing" not in t and old["shape"]["form"] == "ellipse"
    return {"form": "ellipse" if round_ else "rectangle", **dict(zip(("x", "y", "length_m", "width_m"), move((*at[:2], *size)))), "angle_deg": round(turned % 360, 1)}


def _corners(e):
    """The sides of an outline of 4 to 8 corners, and its angle at each: read as they are, nothing is set right."""
    if e.get("does") == "line" or e["shape"]["form"] == "ellipse" or not 4 <= len(P := outline(e["shape"])) <= 8:
        return {}
    turn = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1]))
    way = lambda a, b: math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    return {"sides_m": [round(math.dist(a, b), 2) for a, b in zip(P, P[1:] + P[:1])],  # the first goes from the first corner to the second
            "angles_deg": [round((way(b, a) - way(b, c)) * (1 if turn > 0 else -1) % 360, 1) for a, b, c in zip(P[-1:] + P, P, P[1:] + P[:1])]}


def _stretched(s, e, tall):
    """What an outline makes of the model of a thing, told when that is not the shape it was made in."""
    if not (model := things.of(s, e.get("thing"))):
        return {}
    made = things.usual(model)
    l, w, less = things.fits(model, e["shape"], outline(e["shape"]), e.get("front_deg"))
    by = [round(v / m, 2) for v, m in zip((l, w, *([tall] if tall else [])), made) if m]
    return {"model_not_as_made": {"made_m": made, "stands_m": [round(v, 2) for v in (l, w, *([tall] if tall else []))], "times": by, **({"smaller_to_stay_inside": round(less, 2)} if less < .95 else {}),
                                  "then": "right if the real one is so; else give its middle and front_deg instead of points, or its real size_m and tall_m"}} if max(by) > 1.15 * min(by) or less < .95 else {}


def _standing(h, s, kept, foot):
    """The heights with those told while drawing: `foot`: {thing: (how tall, what it stands on)}."""
    plain = lambda o: not o.get("part") and not o.get("plan")
    had = {o["id"]: o for o in kept if plain(o)}
    name = {e["id"]: e["name"] for e in s["elements"]}
    S = None
    for i, (tall, on) in foot.items():
        o, base = had.get(i, {}), 0
        if o.get("form") in ("lean", "gable", "hip"):
            raise ValueError(f"{name[i]}: its top slopes, tell its heights with raise; nothing was drawn")
        if on:
            if not S or on in foot:  # what it stands on may have just been put there
                S = solid_ai.solid.scene(h.path_of_site, s, kept)
            t = next(t for t in S.things if t["id"] == i)
            if not tall:
                low = t["under_m"] if t["under_m"] is not None else t["ground_m"]
                tall = t["high_m"] - low if t["high_m"] is not None else (things.usual(things.of(s, e["thing"]))[2] if (e := next(e for e in s["elements"] if e["id"] == i)).get("thing") else 0)
            if not tall:
                raise ValueError(f"{name[i]}: how tall is it? give tall_m; nothing was drawn")
            x, y = (statistics.mean(v) for v in zip(*t["points"]))
            if (z := solid_ai.top_at(S, on, x, y)) is None:
                raise ValueError(f"{name[i]}: {name[on]} has no top right under its middle, or no height yet (raise); nothing was drawn")
            base = max(0, z - t["ground_m"])
        reads = [r for r in o.get("reads", []) if r["what"] in solid_ai.solid.OPENINGS]
        reads += [{"what": "top", "metres": round(base + tall, 3)}, *([{"what": "under", "metres": round(base, 3)}] if base > .001 else [])]
        kept = [q for q in kept if q is not o] + [{**{k: v for k, v in o.items() if k != "flat"}, "id": i, "form": o.get("form", "flat"), "reads": reads}]
    return kept


def _edged(h, s, name, L):
    """The points of a thing, with the corners of the edges it follows."""
    P = [None if "along" in p else _spot(h, p) for p in L]
    out = []
    for i, p in enumerate(P):
        if p:
            out.append(p)
            continue
        a, b = P[i - 1], P[(i + 1) % len(P)]
        if not a or not b or len(P) < 3:
            raise ValueError(f"{name}: along goes between two points, where the edge is left and where it is met again; nothing was drawn")
        if not (o := _drawn(s, L[i]["along"], ("elements",))) or len(outline(o["shape"])) < 3 or o["does"] == "line":
            raise ValueError(f"{name}: nothing drawn with an edge to follow is called {L[i]['along']}; nothing was drawn")
        out.append([(x, y, None) for x, y in between(outline(o["shape"]), a[:2], b[:2])])
    flat = []
    for i, p in enumerate(out):  # the two points beside an edge are those brought onto it
        if isinstance(p, list):
            flat += p
        elif not isinstance(out[i - 1], list) and not isinstance(out[(i + 1) % len(out)], list):
            flat.append(p)
    return flat


def _ordered(E, new, t):
    """The things with a ground put right over, or right under, another one: the last of the list is the one seen."""
    for way in ("over", "under"):
        if way in t:
            o = _drawn({"elements": E}, t[way], ("elements",))
            if not o or o is new or new["does"] != "ground" or o["does"] != "ground":
                raise ValueError(f"{t['name']}: {way} is between two grounds that are drawn, and {t[way]} is not one, or it is not itself; nothing was drawn")
            new["laps"] = sorted({*new.get("laps", []), o["id"]})  # they overlap on purpose: `gaps` says nothing of it
            if (E.index(new) < E.index(o)) == (way == "over"):
                E = [e for e in E if e is not new]
                i = E.index(o) + (way == "over")
                E = [*E[:i], new, *E[i:]]
    return E


def _draw(h, b):
    told, mine, foot = [], set(), {}
    with h.lock:
        s = {**_site(h)}  # what is in it is never changed in place: a thing drawn again is another one
        raised = {o["id"] for o in solid_ai.solid.load(h.path_of_site)}.union(*(_beside_plan(_plan(h), n) for n in ("lent.json", "remarks.json")))  # a thing taken off leaves its height there, and what was said of it: a new one must not get them
        zone = _zoned(h).get(h.who)

        def one(t):
            P = _edged(h, s, t["name"], t.get("points", []))
            if "does" not in t:
                known = _drawn(s, t["name"], ("elements",))
                t = {**t, "does": known["does"] if known else "closed" if "thing" in t else ""}
            if not t["does"]:
                raise ValueError(f"{t['name']} is not drawn yet: say what it does, and its points" + (f"; or is it another name? {_nearest(t['name'], [e['name'] for e in s['elements']])}" if s["elements"] else "") + "; nothing was drawn")
            part = "openings" if t["does"] == "opening" else "elements"
            old = _drawn(s, t["name"], (part,))
            if not old and not t["name"].strip():
                raise ValueError("a thing needs a name; nothing was drawn")
            used = {o["id"] for k in ("elements", "openings", "spaces", "cameras") for o in s[k]} | raised
            new = {"id": old["id"], "name": old["name"] if t["name"] == old["id"] else t["name"]} if old else {"id": next(i for i in (f"{h.tag}{h.apart}{t['does'].replace('_', '-')}-{n}" for n in range(1, 9999)) if i not in used), "name": t["name"]}
            if "rename" in t:
                if not old:
                    raise ValueError(f"{t['name']} is not drawn yet, it has no name to change; nothing was drawn")
                if not (name := t["rename"].strip()):
                    raise ValueError(f"{t['name']}: its new name is empty; nothing was drawn")
                new["name"] = name
            if part == "openings":
                if "colour" in t:
                    raise ValueError(f"{t['name']}: an opening of the plan is a passage and has no colour: that of a door or a window seen in 3D is told by raise, with `colour` and `frame_colour` of its click on the building; nothing was drawn")
                if len(P) not in (1, 2):
                    raise ValueError(f"{t['name']}: an opening is told by its two sides, or by its middle; nothing was drawn")
                x, y = (statistics.mean(p[k] for p in P) for k in (0, 1))
                new.update(x=round(x, 2), y=round(y, 2), width_m=round(math.dist(P[0][:2], P[1][:2]), 2) if len(P) == 2 else t.get("width_m", .9))
            else:
                middle = t.get("round") and len(P) == 1 and "width_m" in t
                if "middle" in t:
                    if P or t.get("round") or t["does"] == "line":
                        raise ValueError(f"{t['name']}: middle goes without points nor round, and not for a line; nothing was drawn")
                    P = [_spot(h, t["middle"])]
                same = old and not P  # only what is told changes
                if len(P) < (least := 2 if t["does"] == "line" else 3) and not t.get("round") and not same and "middle" not in t:
                    raise ValueError(f"{t['name']}: {least} points or more are needed for {t['does']}, not {len(P)}; nothing was drawn")
                shape = {"form": "points", "points": [[round(v, 3) for v in p[:2]] for p in P]}
                if same:
                    shape = old["shape"]
                elif old and old["shape"]["form"] == "rectangle" and (kept := net.squared([p[:2] for p in P])):
                    shape = kept
                if "middle" in t:
                    shape = _sized(s, t, old, P[0])
                elif middle:
                    shape = {"form": "ellipse", "x": round(P[0][0], 3), "y": round(P[0][1], 3), "length_m": t["width_m"], "width_m": t["width_m"], "angle_deg": 0}
                elif t.get("round") and not same:
                    shape = {"form": "ellipse", **dict(zip(("x", "y", "length_m", "width_m", "angle_deg"), (round(v, 3) for v in net.rounded([p[:2] for p in P], t["round"] == "circle"))))}
                new = {**(old or {}), **new, "does": t["does"], "look": t.get("look") or (old or {}).get("look") or sitefile.NEAREST.get(made := (things.of(s, t.get("thing")) or {}).get("look"), made) or {"enclosed": "building", "line": "wood", "closed": "leaves", "go_around": "earth", "covered": "wood", "ground": "grass", "movable": "gravel"}[t["does"]],
                       "shape": shape}
                if old and not same:
                    new = net.carried(new, old)
                if "thing" in t or t["does"] not in ("closed", "go_around"):  # a thing drawn again as something else keeps no model
                    for k in ("thing",) if t.get("thing", "none") != "none" or t["does"] == "ground" else ("thing", "front_deg"):
                        new.pop(k, None)
                new.update({k: t[k] for k in ("thing", "front_deg") if t.get(k, "none") != "none"})
                new.update({"colour": t["colour"]} if t.get("colour", "none") != "none" else {})
                if t.get("colour") == "none" or "look" in t and "colour" not in t:  # another material has its own colour
                    new.pop("colour", None)
                if "material" in t or "look" in t:
                    new.pop("material", None)
                if (stuff := t.get("material", "none")) != "none":
                    if stuff not in (known := s.get("materials", {})):
                        raise ValueError(f"{t['name']}: {solid_ai.no_material(h, stuff, known)}; nothing was drawn")
                    new.update(material=stuff, **({} if "look" in t else {"look": known[stuff]["near"]}))
                    if "colour" not in t:
                        new.pop("colour", None)
                if "pieces" in t or "look" in t and new["look"] != (old or {}).get("look"):
                    given = t.get("pieces") and {**new.get("pieces", {}), **t["pieces"]}
                    new.pop("pieces", None)
                    new.update({"pieces": given} if given else {})
                if note := t.get("note"):
                    new.pop("note", None)
                    new.update({"note": {"is": note["is"], "why": note.get("why", "").strip()}} if note["is"] != "none" else {})
                fix = {k: v for k, v in {**new.pop("fix", {}), **{k: t[k] for k in ("walk", "see_through") if k in t}}.items() if v != "none"}
                new.update({"fix": fix} if fix else {})
                if (what := new.get("thing")) and what not in (known := (*sitefile.THINGS, *s.get("things", {}))):
                    raise ValueError(f"{t['name']}: no model is called {what}; {_nearest(what, known)} (models shows them). None that fits: leave thing out, it stays a plain shape; nothing was drawn")
                if what and t["does"] not in ("closed", "go_around"):
                    raise ValueError(f"{t['name']}: a model goes on something closed or to go around, not on {t['does']}; nothing was drawn")
                if "roof_to" in t or "roof" in t:
                    if t["does"] != "enclosed":
                        raise ValueError(f"{t['name']}: only a building (enclosed) has a roof that goes beyond its walls; nothing was drawn")
                    form = t.get("roof") or new.get("roof", {}).get("form")
                    if not form:
                        raise ValueError(f"{t['name']}: say the form of its roof too ({', '.join(sitefile.ROOFS)}); nothing was drawn")
                    new["roof"] = {**new.get("roof", {}), "form": form}
                    if "roof_to" in t:
                        if not (over := net.squared([_spot(h, p)[:2] for p in t["roof_to"]], .3)):  # they are read up in the air, less well than a wall
                            raise ValueError(f"{t['name']}: roof_to is the four corners of a rectangle, in turn; nothing was drawn")
                        new["roof"]["over"] = over
                if "panels_off" in t:
                    fields = new.get("roof", {}).get("panels", [])
                    on = lambda F, p: inside(outline(F), *p)
                    if not fields or (bare := [p for p in t["panels_off"] if not any(on(F, p) for F in fields)]):
                        raise ValueError(f"{t['name']}: " + (f"no panels at {bare}; the middles of its fields: {[[round(sum(v) / len(v), 2) for v in zip(*outline(F))] for F in fields]}" if fields else "its roof has no solar panels") + "; nothing was drawn")
                    left = [F for F in fields if t["panels_off"] and not any(on(F, p) for p in t["panels_off"])]
                    new["roof"] = {**{k: v for k, v in new["roof"].items() if k != "panels"}, **({"panels": left} if left else {})}
            if far := _past(h, zone, old, new):
                raise ValueError(f"{new['name']}: {far}; nothing was drawn")
            if {"tall_m", "on"} & set(t):
                if t["does"] not in ("enclosed", "closed", "go_around", "movable"):
                    raise ValueError(f"{t['name']}: tall_m and on are of something that stands alone; raise tells the others; nothing was drawn")
                if not 0 < t.get("tall_m", 1) <= solid_ai.solid.TALLEST:
                    raise ValueError(f"{t['name']}: tall_m is in metres, above 0 and {solid_ai.solid.TALLEST} at most; nothing was drawn")
                under = _drawn(s, t["on"], ("elements",)) if "on" in t else None
                if "on" in t and (not under or under["id"] == new["id"]):
                    raise ValueError(f"{t['name']}: nothing drawn is called {t['on']}, for it to stand on; {_nearest(t['on'], [e['name'] for e in s['elements']])}; nothing was drawn")
            now = {**s, part: [new if o is old else o for o in s[part]] if old else [*s[part], new]}
            if e := sitefile.errors(now):  # by the name it was given: its identifier says nothing yet
                raise ValueError("; ".join([*(m.replace(f" {new['id']}: ", f" {new['name']}: ") for m in e), "nothing was drawn"]))
            if {"over", "under"} & set(t):
                now[part] = _ordered(now[part], new, t)
            s[part] = now[part]
            mine.add(new["id"])
            tall = t.get("tall_m") or ("middle" in t and "size_m" not in t and not old and new.get("thing") and things.usual(things.of(s, new["thing"]))[2]) or None
            if tall or "on" in t:
                foot[new["id"]] = tall, under["id"] if "on" in t else None
            told.append({"drawn": new["name"], **({"outline": f"now a rectangle, instead of its {len(old['shape']['points'])} points"} if part == "elements" and old and old["shape"]["form"] == "points" and shape["form"] == "rectangle" and len(old["shape"]["points"]) != 4 else {}), **({"colour_taken_off": f"{old['colour']}: it was that of its former material; give colour for the new one"} if old and "colour" in old and "colour" not in new and t.get("colour") != "none" else {}), "points": [{"plan": [round(v, 2) for v in p[:2]], "margin_m": p[2] if p[2] is None else round(p[2], 2)} for p in P], **({"round": {k: round(v, 2) for k, v in shape.items() if k != "form"}} if t.get("round") and P else {}), **({"thing": new["thing"]} if new.get("thing") else {}), **(_corners(new) if part == "elements" and {"points", "middle", "size_m"} & set(t) else {}), **(_stretched(s, new, tall) if part == "elements" and {"points", "middle", "size_m", "thing", "tall_m"} & set(t) else {})})
        refused = _each(b["things"], lambda t: t["name"], one, "nothing was drawn")
        kept = _standing(h, s, solid_ai.solid.load(h.path_of_site), foot) if foot else None
        sitefile.save(h.path_of_site, s)
        if foot:
            solid_ai.solid.save(h.path_of_site, kept)
    return lambda: _drew(h, b, s, mine, told, refused)


def _problems(h, s):
    from .editor import checked
    return checked(s, h.workers, solid_ai.heights(h))["problems"]


def _drew(h, b, s, mine, told, refused):
    """What `draw` answers, once the plan is written and given back to the others."""
    L = _problems(h, s)
    here = [p["en"] for p in L if {p["id"], p.get("with")} & mine]
    stood, pictures = solid_ai.placed(h, [i for i in mine if any(e["id"] == i and "thing" in e for e in s["elements"])]) if any({"thing", "front_deg", "middle", "tall_m", "on"} & set(t) for t in b["things"]) else ({}, [])
    drew = {t["drawn"] for t in told if t["points"]}
    P = [p for k in ("elements", "openings") for e in s[k] if e["id"] in mine and e["name"] in drew for p in _spots(e)]  # all its outline: a size in centimetres goes out of the plan, its middle does not
    return [{**refused, "things": told, "problems": _some(here), **_outside(h, P), **({"problems_elsewhere": len(L) - len(here)} if len(L) > len(here) else {}), **stood}, *pictures]


def _camera(h, b):
    if not b.get("photo") and not b.get("undo"):
        raise ValueError("from which photo? give photo, its image once it is adjusted, or undo")
    if b.get("undo"):
        c = h.placed({"camera": b["camera"], "undo": True})["camera"]
        return [{"camera": c["name"], "back_to": {k: c[k] for k in ("x", "y", *CAMERA) if k in c}}]
    c = _find(photos.load(h.path_of_site), b["photo"], "photo")
    r = h.long(h.placed, {**{k: b[k] for k in ("camera", "image", "part", "range_m") if k in b}, "photo": c["id"], "keep": "anyway" if b.get("anyway") else True})
    h.looked(c, "/api/photo/" + c["id"], (0, 0, c["image"][0]))
    new, clicks = r["camera"], _named(h, r["clicks"])
    again = [{k: v for k, v in g.items() if k != "unchecked"} for g, o in zip(clicks, r["clicks"]) if o["doubt"]]
    worst = sorted((g for g in clicks if "left_out_px" in g), key=lambda g: -g["left_out_px"])[:5]
    return [{"camera": new["name"], "kept": r["kept"], "place": {k: new[k] for k in ("x", "y", *CAMERA, "distortion", "lens", "centre") if k in new}, "image": new["image"], "margin": r["margin"], "margin_hangs_on": r["hangs_on"], **({"moved": r["moved"]} if "moved" in r else {}),
             **{k: r[k] for k in ("gap_px", "left_out_px", "left_out", "click_px")}, "farthest": worst, "look_again": again, "checked_by_nothing": [g["mark"] for g in clicks if g["unchecked"]], "find": _named(h, r["find"]), "shown_in": _named(h, r["shown_in"]), **({"outside": {**r["outside"], "photos": [_named(h, [{"photo": i}])[0]["photo"] for i in r["outside"]["photos"]]}} if "outside" in r else {}), "bare": r["bare"], "known_points": len(new["points"])}]


def _camera_image(h, b):
    c = b.get("photo") and _find(photos.load(h.path_of_site), b["photo"], "photo")
    r = h.long(h.taken, {**{k: b[k] for k in ("camera", "choice") if k in b}, **({"photo": c["id"]} if c else {})})
    if "images" in r:
        L = [Image.open(io.BytesIO(h.proposal(b["camera"], o["choice"])["image"])).convert("RGB") for o in r["images"]]
        w, tall = WIDE // 2, max(WIDE // 2 * im.height // im.width for im in L)
        sheet = Image.new("RGB", (WIDE, (len(L) + 1) // 2 * tall))
        for n, im in enumerate(L):
            sheet.paste(im.resize((w, w * im.height // im.width)), (n % 2 * w, n // 2 * tall))
            _write(ImageDraw.Draw(sheet), (n % 2 * w + 8, n // 2 * tall + 6), str(n + 1), (255, 255, 0), 28)
        return [{"looked_at": r["looked_at"], **({"join_refused": "the images did not fit well enough to be put together: only real ones are shown"} if r["join_refused"] else {}), "images": [{k: o[k] for k in ("choice", "when", "usable")} for o in r["images"]], "then": "call again with choice"}, _picture(sheet)]
    c = next(c for c in photos.load(h.path_of_site) if c["id"] == r["photo"])
    h.looked(c, "/api/photo/" + c["id"], (0, 0, c["image"][0]))
    im = _open(h, c)
    im.thumbnail((WIDE, WIDE))
    return [{"photo": c["name"], "size": c["image"], "when": r["when"]}, _picture(im)]


def _export(h, _b):
    s = sitefile.export(_site(h))
    return [{"not_fitted": [c["name"] for c in s["cameras"] if not sitefile.fitted(c)], "file": s}]


def _open_remarks(h):
    """{a thing: what is said wrong of it and not settled yet}."""
    return {i: L for i, R in _beside_plan(_plan(h), "remarks.json").items() if (L := [{"n": r["n"], "from": r["who"], **{k: r[k] for k in ("why", "photo", "at") if k in r}} for r in R if "settled" not in r])}


def _remarks_for(h):
    """What others said of the things of this AI, and how what it said was settled: once each, with its next answer."""
    plan, out, answered = _plan(h), [], []
    if not h.who or not any(h.who not in r["told"] and ("settled" in r) == (r["who"] == h.who) for R in _beside_plan(plan, "remarks.json").values() for r in R):  # without waiting for who writes the plan
        return {}
    if not plan.lock.acquire(timeout=1):  # the plan is being written: with the next answer. This one may have taken nearly all the time its caller waits
        return {}
    try:
        kept, of, E = _beside_plan(plan, "remarks.json"), _whose(plan), {e["id"]: e for e in _site(plan)["elements"]}
        for i, R in kept.items():
            for r in R:
                if i not in E or h.who in r["told"]:
                    continue
                if "settled" not in r and r["who"] != h.who and h.who in of(E[i]):
                    out.append({"thing": E[i]["name"], "n": r["n"], "from": r["who"], **{k: r[k] for k in ("why", "photo", "at") if k in r}})
                elif "settled" in r and r["who"] == h.who:
                    answered.append({"thing": E[i]["name"], "n": r["n"], **r["settled"]})
                else:
                    continue
                r["told"].append(h.who)
        if out or answered:
            _keep_beside(plan, "remarks.json", kept)
    finally:
        plan.lock.release()
    return {**({"remarks_for_you": out, "to_settle_one": "look at the photo; when it is right, set the thing right in the plan, then draw with its name and note: is settled, n, why (what you did) and the photo you checked it in. status lists those left"} if out else {}), **({"your_remarks_settled": answered} if answered else {})}


def _remark(h, b):
    """What an AI finds wrong in the thing of another, and that it is settled: the thing itself stays as it is. Kept beside the plan itself, for who works in a copy too."""
    if not h.who:
        raise ValueError("give `who`, your short name: a remark tells whose it is; nothing was changed")
    if any(t.get("note", {}).get("is") not in REMARKS or set(t) != {"name", "note"} for t in b["things"]):
        raise ValueError("a note that is wrong or settled goes alone, with `name`: draw the rest in another call; nothing was changed")
    plan, told = _plan(h), []
    with plan.lock:
        kept, of, zones, s, P = _beside_plan(plan, "remarks.json"), _whose(plan), _zoned(plan), _site(plan), photos.load(plan.path_of_site)

        def one(t):
            e, q = _drawn(s, t["name"], ("elements",)), t["note"]
            if not e:
                raise ValueError(f"{t['name']} is not drawn in the plan itself; nothing was changed")
            R = kept.setdefault(e["id"], [])
            left, why = [r for r in R if "settled" not in r], " ".join(q.get("why", "").split())
            seen = {"photo": _find(P, q["photo"], "photo")} if "photo" in q else {}
            if len(why) > 300:
                raise ValueError(f"{e['name']}: why is told in 300 letters at most; nothing was changed")
            if "at" in q and not (seen and all(0 <= v <= m for v, m in zip(q["at"], seen["photo"]["image"]))):
                raise ValueError(f"{e['name']}: at is [x, y] in pixels of the full photo, given with `photo`; nothing was changed")
            said = {**({"why": why} if why else {}), **({"photo": seen["photo"]["name"]} if seen else {}), **({"at": q["at"]} if "at" in q else {})}
            if q["is"] == "wrong":
                if "n" in q:
                    raise ValueError(f"{e['name']}: n goes with settled; nothing was changed")
                if h.who in of(e):
                    raise ValueError(f"{e['name']} is yours: set it right, or note it as to be made again; nothing was changed")
                if not why:
                    raise ValueError(f"{e['name']}: say what is wrong (why); nothing was changed")
                if len(left) >= REMARKS_OPEN:
                    raise ValueError(f"{e['name']}: {REMARKS_OPEN} remarks wait on it already: {'; '.join(r['why'] for r in left)}; nothing was changed")
                R.append({"n": max((r["n"] for r in R), default=0) + 1, "who": h.who, **said, "t": round(time.time()), "told": []})
                told.append({"thing": e["name"], "n": R[-1]["n"], "goes_to": of(e)})
                return
            if not (r := next((r for r in left if r["n"] == q["n"]), None) if "n" in q else left[0] if len(left) == 1 else None):
                raise ValueError(f"{e['name']}: " + (f"which one? n is one of {', '.join(str(r['n']) for r in left)}" if left else "no remark waits on it") + "; nothing was changed")
            if r["who"] != h.who:  # who made it may take it back
                if h.who not in zones or not of_zone(zones[h.who], e, s):
                    raise ValueError(f"{e['name']} is not yours: {', '.join(of(e)) or 'the AI that has it'} settles it, or {r['who']}; nothing was changed")
                if not why or not seen:
                    raise ValueError(f"{e['name']}: say what you did (why), and the photo you checked it in (photo); nothing was changed")
            r["settled"] = {"who": h.who, **said, "t": round(time.time())}
            kept[e["id"]] = [*(r for r in R if "settled" not in r), *[r for r in R if "settled" in r][-10:]]
            told.append({"thing": e["name"], "settled": r["n"]})
        refused = _each(b["things"], lambda t: t["name"], one, "nothing was changed")
        _keep_beside(plan, "remarks.json", {i: R for i, R in kept.items() if R})
    return [{**refused, "remarks": told}]


def _give(h, zones, lent, name, things):
    """Things of one's own given one by one to another AI, which gets no more than the right its giver has on them."""
    s, mine = _site(h), zones[h.who]
    mine = mine if mine is None else list(mine)
    for n in things:
        if not (e := _drawn(s, n, ("elements",))):
            raise ValueError(f"nothing drawn is called {n}; nothing was changed")
        here, one = of_zone(mine, e, s), lent.get(e["id"])
        if not here and (not one or one["to"] != h.who):
            raise ValueError(f"{e['name']}: it is not yours to give; nothing was changed")
        if here and name == h.who:
            lent.pop(e["id"], None)
        else:
            lent[e["id"]] = {"to": name, "zone": mine if here else one["zone"]}


def _zones(h, b):
    zones, lent = _zoned(h), _beside_plan(h, "lent.json")
    if (b.get("set") or b.get("remove")) and not h.who:
        raise ValueError("give `who`, your short name, to share the plan")
    for q in b.get("set", []):
        name, zone = " ".join(q["who"].split())[:24], [] if q.get("objects") else q.get("zone")
        if (n := sum((bool(q.get("whole")), "zone" in q, bool(q.get("objects"))))) > 1 or not n and not q.get("things") or not name:
            raise ValueError("each: who, and zone, whole or objects, or things; nothing was changed")
        if q.get("things"):
            _give(h, zones, lent, name, q["things"])
            if not n:
                zones.setdefault(name, [])
                continue
        if not _within(zone, zones[h.who]):
            raise ValueError(f"{name}: a zone you give is as large as yours, or smaller, and all in it; nothing was changed")
        if name in zones and not _within(zones[name], zones[h.who]):
            raise ValueError(f"{name} has more than your zone: it is not yours to change; nothing was changed")
        zones[name] = zone
    for name in b.get("remove", []):
        if name not in zones or name == h.who:
            raise ValueError(f"{name}: " + ("that is you" if name == h.who else f"not in the list ({', '.join(zones)})") + "; nothing was changed")
        if not _within(zones[name], zones[h.who]):
            raise ValueError(f"{name} has more than your zone: it is not yours to take off; nothing was changed")
        del zones[name]
    if b.get("set") or b.get("remove"):
        _zones_kept(h, zones)
        _keep_beside(h, "lent.json", lent := {i: o for i, o in lent.items() if o["to"] in zones})
    names, given = {e["id"]: e["name"] for e in _site(h)["elements"]}, {}
    for i, o in lent.items():
        if i in names:
            given.setdefault(o["to"], []).append(names[i])
    return [{**({"things_given": given} if given else {}), "zones": {w: P or ("the whole plan" if P is None else "makes objects, draws nothing") for w, P in zones.items()}, "free": _free(h, zones)[0], "seconds_since_last_call": {w: round(time.time() - t) for w, t in _heard(h)[0].items() if w}}]


def _trial_of(h, who):
    return next((n for n, t in list(h.trials.items()) if who and t["who"] == who), None)


def _trial(h, b):
    if sum(k in b for k in ("start", "update", "back", "report", "end")) > 1:
        raise ValueError("one at a time: start, update, back, report or end; nothing was changed")
    n = _trial_of(h, h.who)
    if b and not h.who:
        raise ValueError("give `who`, your short name: it tells which copy is yours")
    if (b.get("update") or b.get("back") or "report" in b) and not n:
        raise ValueError(f"{h.who} has no trial: call trial with start first")
    if b.get("start"):
        if n:
            raise ValueError(f"{h.who} has a trial already: update brings it up to date, end erases it")
        with h.lock:
            trial.start(h.path_of_site, h.trials, h.who, _files(h), _same)
        return [{"trial_of": h.who, "then": "all you do with this `who` now goes into your copy. When done: trial with report"}]
    if b.get("update"):
        t = h.trials[n]
        if any(a["tool"] not in READS for a in t["state"]["doing"]):  # a picture being made goes on with what it has read
            raise ValueError("a tool is still at work in this copy: wait for its answer; nothing was changed")
        with h.lock, t["state"]["lock"]:
            lost = trial.update(t, _files(h), _files(_copy(t)), _same)
        return [{"up_to_date": h.who, "still_changed": _some(_changed_there(t), NAMED), **({"plan_stands": lost} if lost else {})}]
    if b.get("back"):
        t, zone = h.trials[n], _zoned(h).get(h.who)
        if any(a["tool"] not in READS for a in t["state"]["doing"]):  # a picture being made goes on with what it has read
            raise ValueError("a tool is still at work in this copy: wait for its answer; nothing was changed")
        with t["state"]["lock"]:
            came, stays, lost = trial.back(t, h.path_of_site, _files(h), _files(_copy(t)), lambda *L: _past(h, zone, *L), bool(zone))

        def brought():  # once it is kept: the copy starts again from the plan as it is now
            with h.lock, t["state"]["lock"]:
                kept = trial.update(t, _files(h), _files(_copy(t)), _same, stands=2)
                solid_ai.like_there(h, _copy(t), zone)
            return [{"now_in_the_plan": _some(came, NAMED), **({"stays_in_the_trial": stays} if stays else {}), **({"plan_stands": lost} if lost else {}), **({"yours_only_in_your_copy": kept, "why": "both changed them: look at the one of the plan. update would put it in your copy, over yours"} if kept else {}), "then": "photos, clicks and marks do not come: do those in the plan. All you do still goes into your copy, until end; to take this back: end, then erase with the back_to of `undo`"}]
        return brought
    if "report" in b:
        trial.report(h.trials[n], b["report"][:4000])
        return [{"kept": True, "then": "tell the AI that asked for this trial: it reads the report with trial, then ends it"}]
    if "end" in b:
        n = _trial_of(h, " ".join(b["end"].split())[:24])
        if not n:
            raise ValueError(f"no trial of {b['end']}: call trial without anything, it lists them")
        if h.trials[n]["who"] != h.who and _zoned(h).get(h.who, ()) is not None:
            raise ValueError(f"this trial is not yours: {h.trials[n]['who']} ends it, or an AI whose zone is the whole plan; nothing was changed")
        if h.trials[n]["state"]["doing"]:
            raise ValueError("a tool is still at work in this copy: wait for its answer; nothing was changed")
        left = _some(_changed_there(h.trials[n]), NAMED)
        if left and h.trials[n].get("warned") != left:  # told once, before it is lost
            h.trials[n]["warned"] = left
            raise ValueError(f"only in this trial, not in the plan: {', '.join(map(str, left))}. Ending it erases them for good. Bring them with back, or ask the AI whose zone it is; when nothing of it is to be kept, to erase them all the same, call end again. Nothing was changed")
        with h.lock:
            solid_ai.forget(h.trials[n]["state"]["path_of_site"])
            trial.end(h.trials, n)
        return [{"ended": b["end"], **({"erased_with_it": left} if left else {})}]
    when, stays = lambda t: time.strftime("%m-%d %H:%M", time.localtime(t)), {}
    if n and _changed_there(t := h.trials[n]):  # a part of a thing brought alone leaves the plan half done: told before
        with t["state"]["lock"]:
            zone = _zoned(h).get(h.who)
            stays = trial.back(t, h.path_of_site, _files(h), _files(_copy(t)), lambda *L: _past(h, zone, *L), bool(zone), told_only=True)
    return [{**({"back_would_leave": dict(list(stays.items())[:12]), **({"and_more": len(stays) - 12} if len(stays) > 12 else {})} if stays else {}), "trials": [{"who": t["who"], "began": when(t["began"]), **({"updated": when(t["updated"])} if "updated" in t else {}), **({"changed": _some(_changed_there(t), NAMED)} if t["who"] == h.who else {}), **({"report": t["report"]} if "report" in t else {})} for t in list(h.trials.values())]}]


def _copy(t):
    return types.SimpleNamespace(path_of_site=t["state"]["path_of_site"])


NAMED = 300  # names of what a trial changed: who brings it back reads them all first


def _changed_there(t):
    """What a trial changed since the plan was last copied, by name."""
    with t["state"]["lock"]:  # update writes its base again
        base, copy = Path(t["state"]["path_of_site"]).parent / "base", _files(_copy(t))
        return [*_differs(base, tuple((k, _version(p), str(p)) for k in sorted({*copy, *BASE}) if k.endswith(".json") for p in (base / k, copy.get(k)) if p))]


BASE = ("site.json", *(f"site.photos/{k}.json" for k in ("solids", "marks", "photos", "materials", "later")))


@functools.lru_cache(32)
def _differs(base, files):
    """The same, worked out again only when one of these `files` changes: (its name, its version, where it is)."""
    nowhere = [[1e9, 1e9], [1e9 + 1, 1e9], [1e9, 1e9 + 1]]  # all that changed is outside it
    copy = {k: Path(p) for k, _, p in files if Path(p) != base / k}
    S = [sitefile.raw(str(p)) if p and p.exists() else {} for p in (base / "site.json", copy.get("site.json"))]
    made = [f"{said} {n}" for part, said in (("things", "model"), ("materials", "material")) for a, z in [[s.get(part, {}) for s in S]] for n in dict.fromkeys([*a, *z]) if a.get(n) != z.get(n)]  # also those nothing is drawn with
    return tuple([*_outside_zone(base, copy, nowhere), *made])


def _erasable(s, P, marks, name):
    return _drawn(s, name) or next((c for c in P if c["name"].lower() == name.lower()), None) or _same_name(marks, name) or _find([*s["elements"], *s["openings"], *P, *marks], name, "mark, photo or thing drawn named")


def _erase(h, b):
    if not {"name", "names", "back_to", "steps"} & set(b):
        raise ValueError("erase what? name, names, back_to or steps")
    if b.get("steps"):
        return [{"steps": _steps(h), "then": "back_to a step puts all as it was just before that change; from step to and_to, changes of the same kind"}]
    if "back_to" in b:
        return _back(h, int(b["back_to"]), b.get("everyone"))
    if "names" in b:
        with h.lock:
            s, marks, P = _site(h), net.load(h.path_of_site)["marks"], photos.load(h.path_of_site)
            found = {}  # all of them are there, each once whatever it is called, before any goes
            for name in [*([b["name"]] if "name" in b else []), *b["names"]]:
                o = _erasable(s, P, marks, name)
                found.setdefault(o["id"], name)
            return [{"erased": [_erase(h, {"name": name})[0] for name in found.values()]}]
    with h.lock:
        s, kept, P = _site(h), net.load(h.path_of_site), photos.load(h.path_of_site)
        o = _erasable(s, P, kept["marks"], b["name"])
        if any(e is o for part in ("elements", "openings") for e in s[part]):
            sitefile.save(h.path_of_site, {**s, **{part: [e for e in s[part] if e is not o] for part in ("elements", "openings")}})
            also = [what for what, L in (("a photo", P), ("a mark", kept["marks"])) if any(e["name"].lower() == b["name"].lower() for e in L)]
            return [{"erased": o["name"], "from": "the plan", **({"still_there": f"{' and '.join(also)} of this name: call again to erase it too"} if also else {})}]
        name = {m["id"]: m["name"] for m in kept["marks"]}
        lost = [{**{k: v for k, v in t.items() if k != "photo"}, "marks": [name[i] for i in t["marks"]]} for t in kept["ties"] if not _shrunk(t, {o["id"]})]
        lost = {"sizes_gone_with_it": lost} if lost else {}
        P, kept = _taken_off(P, kept, {o["id"]})
        photos.save(h.path_of_site, P)
        net.save(h.path_of_site, kept)
        if "image" not in o:
            return [{"erased": o["name"], "from": "all photos", **lost}]
        for end in ("", ".asis"):
            Path(photos.folder(h.path_of_site), o["id"] + end).unlink(missing_ok=True)
        return [{"erased": o["name"], "from": "the photos", **lost}]


_one_search = threading.Lock()


def _holes(h, b):
    if Image is None:
        raise ValueError(PILLOW)
    s, zone, only = _site(h), None if b.get("everywhere") else _zoned(h).get(h.who) or None, []
    if b.get("about"):
        if b.get("everywhere"):
            raise ValueError("about or everywhere, not both")
        only = [solid_ai._which(s, n) for n in b["about"]]
        (x0, x1), (y0, y1) = ((min(v) - .5, max(v) + .5) for v in zip(*(p for e in only for p in _spots(e))))
        zone = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    L, parts = holes.empty(s, zone), holes.near_zone(solid_ai.built(h)[1], zone)
    with _one_search:  # each takes as much memory again as the whole plan
        high, wrong = share.run(h.workers, holes.wrong, s, parts, zone, [o["place"] for o in L[:HOLES]], apart="holes")  # not here: every other call would go slower meanwhile; and always there, whatever plan or copy it is, where what was found before is kept
    for o, z in zip(L, high):
        o["z"] = z
    with h.lock:
        h.holes[:] = [{"who": h.who, **{k: o[k] for k in ("place", "z", "d")}} for o in L[:HOLES]] + [o for o in h.holes if zone and not inside(zone, *o["place"])]
    (x0, x1), (y0, y1) = ((min(v), max(v)) for v in zip(*(zone or [(0, 0), (s["extent"]["width_m"], s["extent"]["height_m"])])))
    k = 1000 / max(x1 - x0, y1 - y0)
    im = Image.new("RGB", (max(200, round((x1 - x0) * k)), max(200, round((y1 - y0) * k))), (245, 246, 243))
    d, on = ImageDraw.Draw(im), lambda p: ((p[0] - x0) * k, (p[1] - y0) * k)
    for e in sorted(s["elements"], key=lambda e: e["does"] != "ground"):
        P = [on(p) for p in outline(e["shape"])]
        d.line(P if e["does"] == "line" else [*P, P[0]], fill=(120, 130, 115))
    for o in L[:HOLES]:
        for a, b_, c, e in re.findall(r"M(\S+) (\S+?)H(\S+?)V(\S+?)H", o["d"]):
            d.rectangle((*on((float(a), float(b_))), *on((float(c), float(e)))), fill=(214, 40, 40))
    for n, o in enumerate(L[:HOLES], 1):
        _write(d, on(o["place"]), str(n), (255, 255, 255), 15)
    told = [{"n": n, **{k: o[k] for k in ("place", "area_m2", "wide_m", "long_m", "beside")}} for n, o in enumerate(L[:HOLES], 1)]
    return [{"holes": told, **({"smaller_ones": len(L) - HOLES} if len(L) > HOLES else {}), "in": f"around {', '.join(e['name'] for e in only)}" if only else "your zone" if zone else "the whole plan", **{k: v[:HOLES] for k, v in wrong.items() if v}, **({"not_listed": more, "why": f"{HOLES} of each at most, the worst first: set these right, then call holes again"} if (more := {k: len(v) - HOLES for k, v in wrong.items() if len(v) > HOLES}) else {}),
             "then": "look at each place in the photos (look, at), draw what is there, then call holes again" if L else "no hole there" if only else "no hole left: every place has a ground or a thing"}, _picture(im)]


from . import solid_ai  # noqa: E402  last: it is made of what is above

TOOLS.update(solid_ai.TOOLS)
LOOKS_AFTER = ("draw", "raise", "make_model")
for _t in LOOKS_AFTER:
    TOOLS[_t]["inputSchema"]["properties"]["beside"] = {"type": "object", "required": ["photo"], "description": "To see the place right after this change, without another call: that photo beside the 3D, as the tool `beside` shows it",
                                                        "properties": {k: TOOLS["beside"]["inputSchema"]["properties"][k] for k in ("photo", "centre", "wide", "without", "outline")}}
_heights, _raise, _models, _make_model, _make_material, _beside = solid_ai._heights, solid_ai._raise, solid_ai._models, solid_ai._make_model, solid_ai._make_material, solid_ai._beside
for _t in TOOLS.values():
    _t["inputSchema"]["properties"]["who"] = _with(text, "Your short name, the same at each call")
