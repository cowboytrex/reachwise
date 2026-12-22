import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.validate import parse_version
from app.engine import Engine


class Basic(unittest.TestCase):
    def test_version(self):
        self.assertEqual(parse_version("1.2.3"), (1, 2, 3))
        self.assertIsNone(parse_version("01.2.3"))
        self.assertIsNone(parse_version("1.2"))

    def test_health_and_auth(self):
        e = Engine(tempfile.mkdtemp())
        s, _ = e.handle("GET", "/health", {}, {}, b"")
        self.assertEqual(s, 200)
        s, b = e.handle("POST", "/releases", {}, {}, b"{}")
        self.assertEqual(s, 401)


if __name__ == "__main__":
    unittest.main()
