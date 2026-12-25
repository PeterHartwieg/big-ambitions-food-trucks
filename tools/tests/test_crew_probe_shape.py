"""Compile the actual shape helper against instrumented Unity stubs.

This verifies reporting contracts, not Unity physics or installed rig state.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class CrewShapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = [ROOT / 'unity/FoodTrucks/Scripts' / 'CrewProbeShape.cs',
                 ROOT / 'tools/tests/crew_probe_visibility/Stubs.cs',
                 ROOT / 'tools/tests/crew_probe_shape/Scenarios.cs']
        cls.dll = build_harness({}, files, newtonsoft=True, defines=['FOODTRUCKS_CREW_DRIVING_DEV'], implicit_usings=False)

    def run_case(self, name):
        ran = run_harness(self.dll, name, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertIn('PASS:', ran.stdout)

    def test_rotated_and_scaled_roots_and_colliders(self):
        self.run_case('rotation')

    def test_supported_shapes_and_capsule_axes(self):
        self.run_case('shapes')

    def test_disabled_and_inactive_colliders_without_world_bounds(self):
        self.run_case('disabled')

    def test_invalid_dimensions_centers_and_unsupported_shapes(self):
        self.run_case('invalid')

    def test_nonfinite_and_collapsed_transforms_are_refused(self):
        self.run_case('transforms')

    def test_repeated_calls_do_not_allocate(self):
        self.run_case('allocations')
