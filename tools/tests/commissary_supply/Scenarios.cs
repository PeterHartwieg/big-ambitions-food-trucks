using System.Text.RegularExpressions;
using BigAmbitions.Items;
using Entities;
using FoodTrucks;
using FoodTrucks.Core.Commissary;
using FoodTrucks.Core.Demand;
using FoodTrucks.Core.Saves;
using FoodTrucks.Core.Selling;
using Helpers;
using Streets;
using UI;

static class Program
{
    const string Site = "hells-kitchen", HotDog = "ba:itemname_hotdog", Grill = "ba:itemname_hotdoggrill";
    static int checks;

    static void Equal(object? expected, object? actual, string what)
    {
        checks++;
        if (!Equals(expected, actual)) throw new Exception($"{what}: expected {expected ?? "null"}, got {actual ?? "null"}");
    }

    static void Main(string[] args)
    {
        var root = args[0];
        string Data(string name) => File.ReadAllText(Path.Combine(root, "data", name));
        Localizor.LocalizorManager.Load(Path.Combine(root, "unity/FoodTrucks/Locales/en.json"));
        DemandData.Tables = DemandTables.Parse(Data("demand.json"), Data("economy.json"), Data("zones.json"));
        DemandData.Commissaries = CommissaryTables.Parse(Data("commissaries.json"));
        DemandData.Rules = new RulesStub { Commissary = new CommissaryRules(foodBoxesPerWeek: 20) };
        ItemsGetter.Items[HotDog] = new Item { boxSize = 40, Wholesale = 1.5f };
        ItemsGetter.Items[Grill] = new Item { boxSize = 9, Wholesale = 0f, DefaultMarketPrice = 100f };

        Equal((40, 150L), FoodTrucks.Commissary.Offer(HotDog, false), "food offer");
        Equal((1, 10000L), FoodTrucks.Commissary.Offer(Grill, true), "machine offer");
        Equal(null, FoodTrucks.Commissary.Offer("ba:itemname_gone", false), "missing item");

        var state = Fresh();
        var warning = CommissarySupplyPlan.Warnings(state).Single();
        Equal("SupplyRunningOut v1 " + HotDog, warning.ToString(), "to-do");
        var entry = CommissaryDialog.Supply(Site)!;
        Equal("foodtrucks:dialog_commissary_supply", entry.messageData.Key, "message");
        Equal(true, entry.messageData.Text.Contains("Hotdog: tomorrow. About 40 a day; 0 here, 40 on board, 0 on the way"), "line in " + entry.messageData.Text);
        Equal(false, Regex.IsMatch(entry.messageData.Text, @"\{\w+\}"), "no open placeholders in " + entry.messageData.Text);
        Equal("Suggest an order", entry.ConfirmTextOverride.Text, "confirm");
        entry.OnConfirm();
        Equal($"read back {Site}: 7 {HotDog} at 150, capped 7", CommissaryDialog.Last, "suggested order");
        entry.OnSecondOption!();
        Equal("form " + Site, CommissaryDialog.Last, "choose myself");

        state.Commissary.WeekBoxes.Add(new CommissaryWeekBoxes { CommissaryId = Site, ItemName = HotDog, WeekStart = 15, Boxes = 20 });
        entry = CommissaryDialog.Supply(Site)!;
        Equal("foodtrucks:dialog_commissary_supply_limit", entry.messageData.Key, "limit message");
        Equal(null, entry.OnSecondOption, "one way on at the limit");
        entry.OnConfirm();
        Equal("form " + Site, CommissaryDialog.Last, "limit leads to the form");

        state = Fresh();
        state.Commissary.Stock[Site] = new List<CommissaryStockLine> { new() { ItemName = HotDog, Units = 5000, BatchId = 1 } };
        Equal(null, CommissaryDialog.Supply(Site), "well stocked goes straight to the form");
        Equal(0, CommissarySupplyPlan.Warnings(state).Count, "no to-do when stocked");

        state = Fresh();
        SaveGameManager.Current!.logisticsManagerPlans = new List<LogisticsManagerPlan>
        {
            null!, new() { targetAddress = new Address("w", 1), destinations = { null!, new() { deliveryTargetAddress = new Address(Site, -1), stockTargets = { null!, new ItemAmountTarget(HotDog, 100) } } } }
        };
        Equal(0, CommissarySupplyPlan.Warnings(state).Count, "a logistics plan keeps it stocked");
        SaveGameManager.Current.logisticsManagerPlans[1].targetAddress = new Address("", 0);
        Equal(1, CommissarySupplyPlan.Warnings(state).Count, "a plan without a warehouse brings nothing");

        state = Fresh();
        HireCrew.Known.Clear();
        Equal(0, CommissarySupplyPlan.Warnings(state).Count, "no crew, no to-do");
        Equal(1, CommissarySupplyPlan.For(state, Site)!.RunningOut.Count, "the phone still says it");

        Equal(true, CommissarySupplyPlan.OpenContact("v1"), "contact opened");
        Equal("foodtrucks-commissary-" + Site, InstanceBehavior<UIs>.Instance.fullMenu.contactsApp.Opened, "the vehicle's commissary");
        Equal(false, CommissarySupplyPlan.OpenContact("other"), "no space, no contact");
        FoodTrucks.Commissary.Uninstalled = true;
        Equal(0, CommissarySupplyPlan.Warnings(state).Count, "nothing after uninstall");
        if (Log.Errors.Count > 0) throw new Exception(string.Join("; ", Log.Errors));
        Console.WriteLine($"PASS: commissary supply ({checks} checks)");
    }

    static SaveState Fresh()
    {
        HireCrew.Known.Add("e1");
        var vehicle = new VehicleState { VehicleId = "v1", Crew = { "e1" }, Schedule = new HireSchedule() };
        foreach (DayOfWeek day in Enum.GetValues<DayOfWeek>())
            vehicle.Schedule.Stops.Add(new ScheduleStop { Day = day, SpotKey = "x", OpenAt = 660, CloseAt = 840 });
        for (var day = 8; day < 15; day++) SoldCounts.Record(vehicle, day, HotDog, 40);
        var state = new SaveState { Vehicles = { vehicle } };
        state.Commissary.Unlocked.Add(Site);
        state.Commissary.Spaces.Add(new CommissarySpace { VehicleId = "v1", Kind = "truck", CommissaryId = Site, SinceDay = 1 });
        FoodTrucksSession.CurrentState = state;
        SaveGameManager.Current = new GameInstance
        {
            VehicleInstances = { null!, new VehicleInstance { id = "v1", Cargo = { new CargoLine(Grill, 1, false), new CargoLine(HotDog, 40, false) } }, new VehicleInstance { id = "taxi" } }
        };
        CommissaryDialog.Last = "";
        return state;
    }
}

namespace BigAmbitions.Items
{
    class Item
    {
        public int boxSize;
        public float Wholesale, DefaultMarketPrice;
        public float GetWholesalePrice() => Wholesale;
    }

    static class ItemsGetter
    {
        public static readonly Dictionary<string, Item> Items = new();
        public static Item? GetByName(string name, bool suppressError) => Items.GetValueOrDefault(name);
    }
}

namespace Streets
{
    class Address
    {
        public string streetName;
        public int streetNumber;
        public Address(string street, int number) { streetName = street; streetNumber = number; }
        public bool IsUndefined() => streetName.Length == 0;
    }
}

namespace Entities
{
    class VehicleInstance
    {
        public string id = "";
        public string vehicleTypeName = "truck";
        public List<CargoLine> Cargo = new();
    }

    class ItemAmountTarget
    {
        public string itemName;
        public int targetAmount;
        public ItemAmountTarget(string item, int amount) { itemName = item; targetAmount = amount; }
    }

    class LogisticsManagerPlanDestination
    {
        public Address? deliveryTargetAddress;
        public List<ItemAmountTarget> stockTargets = new();
    }

    class LogisticsManagerPlan
    {
        public Address targetAddress = new("", 0);
        public List<LogisticsManagerPlanDestination> destinations = new();
    }

    class GameVariables { public float marketPriceMultiplier = 1f; }

    class GameInstance
    {
        public List<VehicleInstance> VehicleInstances = new();
        public List<LogisticsManagerPlan>? logisticsManagerPlans;
        public GameVariables gameVariables = new();
    }

    class Contact { public string id = ""; }
}

namespace Helpers
{
    static class SaveGameManager { public static GameInstance? Current; }
}

namespace Localizor
{
    class Text
    {
        public string Key = "", Value = "";
        public override string ToString() => Value;
    }

    static class LocalizorManager
    {
        static Dictionary<string, string> texts = new();
        public static void Load(string path)
        {
            texts = Newtonsoft.Json.Linq.JObject.Parse(File.ReadAllText(path)).Descendants().OfType<Newtonsoft.Json.Linq.JProperty>()
                .Where(p => p.Value.Type == Newtonsoft.Json.Linq.JTokenType.String).GroupBy(p => p.Name).ToDictionary(g => g.Key, g => (string)g.First().Value!);
            texts["ba:itemname_hotdog"] = "Hotdog";
        }
        public static string GetLocalization(string key, object? data) => texts[key];
        public static UI.Message Localize(string key, object? data)
        {
            var text = texts[key];
            foreach (var p in data?.GetType().GetProperties() ?? Array.Empty<System.Reflection.PropertyInfo>()) text = text.Replace("{" + p.Name + "}", p.GetValue(data)?.ToString());
            return new UI.Message { Key = key, Text = text };
        }
        public static string Fill(string key, Dictionary<string, string>? data) => (data ?? new()).Aggregate(texts[key], (t, p) => t.Replace("{" + p.Key + "}", p.Value));
    }
}

namespace UI
{
    class Message { public string Key = "", Text = ""; }

    class InstanceBehavior<T> where T : new() { public static T Instance = new(); }

    enum AppName { Contacts }

    class ContactsApp
    {
        public string? Opened;
        public void OpenAppWithContact(Contact contact) => Opened = contact.id;
    }

    class FullMenu
    {
        public readonly ContactsApp contactsApp = new();
        public void ShowApp(AppName app) { }
    }

    class UIs { public readonly FullMenu fullMenu = new(); }
}

namespace UI.Smartphone.Apps.Contacts
{
    class TextMessage { public TextMessage(string key, Dictionary<string, string> data, bool read) { } }
}

namespace FoodTrucks
{
    class DialogEntry
    {
        public enum TemplateType { Text }
        public UI.Message messageData = null!, ConfirmTextOverride = null!;
        public TemplateType Template;
        public Func<DialogEntry?> OnConfirm = null!;
        public Func<DialogEntry?>? OnSecondOption;
        public string? SecondOptionTextOverride;
        public Action? OnCancel;
        public object? onCancelMessage;
    }

    class RulesStub { public CommissaryRules? Commissary; }

    static class DemandData
    {
        public static DemandTables? Tables;
        public static CommissaryTables? Commissaries;
        public static RulesStub? Rules;
    }

    static class FoodTrucksSession { public static SaveState? CurrentState; }
    static class FoodTrucksMod { public static string? KindOf(string? type) => type; }
    static class CargoLimit { public static IEnumerable<CargoLine> Lines(VehicleInstance vehicle) => vehicle.Cargo; }

    static class HireCrew
    {
        public static readonly HashSet<string> Known = new();
        public static object? Find(string id) => Known.Contains(id) ? id : null;
        public static long Now() => 14 * 1440 + 600;
    }

    static class CityPitches { public static string Weekday(int day) => FoodTrucks.Core.Common.GameDays.Weekday(day).ToString(); }

    static class Log
    {
        public static readonly List<string> Errors = new();
        public static void Info(string text) { }
        public static void Error(string text) => Errors.Add(text);
    }

    static class Notices
    {
        public static string Text(string key, Dictionary<string, string>? data) => Localizor.LocalizorManager.Fill(key, data);
        public static string Counted(long n, string key) => Text(n == 1 ? key + "_one" : key, new() { ["n"] = n.ToString() });
        public static void Send(Contact contact, UI.Smartphone.Apps.Contacts.TextMessage message) { }
    }

    static partial class LogisticsCommissary
    {
        static readonly bool ready = true;
        static string? IdOf(Address? address) => address?.streetNumber < 0 ? address.streetName : null;
    }

    static partial class Commissary
    {
        public static bool Uninstalled;
        public static bool LimitsLifted => false;
        public static Contact ContactFor(string site) => new() { id = "foodtrucks-commissary-" + site };
        public static CommissaryQuote? QuoteFor(string site, IEnumerable<CommissaryOrderRequest> requests) => CommissaryOrdering.Quote(DemandData.Rules!.Commissary!, requests);
    }

    static partial class CommissaryDialog
    {
        public static string Last = "";
        static class Current { public static readonly Contact contact = new(); }
        static Func<DialogEntry?> Guard(Func<DialogEntry?> step) => step;
        static DialogEntry? Refusal(CommissarySite? site) => site == null ? throw new Exception("unknown site") : null;
        static void HangUp() { }
        static object HangUpMessage() => new();
        static Dictionary<string, string> ToDictionary(object data) => new();
        static DialogEntry? Form(string site) { Last = "form " + site; return null; }
        static DialogEntry? ReadBack(string site, CommissaryQuote quote)
        {
            Last = $"read back {site}: " + string.Join(", ", quote.Lines.Select(l => $"{l.Boxes} {l.ItemName} at {l.UnitPriceCents}, capped {l.CappedBoxes}"));
            return null;
        }
    }
}
