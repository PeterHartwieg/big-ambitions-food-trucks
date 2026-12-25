"""Compile the actual traffic adapter against deterministic native/physics boundaries.

Exercises registry lifetime and observation contracts, not real Unity collision or timing.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class CrewTrafficTests(unittest.TestCase):
    def test_native_observer_contracts(self):
        files = [ROOT / 'unity/FoodTrucks/Scripts/CrewProbeTraffic.cs',
                 ROOT / 'unity/FoodTrucks/Scripts/CrewProbeTrigger.cs',
                 ROOT / 'tools/tests/crew_probe_traffic/Stubs.cs',
                 ROOT / 'tools/tests/crew_probe_traffic/Scenarios.cs']
        ran = run_harness(build_harness({}, files, core=True, implicit_usings=False,
                                        defines=['FOODTRUCKS_CREW_DRIVING_DEV']), timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertIn('adapter harness assertions passed', ran.stdout)

    def test_actual_body_common_trigger_band_and_steady_observation(self):
        files = [ROOT / 'unity/FoodTrucks/Scripts' / name for name in
                 ('CrewProbeTraffic.cs', 'CrewProbeBody.cs', 'CrewProbeShape.cs', 'CrewProbeTrigger.cs')]
        files += [ROOT / 'tools/tests/crew_probe_body' / name for name in ('Stubs.cs', 'Scenarios.cs')]
        files += [ROOT / 'tools/tests/crew_probe_traffic' / name for name in ('IntegratedStubs.cs', 'Integrated.cs')]
        files += sorted((ROOT / 'Core/CrewDriving').glob('*.cs'))
        ran = run_harness(build_harness({}, files, implicit_usings=False, startup='TrafficIntegrated',
                                        defines=['FOODTRUCKS_CREW_DRIVING_DEV', 'TRAFFIC_INTEGRATION', 'CREW_PROBE_BODY_TESTS']),
                          timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertIn('integrated trigger assertions passed', ran.stdout)
