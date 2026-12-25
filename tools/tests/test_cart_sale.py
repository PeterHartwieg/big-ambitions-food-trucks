"""Run the production sale adapter against controlled native payment/deletion/UI boundaries."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class CartSaleAdapterTests(unittest.TestCase):
    def test_sale_lifecycle(self):
        source = (ROOT / 'unity/FoodTrucks/Scripts/OverlayButtons.cs').read_text()
        start = source.index('internal static void CommissaryCartCtaPostfix(')
        end = source.index('{', start) + 1
        depth = 1
        while depth:
            depth += (source[end] == '{') - (source[end] == '}')
            end += 1
        overlay = 'using System; namespace FoodTrucks { static class OverlayButtons {' + source[start:end] + '} }'
        includes = [ROOT / 'unity/FoodTrucks/Scripts/CartSale.cs', ROOT / 'tools/tests/cart_sale/Scenarios.cs']
        result = run_harness(build_harness({'Overlay.cs': overlay}, includes, core=True, newtonsoft=True), timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS: cart sale', result.stdout)
