import unittest

from textutils import slugify


class SlugifyTests(unittest.TestCase):
    def test_punctuation_and_whitespace(self):
        self.assertEqual(slugify("  Hello, World!  "), "hello-world")

    def test_repeated_separators(self):
        self.assertEqual(slugify("Already--Slugged"), "already-slugged")

    def test_empty_result(self):
        self.assertEqual(slugify("!!!"), "")


if __name__ == "__main__":
    unittest.main()
