"""Compile the actual read-only inspector and command against instrumented native stubs.

This verifies reporting contracts, not Unity physics or installed rig state.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class CrewVisibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = [ROOT / 'unity/FoodTrucks/Scripts' / name
                 for name in ('CrewProbeVisibility.cs', 'CrewProbeShape.cs', 'TestBridgeCrewDrive.cs')]
        files += [ROOT / 'tools/tests/crew_probe_visibility' / name
                  for name in ('Stubs.cs', 'Scenarios.cs')]
        cls.dll = build_harness({}, files, newtonsoft=True, defines=['FOODTRUCKS_CREW_DRIVING_DEV'], implicit_usings=False)

    def run_case(self, name):
        ran = run_harness(self.dll, name, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertIn('PASS:', ran.stdout)

    def test_every_collider_and_exact_native_roles_without_writes(self):
        self.run_case('inventory')

    def test_native_precedence_matrix_and_grouping(self):
        self.run_case('rules')

    def test_shape_local_bounds_and_unknown_shapes(self):
        self.run_case('bounds')

    def test_inventory_and_model_limits_are_explicit(self):
        self.run_case('limits')

    def test_reporting_failures_leave_collider_inventory_readable(self):
        self.run_case('failures')

    def test_command_requires_actual_owned_spawned_food_truck(self):
        self.run_case('command')

    def test_collider_and_rigidbody_overrides_and_world_positions(self):
        self.run_case('overrides')

    def test_unavailable_diagnostic_values_are_explicit(self):
        self.run_case('unknowns')
