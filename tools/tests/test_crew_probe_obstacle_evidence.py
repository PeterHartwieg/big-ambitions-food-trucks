"""Exercise the production JSON error helper with Newtonsoft, without Unity stubs."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/tests'))
from dotnet_harness import build_harness, run_harness


class ObstacleEvidenceTests(unittest.TestCase):
    def test_incomplete_preserves_identity_and_emits_exception(self):
        source = (ROOT / 'unity/FoodTrucks/Scripts/CrewProbeTrafficEvidence.cs').read_text()
        helper = source[source.index('        private static void Incomplete('):
                        source.index('        private static JArray Vec(')]
        program = '''using System;
using Newtonsoft.Json.Linq;
static class Program {
''' + helper + '''
    static void Main() {
        var result = new JObject { ["complete"] = true };
        var live = new JObject(); result["live_read"] = live;
        var collider = new JObject { ["cached_instance_id"] = 4868606, ["status"] = "available" };
        live["collider"] = collider;
        var exception = new InvalidOperationException("collider bounds unavailable");
        Incomplete(result, live, "collider", exception);
        Incomplete(result, live, "truck", exception);
        var emitted = JObject.Parse(result.ToString());
        var section = emitted["live_read"]!["collider"]!;
        if ((bool)emitted["complete"]! || (int)section["cached_instance_id"]! != 4868606 ||
            (string?)section["status"] != "error" ||
            (string?)section["error"] != "InvalidOperationException: collider bounds unavailable" ||
            (string?)emitted["live_read"]!["truck"]!["error"] != (string?)section["error"] ||
            !ReferenceEquals(collider, live["collider"]))
            throw new Exception("Incomplete must preserve the section and serialize its identity and exception.");
        Console.WriteLine("obstacle error regression passed");
    }
}
'''
        ran = run_harness(build_harness({'Program.cs': program}, newtonsoft=True, defines=['FOODTRUCKS_CREW_DRIVING_DEV'], implicit_usings=False), timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertIn('obstacle error regression passed', ran.stdout)
