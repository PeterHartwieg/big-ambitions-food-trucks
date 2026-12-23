"""Stop results on the vehicle page: the production view against a recording box, with the shipped text and rules."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'unity/FoodTrucks/Scripts'


def between(source, start, end):
    at = source.index(start)
    return source[at:source.index(end, at)]


class VehicleResultsTests(unittest.TestCase):
    def test_boxes_text_and_advice(self):
        with tempfile.TemporaryDirectory(prefix='ft-results-') as directory:
            folder = Path(directory)
            (folder / 'Program.cs').write_text(HARNESS, encoding='utf-8')
            (folder / 'Harness.csproj').write_text(f'''<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
<OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework><Nullable>enable</Nullable>
<ImplicitUsings>enable</ImplicitUsings><NuGetAudit>false</NuGetAudit></PropertyGroup><ItemGroup>
<Compile Include="{SCRIPTS / 'VehicleResults.cs'}" />
<ProjectReference Include="{ROOT / 'Core/FoodTrucks.Core.csproj'}" />
<PackageReference Include="Newtonsoft.Json" Version="13.0.2" /></ItemGroup></Project>''', encoding='utf-8')
            result = subprocess.run(['dotnet', 'run', '--project', str(folder / 'Harness.csproj'), '-v:q', '--', str(ROOT)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('PASS: vehicle results', result.stdout)

    def test_selling_records_each_visit_before_its_place_is_forgotten(self):
        source = (SCRIPTS / 'CartSelling.cs').read_text(encoding='utf-8')
        close = between(source, 'private void Close(VehicleState vehicle, string messageKey', 'private static bool RoutineClose(')
        self.assertLess(close.index('StopVisits.SoldOut('), close.index('vehicle.OpenPitch = null;'))
        self.assertLess(close.index('StopVisits.SoldOut('), close.index('vehicle.HireStop = null;'))
        tick = between(source, 'private void Tick(SaveState state', 'public static void Paid(')
        self.assertLess(tick.index('"foodtrucks:notification_sold_out", from)'), tick.index('StopVisits.Open('))
        self.assertLess(tick.index('StopVisits.Open('), tick.index('VendorBook.OwnCustomers('))
        self.assertLess(tick.index('simulator.Advance('), tick.index('StopVisits.Left('))
        self.assertIn('new HeldSale(customer.Key, items, soldAt, inPerson, visit)', tick)
        self.assertIn('sale.InPerson, sale.Visit, sale.Minute)', between(source, 'private void PayHeld(', 'internal static Dictionary<string, int> HeldUnits('))
        self.assertIn('StopVisits.Served(', between(source, 'private bool ServeCustomer(', 'private void FlushCrewSales('))
        vendor = between(source, 'internal static long VendorSellOne(', 'private static void TrackStock(')
        self.assertLess(vendor.index('if (cents < 0) return -1;'), vendor.index('StopVisits.Served('))

    def test_both_pages_show_the_results(self):
        self.assertIn('VehicleResults.Week(third, rules.StopResults, vehicle, kind);', (SCRIPTS / 'BizManVehiclePage.cs').read_text(encoding='utf-8'))
        self.assertIn('VehicleResults.Day(column, rules.StopResults, vehicle, kind, day);', (SCRIPTS / 'BizManWeekPlan.cs').read_text(encoding='utf-8'))


HARNESS = r'''
global using UnityEngine;
using System.Globalization;
using System.Text.RegularExpressions;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Rules;
using FoodTrucks.Core.Saves;
using Newtonsoft.Json.Linq;

namespace UnityEngine
{
    public struct Color { public string Name; }
    public class Transform { }
}
namespace UI { }
namespace Extensions { public static class CultureHelper { public static CultureInfo CultureInfo = CultureInfo.InvariantCulture; } }

namespace FoodTrucks
{
    public class Colors { public Color lightRed = new() { Name = "red" }, orange = new() { Name = "orange" }; }
    public class GlobalReferences { public Colors colors = new(); }
    public static class InstanceBehavior<T> where T : new() { public static T Instance = new(); }
    public class SaveGameManager { public static SaveGameManager? Current = new(); public int Day = 9; }

    internal static class BizManParts
    {
        internal static readonly List<string> Lines = new();
        internal sealed class Box
        {
            internal Box(Transform parent, string title) => Lines.Add("# " + title);
            internal void Row(string first, string second, string third = "", Color? secondColour = null) =>
                Lines.Add($"{first} = {second}{(secondColour == null ? "" : " [" + secondColour.Value.Name + "]")}");
            internal void Paragraph(string text, Color? colour = null) => Lines.Add($"> {text}{(colour == null ? "" : " [" + colour.Value.Name + "]")}");
            internal void TableHeader(float[] edges, params string[] cells) => Cells(edges, cells, null);
            internal void TableRow(float[] edges, string[] cells, Color?[]? colours, Action? click) => Cells(edges, cells, colours);
            private static void Cells(float[] edges, string[] cells, Color?[]? colours)
            {
                Program.Equal(edges.Length, cells.Length);
                if (colours != null) Program.Equal(cells.Length, colours.Length);
                Lines.Add(string.Join(" | ", cells.Select((c, i) => c + (colours?[i] == null ? "" : " [" + colours[i]!.Value.Name + "]"))));
            }
        }
    }

    internal static class BizManVehiclePage
    {
        internal static JObject Locale = new();
        internal static string Text(string key) => Format(key);
        internal static string Format(string key, params (string Key, string Value)[] values)
        {
            var text = (string?)Locale[key] ?? throw new Exception("No text for " + key);
            foreach (var (name, value) in values)
            {
                if (!text.Contains("{" + name + "}")) throw new Exception($"{key} has no {{{name}}}");
                text = text.Replace("{" + name + "}", value);
            }
            if (Regex.IsMatch(text, @"\{\w+\}")) throw new Exception($"{key} left a placeholder: {text}");
            return text;
        }
    }
    internal static class BizManWeekPlan { internal static string DayName(DayOfWeek day) => BizManVehiclePage.Text("foodtrucks:weekday_" + day.ToString().ToLowerInvariant()); }
    internal static class CartSelling { internal static string Money(long cents) => "$" + (cents / 100.0).ToString("N2", CultureInfo.InvariantCulture); }
    internal static class RouteStops { internal static string Label(ScheduleStop stop) => $"at {stop.X:0},{stop.Z:0}"; }
    internal static class World
    {
        internal static bool TryParsePitch(string key, out double x, out double z)
        {
            x = z = 0;
            var parts = key.Split(':');
            return parts.Length == 2 && double.TryParse(parts[0], out x) && double.TryParse(parts[1], out z);
        }
    }

    internal static class Program
    {
        internal static void Equal<T>(T expected, T actual)
        {
            if (!EqualityComparer<T>.Default.Equals(expected, actual)) throw new Exception($"expected {expected}, got {actual}");
        }

        private static void Shows(Action draw, params string[] expected)
        {
            BizManParts.Lines.Clear();
            draw();
            var got = string.Join("\n", BizManParts.Lines);
            if (got != string.Join("\n", expected)) throw new Exception("expected:\n" + string.Join("\n", expected) + "\ngot:\n" + got);
        }

        private static StopVisit Visit(int day, string spot, Action<StopVisit>? change = null)
        {
            var visit = new StopVisit { Day = day, SpotKey = spot, Minutes = 120, Customers = 40, Units = 50, SalesCents = 20_000 };
            change?.Invoke(visit);
            return visit;
        }

        private static void Main(string[] args)
        {
            BizManVehiclePage.Locale = JObject.Parse(File.ReadAllText(Path.Combine(args[0], "unity/FoodTrucks/Locales/en.json")));
            var rules = RuleTables.Parse(File.ReadAllText(Path.Combine(args[0], "data/rules.json"))).StopResults;
            var column = new Transform();
            Shows(() => VehicleResults.Week(column, rules, null, "cart"),
                "# Last 7 days", "> No results yet. They appear once this vehicle has been open for business.");
            Shows(() => VehicleResults.Day(column, rules, new VehicleState(), "cart", DayOfWeek.Monday),
                "# Monday: results, last 14 days", "> No results for this day yet.");

            var truck = new VehicleState
            {
                Schedule = new HireSchedule { Stops = { new ScheduleStop { Day = DayOfWeek.Monday, SpotKey = "10:20", X = 11, Z = 22, OpenAt = 600, CloseAt = 800 } } },
                StopVisits =
                {
                    Visit(8, "300:-40", v => { v.MinutesSoldOut = 95; v.NothingLeft = 2; }),
                    Visit(8, "10:20", v => { v.GaveUp = 6; v.QueueFull = 4; }),
                    Visit(9, "10:20", v => v.UnstaffedMinutes = 75),
                    Visit(9, "50:60", v => v.SalesCents = 3_000),
                }
            };
            Shows(() => VehicleResults.Day(column, rules, truck, "truck", DayOfWeek.Monday),
                "# Monday: results, last 14 days",
                "Stop | Open | Served | Walked away | An hour | Missed",
                "at 11,22 | 2 h 0 min | 40 | 10 (20%) [red] | $100.00 | About $50.00",
                "at 300,-40 | 2 h 0 min | 40 | 2 (5%) | $100.00 | About $168.33",
                "> at 11,22: 20% left because of the line. Put two workers on shift, use more skilled crew or raise prices. [orange]",
                "> at 300,-40: Food ran out 1 h 35 min before closing. Load more of what sells here, or add Extra Storage. [orange]");
            Shows(() => VehicleResults.Day(column, rules, truck, "cart", DayOfWeek.Tuesday),
                "# Tuesday: results, last 14 days",
                "Stop | Open | Served | Walked away | An hour | Missed",
                "at 11,22 | 3 h 15 min | 40 | 0 | $100.00 | -",
                "at 50,60 | 2 h 0 min | 40 | 0 | $15.00 | -",
                "> at 11,22: Nobody was serving for 1 h 15 min. Put crew on shift for the whole stop. [orange]",
                "> at 50,60: Sales are far below this vehicle's other stops. Try another time or place. [orange]");
            Shows(() => VehicleResults.Week(column, rules, truck, "truck"),
                "# Last 7 days",
                "Customers served = 160",
                "Sales per open hour = $78.75",
                "Walked away = 12 (7%)",
                "Tired of waiting = 6",
                "Line was full = 4",
                "Nothing left for them = 2",
                "Open with nobody serving = 1 h 15 min",
                "> Best stop: Monday, at 11,22, $100.00 an hour.",
                "> Most to gain: Monday, at 300,-40, about $168.33 missed in 14 days.",
                "> Food ran out 1 h 35 min before closing. Load more of what sells here, or add Extra Storage. [orange]");

            truck.StopVisits.RemoveAll(v => v.Day == 9 || v.SpotKey != "10:20");
            truck.StopVisits[0].GaveUp = truck.StopVisits[0].QueueFull = 0;
            truck.StopVisits[0].NothingLeft = 10;
            Shows(() => VehicleResults.Day(column, rules, truck, "cart", DayOfWeek.Monday),
                "# Monday: results, last 14 days",
                "Stop | Open | Served | Walked away | An hour | Missed",
                "at 11,22 | 2 h 0 min | 40 | 10 (20%) [red] | $100.00 | About $50.00",
                "> at 11,22: Food ran out. Load more of what sells here, or add Extra Storage. [orange]");
            truck.StopVisits[0].NothingLeft = 0;
            truck.StopVisits[0].QueueFull = 10;
            Shows(() => VehicleResults.Day(column, rules, truck, "cart", DayOfWeek.Monday),
                "# Monday: results, last 14 days",
                "Stop | Open | Served | Walked away | An hour | Missed",
                "at 11,22 | 2 h 0 min | 40 | 10 (20%) [red] | $100.00 | About $50.00",
                "> at 11,22: 20% left because of the line. A more skilled worker serves faster, higher prices shorten the line, and a truck has room for two workers. [orange]");
            foreach (var key in BizManVehiclePage.Locale.Properties().Select(p => p.Name).Where(n => n.StartsWith("foodtrucks:results_")))
            {
                var name = key["foodtrucks:results_".Length..];
                var source = File.ReadAllText(Path.Combine(args[0], "unity/FoodTrucks/Scripts/VehicleResults.cs"));
                var used = source.Contains("results_" + name + "\"") || source.Contains("(\"" + name + "\",") ||
                           name.StartsWith("advice_slowservice_") && source.Contains("results_advice_slowservice_\"");
                if (!used) throw new Exception("unused text " + key);
            }
            Console.WriteLine("PASS: vehicle results");
        }
    }
}
'''


if __name__ == '__main__':
    unittest.main()
