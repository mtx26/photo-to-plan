import json
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from photo_to_plan import site as sitefile
from photo_to_plan import things
from photo_to_plan.editor import page

SITE = sitefile.load("examples/site.json")


def thing(look, points, does="go_around", **more):
    return {"id": "x", "name": "x", "does": does, "look": look, "shape": {"form": "points", "points": points}, **more}


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class DrawingTest(unittest.TestCase):
    """What draws the plan in detail (drawing.js), run as the page runs it."""

    def drawn(self, *elements, fine="true", views=None):
        consts = "\n".join(re.search(rf"^const {k} = .*$", page(), re.M)[0] for k in ("LOOK", "RANK", "VIEWS"))
        consts += f"\nObject.assign(VIEWS, {json.dumps(views or things.views({'things': things.FORMER}))});"
        code = f"{consts}\n{Path('photo_to_plan/drawing.js').read_text(encoding='utf-8')}\nconsole.log(JSON.stringify(dressed({json.dumps(elements)}, 20, 10, LOOK, {fine})))"
        said = json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True).stdout)
        return said["box"], ET.fromstring(said["svg"]), said["svg"]

    def test_everything_of_a_plan_is_drawn_and_nothing_is_not_a_number(self):
        _, root, text = self.drawn(*SITE["elements"])
        self.assertGreater(len(list(root.iter())), len(SITE["elements"]))
        self.assertNotRegex(text, "NaN|undefined|Infinity")

    def test_a_material_keeps_its_texture_in_a_colour_of_its_own(self):
        *_, text = self.drawn(thing("gravel", [[2, 2], [8, 2], [8, 6], [2, 6]], "ground", colour="#9a9080"))
        self.assertIn(".c-9a9080{fill:#9a9080", text)
        self.assertIn("#t-gravel", text)

    def test_what_goes_past_the_edges_is_drawn(self):
        box, *_ = self.drawn(thing("water", [[-5, 2], [25, 2], [25, 4], [-5, 4]]))
        self.assertLessEqual(box[0], -5)
        self.assertGreaterEqual(box[0] + box[2], 25)

    def test_what_is_kilometres_wide_by_mistake_is_drawn_with_as_few_pieces(self):
        far = [[1, 1], [9e4, 1], [9e4, 6e4], [1, 6e4]]
        for e in (thing("stone", far), thing("water", far), thing("steps", far, "ground"), thing("earth", far, thing="tunnel"), thing("earth", [[1, 1], [9e4, 1], [9e4, 1.3], [1, 1.3]])):
            box, _, text = self.drawn(e)
            self.assertLess(len(text), 3_000_000, e)
            self.assertLessEqual(box[2], 60)

    def test_a_name_never_becomes_code(self):
        self.assertNotIn("<script", self.drawn(thing("earth", [[1, 1], [3, 1], [3, 3]], name="<script>", thing="<script>"))[2])

    def test_every_thing_is_drawn_inside_its_outline_and_turns_with_its_front(self):
        P = [[5, 4], [7, 4], [7, 5], [5, 5]]
        for name in (*things.THINGS, *things.FORMER):
            with self.subTest(name):
                _, root, text = self.drawn(thing("wood", P, "closed", thing=name))
                self.assertNotRegex(text, "NaN|undefined|Infinity")
                self.assertNotEqual(text, self.drawn(thing("wood", P, "closed"))[2])
                if name in things.FORMER:
                    self.assertNotEqual(*(self.drawn(thing("wood", P, "closed", thing=name, front_deg=a))[2] for a in (90, 0)))
                    for shape in ({"form": "points", "points": P}, {"form": "ellipse", "x": 6, "y": 4.5, "length_m": 2, "width_m": 1, "angle_deg": 0}):
                        _, root, _ = self.drawn({**thing("wood", P, "closed", thing=name), "shape": shape})
                        at = [(float(x), float(y)) for e in list(root)[1][-1] if "shadow" not in e.get("class", "") for x, y in re.findall(r"[ML]([-\d.]+) ([-\d.]+)", e.get("d", ""))]
                        self.assertTrue(at)
                        self.assertTrue(all(abs(x - 6) <= 1.002 and abs(y - 4.5) <= .502 if shape["form"] == "points" else (x - 6) ** 2 + 4 * (y - 4.5) ** 2 <= 1.01 for x, y in at))

    def test_from_afar_a_bush_of_small_leaves_is_one_shape_and_a_small_knob_is_left_out(self):
        P, square = [[5, 4], [7, 4], [7, 6], [5, 6]], lambda x, y, a: [[x - a, y - a], [x + a, y - a], [x + a, y + a], [x - a, y + a]]
        leaves = [["leaves", .1 * (i % 3), False, [square(i / 10 - .95, j / 10 - .95, .02)]] for i in range(20) for j in range(20)]
        views = {"bush": {"size": [2, 2], "seen": leaves}, "box": {"size": [2, 2], "seen": [["wood", .5, True, [square(0, 0, 1)]], ["metal", 0, False, [square(0, 0, .02)]]]}}
        near, far = (self.drawn(thing("leaves", P, thing="bush"), fine=f, views=views)[2] for f in ("true", "false"))
        self.assertGreater(near.count("<path"), 400)
        self.assertLess(far.count("<path"), 60)
        self.assertRegex(far, r'style="fill:#[0-9a-f]{6};stroke:#[0-9a-f]{6}"')
        near, far = (self.drawn(thing("wood", P, "closed", thing="box"), fine=f, views=views)[2] for f in ("true", "false"))
        self.assertIn('class="f-metal"', near)
        self.assertNotIn('class="f-metal"', far)
        self.assertIn("fill:#cca97d", far)  # the wood with its light, as white laid over it at .15 makes it

    def test_the_drawing_is_the_same_each_time(self):
        for look, points in (("stone", [[1, 1], [6, 1], [6, 5], [1, 5]]), ("stone", [[1, 1], [6, 1], [6, 1.3], [1, 1.3]]), ("earth", [[1, 1], [6, 1], [6, 5]])):
            self.assertEqual(self.drawn(thing(look, points))[2], self.drawn(thing(look, points))[2])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class PageTest(unittest.TestCase):
    def node(self, code, *how):
        return subprocess.run(["node", *how, "-"], input=code, capture_output=True, text=True)

    def test_the_script_of_the_page_can_be_read(self):
        script = max(re.findall(r"<script[^>]*>(.*?)</script>", page(), re.S), key=len)
        r = self.node(script, "--check")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])

    def test_the_last_four_drawings_are_kept(self):
        code = re.search(r"^let drawn = .*?^}$", page(), re.M | re.S)[0]
        r = self.node("""let site = { elements: [{ id: 1 }], extent: { width_m: 9, height_m: 9 } }, STUFF = {}, had = { has: "" }, drag = null, made = 0; const gone = [], area = () => null, dyed = e => e, LOOK = {};
const dressed = () => ({ svg: "", box: [0, 0, 1, 1] }); URL.createObjectURL = () => "u" + ++made; URL.revokeObjectURL = u => gone.push(u);
""" + code + """
const at = (id, live) => { site.elements = [{ id }]; return detailed(true, live)[0].match(/u\\d+/)[0] };
const out = [1, 2, 1, 3, 4, 5].map(i => at(i)); drag = { moved: true }; out.push(at(6, true)); drag = null; STUFF = { a: "#000000" }; out.push(at(5)); console.log(JSON.stringify([out, gone]))""")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        self.assertEqual(json.loads(r.stdout), [["u1", "u2", "u1", "u3", "u4", "u5", "u5", "u6"], ["u2", "u1"]])  # the oldest seen goes first; while dragging, the last stays; other colours, another drawing

    def test_the_photo_and_the_3d_move_together(self):
        both = re.search(r"^function both\(.*?^}$", page(), re.M | re.S)[0]
        r = self.node("""let nearBoth = null; const image = { width: { baseVal: { value: 1200 } }, height: { baseVal: { value: 400 } } }, V = [];
const S = [0, 1].map(i => ({ getBoundingClientRect: () => ({ left: i * 300, top: 0, width: 300, height: 400 }), querySelector: () => image, setAttribute: (_, v) => V[i] = v.split(" ").map(Number) })), twins = () => S;
""" + both + """
const out = []; for (const a of [[0, 0, 2, [75, 100]], [-30, 0, 1, [400, 100]], [9999, 9999, 1, [10, 10]], [0, 0, .01, [10, 10]]]) { both(...a); out.push([...V]) } console.log(JSON.stringify(out))""")
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        said = json.loads(r.stdout)
        for left, right in said:
            self.assertEqual([left[0] + 600, *left[1:]], right)
        self.assertEqual(said[0][0], [187.5, 50, 150, 200])  # what was under the pointer is still there
        self.assertEqual(said[1][0], [202.5, 50, 150, 200])  # dragged from the 3D
        self.assertEqual(said[2][0][:2], [0, 0])  # never past the edge, where the other half begins
        self.assertEqual(said[3][0][2:], [300, 400])  # never smaller than its half of the screen
