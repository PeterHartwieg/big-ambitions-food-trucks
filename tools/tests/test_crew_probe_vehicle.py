"""Compile the actual native ownership adapter against instrumented boundaries.

The fake engine deliberately retains its running cache after StopEngine. These
checks establish adapter behavior, not native physics or successful driving.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class CrewProbeVehicleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = [ROOT / 'unity/FoodTrucks/Scripts' / 'CrewProbeVehicle.cs']
        files += [ROOT / 'tools/tests/crew_probe_vehicle' / name
                  for name in ('Stubs.cs', 'Scenarios.cs')]
        cls.dll = build_harness({}, files, defines=['FOODTRUCKS_CREW_DRIVING_DEV'], implicit_usings=False)

    def run_case(self, *args):
        ran = run_harness(self.dll, *args, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertIn('PASS:', ran.stdout)

    def test_stale_running_cache_admits_without_writes(self):
        self.run_case('admission')

    def test_begin_restore_and_reacquisition_preserve_commanded_off_state(self):
        self.run_case('lifecycle')

    def test_fresh_parked_ignition_true_is_admitted_and_restored_without_extra_starts(self):
        self.run_case('fresh-default')

    def test_unsafe_native_states_are_refused_before_any_write(self):
        for state in ('ignition-controller', 'starter', 'controller', 'player', 'dynamic', 'linear', 'angular'):
            with self.subTest(state=state):
                self.run_case('refusal', state)

    def test_partially_failed_native_start_restores_without_restarting(self):
        self.run_case('partial')
