import unittest
import bridge as b


class SlidePro(unittest.TestCase):
    def press(self, state, scan, value=1, code=1):
        return b.slide_decode("t", state, code, value, scan)

    def test_front_and_keyboard(self):
        for scan, name in [(0x000c0046, "back"), (0x0007001e, "1"),
                           (0x00070077, "select")]:
            self.assertEqual(self.press({}, scan)["button"], name)

    def test_release_without_scan(self):
        state = {}
        self.press(state, 0x000c00e9, code=115)
        self.assertEqual(self.press(state, None, 2, 115)["action"], "repeat")
        self.assertEqual(self.press(state, None, 0, 115)["button"], "volume_up")

    def test_typed_text_is_not_published(self):
        state = {}
        self.assertIsNone(self.press(state, 0x00070004))
        self.assertIsNone(self.press(state, 0x000700e1, code=42))
        self.assertIsNone(self.press(state, 0x0007001e, code=2))
        self.press(state, 0x000700e1, 0, 42)
        self.assertEqual(self.press(state, 0x0007001e, code=2)["button"], "1")

    def test_vendor_reports_from_the_pi(self):
        held = {}
        def read(raw):
            return [(e["button"], e["action"]) for e in
                    b.vendor_events(b.SLIDE_ADDRESS, "t", bytes.fromhex(raw), held)]
        for raw, name in [("113d00", "tivo"), ("113e00", "live_tv"), ("114200", "thumbs_up")]:
            self.assertEqual(read(raw), [(name, "press")])
            self.assertEqual(read("110000"), [(name, "release")])
        for other in ("104200", "131e", "fc0311"):
            self.assertEqual(read(other), [])

    def test_keyboard_text(self):
        state, typed = {}, {}
        def key(scan, value=1):
            return b.slide_text(state, typed, value, scan)
        self.assertEqual(key(0x00070004), {"op": "append", "text": "a"})
        self.assertIsNone(key(0x00070004, 0))
        state["shift"] = {0x000700e1}
        self.assertEqual(key(0x00070005)["text"], "B")
        self.assertEqual(key(0x0007001e)["text"], "!")
        state.clear()
        self.assertEqual(key(0x0007005a)["text"], "2")
        self.assertEqual(key(b.BACKSPACE), {"op": "set", "text": "aB!"})
        self.assertIsNone(key(0x000c0042))
        typed.clear()
        self.assertEqual(key(b.BACKSPACE)["op"], "clear")

    def test_tv_power(self):
        event = b.slide_decode("x", {}, 116, 1, 0x000c0030)
        self.assertEqual((event["button"], event["action"]), ("power", "press"))


if __name__ == "__main__":
    unittest.main()
