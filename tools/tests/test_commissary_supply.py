"""The commissary's supply forecast in the phone call and the to-do list: the production adapter, the call step and the
logistics lookup against controlled stand-ins (tools/tests/commissary_supply/Scenarios.cs), and their wiring."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'unity/FoodTrucks/Scripts'


def method(filename, signature):
    source = (SCRIPTS / filename).read_text(encoding='utf-8')
    start = source.index(signature)
    end = source.index('{', source.index(')', start)) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def extracted():
    supply = method('Commissary.cs', 'private static DialogEntry? Supply(').replace('private static', 'internal static', 1)
    offer = method('Commissary.cs', 'internal static (int Box, long UnitCents)? Offer(string name, bool machine)')
    targets = method('LogisticsCommissary.cs', 'internal static HashSet<string> TargetsAt(')
    return f'''using BigAmbitions.Items; using Entities; using FoodTrucks.Core.Commissary; using Helpers; using Localizor;
using UI.Smartphone.Apps.Contacts;
namespace FoodTrucks {{
static partial class CommissaryDialog {{ {supply} }}
static partial class Commissary {{ {offer} }}
static partial class LogisticsCommissary {{ {targets} }}
}}
'''


class CommissarySupplyTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('dotnet'), 'needs dotnet')
    def test_production_code_against_stand_ins(self):
        major = subprocess.check_output(['dotnet', '--version'], text=True).split('.')[0]
        with tempfile.TemporaryDirectory(prefix='ft-commissary-supply-') as directory:
            folder = Path(directory)
            (folder / 'Extracted.cs').write_text('#nullable enable\n' + extracted(), encoding='utf-8')
            (folder / 'Harness.csproj').write_text(f'''<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
<OutputType>Exe</OutputType><TargetFramework>net{major}.0</TargetFramework><Nullable>enable</Nullable>
<ImplicitUsings>enable</ImplicitUsings><NuGetAudit>false</NuGetAudit></PropertyGroup><ItemGroup>
<PackageReference Include="Newtonsoft.Json" Version="13.0.2" />
<ProjectReference Include="{escape(str(ROOT / 'Core/FoodTrucks.Core.csproj'))}" />
<Compile Include="{escape(str(SCRIPTS / 'CommissarySupplyPlan.cs'))}" />
<Compile Include="{escape(str(ROOT / 'tools/tests/commissary_supply/Scenarios.cs'))}" />
</ItemGroup></Project>''', encoding='utf-8')
            result = subprocess.run(['dotnet', 'run', '--project', str(folder / 'Harness.csproj'), '-v:q', '--', str(ROOT)],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PASS: commissary supply', result.stdout)

    def test_call_and_todos_are_wired(self):
        self.assertIn('OnConfirm = Guard(() => Supply(siteId))', method('Commissary.cs', 'private static DialogEntry Menu('))
        self.assertIn('return ReadBack(siteId, quote);', method('Commissary.cs', 'private static DialogEntry? FormSet('))
        self.assertIn('wanted.AddRange(CommissarySupplyPlan.Warnings(state));', method('VehicleTodos.cs', 'private static void Reconcile('))
        self.assertIn('CommissarySupplyPlan.OpenContact(', method('VehicleTodos.cs', 'public static bool ClickPrefix('))
        self.assertIn('CommissarySupplyPlan.SiteOf(', method('VehicleTodos.cs', 'private static void SetDestination('))

    def test_every_warning_kind_and_used_key_has_text(self):
        locale = json.dumps(json.loads((ROOT / 'unity/FoodTrucks/Locales/en.json').read_text(encoding='utf-8')))
        kinds = re.search(r'enum VehicleWarningKind\s*\{(.*?)\}', (ROOT / 'Core/Fleet/VehicleWarnings.cs').read_text(encoding='utf-8'), re.S).group(1)
        todos = (SCRIPTS / 'VehicleTodos.cs').read_text(encoding='utf-8')
        for kind in re.findall(r'(\w+) = \d+', kinds):
            with self.subTest(kind=kind):
                key = re.search(rf'\[VehicleWarningKind\.{kind}\] = "([^"]+)"', todos)
                self.assertIsNotNone(key)
                self.assertIn(f'"{key.group(1)}"', locale)
        used = set(re.findall(r'"(foodtrucks:\w+)"', (SCRIPTS / 'CommissarySupplyPlan.cs').read_text(encoding='utf-8')
                              + method('Commissary.cs', 'private static DialogEntry? Supply(')))
        for key in used | {'foodtrucks:commissary_supply_more_one'}:
            self.assertIn(f'"{key}"', locale)


if __name__ == '__main__':
    unittest.main()
