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

    def drawn(self, *elements):
        consts = "\n".join(re.search(rf"^const {k} = .*$", page(), re.M)[0] for k in ("LOOK", "RANK", "VIEWS"))
        consts += f"\nObject.assign(VIEWS, {json.dumps(things.views({'things': things.FORMER}))});"
        code = f"{consts}\n{Path('photo_to_plan/drawing.js').read_text(encoding='utf-8')}\nconsole.log(JSON.stringify(dressed({json.dumps(elements)}, 20, 10, LOOK, true)))"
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
