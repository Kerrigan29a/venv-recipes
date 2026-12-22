import unittest
from pathlib import Path

from wheel_recipes import Runtime
from wheel_recipes.loader import load


class GumTests(unittest.TestCase):
    def test_signed_checksums_and_default_isolation(self) -> None:
        recipe = load(Path(__file__).parent)
        self.assertEqual(len(recipe.targets), 9)
        self.assertEqual(len(recipe.archives), 15)
        assert recipe.checksums and recipe.signature
        self.assertEqual(recipe.signature.url, recipe.checksums.url + ".sigstore.json")
        self.assertEqual(recipe.runtime, Runtime())
