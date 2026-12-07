import unittest

from calculator import average


class AverageTests(unittest.TestCase):
    def test_non_empty_mean(self):
        self.assertAlmostEqual(average([2, 4, 6]), 4.0)

    def test_empty_mean_is_zero(self):
        self.assertEqual(average([]), 0.0)

    def test_generator_input(self):
        self.assertAlmostEqual(average(value for value in [1, 2, 3]), 2.0)


if __name__ == "__main__":
    unittest.main()
