using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using FoodTrucks.Core.Selling;
using FoodTrucks.Core.Tests.Demand;
using Newtonsoft.Json.Linq;
using Xunit;

namespace FoodTrucks.Core.Tests.Saves;

public class StopVisitsTests
{
    private const int NightEnds = 300;
    private const int Keep = 14;

    private static long At(int day, int minute) => (day - 1) * 1440L + minute;

    private static VehicleState OnRoute(DayOfWeek day, int open, int close) => new()
    {
        VehicleId = "truck", IsOpen = true, OpenPitch = "10:20", HireStop = 0,
        Schedule = new HireSchedule { Stops = { new ScheduleStop { Day = day, SpotKey = "10:20", OpenAt = open, CloseAt = close } } }
    };

    [Theory]
    [InlineData(DayOfWeek.Monday, 1, 600, 1)]
    [InlineData(DayOfWeek.Monday, 1, 240, 1)]
    [InlineData(DayOfWeek.Friday, 6, 60, 5)]
    [InlineData(DayOfWeek.Sunday, 8, 100, 7)]
    public void ACrewsVisitIsFiledUnderItsStopsWeekday(DayOfWeek stop, int day, int minute, int expected) =>
        Assert.Equal(expected, StopVisits.Place(OnRoute(stop, 0, 1620), At(day, minute), NightEnds)!.Value.Day);

    [Theory]
    [InlineData(2, 299, 1)]
    [InlineData(2, 300, 2)]
    public void ThePlayersNightBelongsToTheDayBefore(int day, int minute, int expected)
    {
        var place = StopVisits.Place(new VehicleState { OpenPitch = "0:0" }, At(day, minute), NightEnds)!.Value;
        Assert.Equal((expected, "0:0"), (place.Day, place.SpotKey));
    }

    [Fact]
    public void NoVisitWithoutAPitchOrBeforeTheFirstDay()
    {
        Assert.Null(StopVisits.Place(new VehicleState(), At(3, 600), NightEnds));
        Assert.Null(StopVisits.Place(new VehicleState { OpenPitch = "0:0" }, At(1, 10), NightEnds));
        Assert.Null(StopVisits.Place(new VehicleState { OpenPitch = "0:0" }, -5, NightEnds));
    }

    [Fact]
    public void OneRecordPerDayAndSpotCollectsTimeAndSales()
    {
        var vehicle = new VehicleState();
        var at = new VisitPlace(3, "a");
        StopVisits.Open(vehicle, at, At(3, 600), 30, staffed: true, Keep);
        StopVisits.Open(vehicle, at, At(3, 600), 5, staffed: false, Keep);
        StopVisits.Open(vehicle, at, At(3, 600), 0, staffed: true, Keep);
        StopVisits.Served(vehicle, at, 2, 900);
        StopVisits.Served(vehicle, at, 1, 500);
        StopVisits.Served(vehicle, at, 0, 500);
        StopVisits.Open(vehicle, new VisitPlace(3, "b"), At(3, 600), 10, staffed: true, Keep);
        Assert.Equal(2, vehicle.StopVisits.Count);
        var visit = vehicle.StopVisits[0];
        Assert.Equal((30, 5, 2, 3, 1_400L), (visit.Minutes, visit.UnstaffedMinutes, visit.Customers, visit.Units, visit.SalesCents));
    }

    [Fact]
    public void OldVisitsAreDroppedAsNewOnesOpen()
    {
        var vehicle = new VehicleState();
        for (var day = 1; day <= 20; day++) StopVisits.Open(vehicle, new VisitPlace(day, "a"), At(day, 600), 60, staffed: true, Keep);
        Assert.Equal(Enumerable.Range(7, 14), vehicle.StopVisits.Select(v => v.Day));
    }

    [Fact]
    public void TheSimulatorsWalkAwaysAreCountedByReason()
    {
        var simulator = new SalesSimulator(ShippedData.Tables, ShippedData.Rules.Queue);
        var service = SalesSimulator.Open(5);
        var input = new SalesInput { Menu = new[] { "ba:itemname_hotdog" }, Stock = new Dictionary<string, int> { ["ba:itemname_hotdog"] = 500 },
            CustomersPerHour = 200, Servers = 1, QueueLimit = 6 };
        var result = simulator.Advance(service, input, 180);
        var vehicle = new VehicleState();
        StopVisits.Left(vehicle, new VisitPlace(1, "a"), result);
        var visit = Assert.Single(vehicle.StopVisits);
        Assert.True(visit.GaveUp > 0 && visit.QueueFull > 0);
        Assert.Equal((result.Count(CustomerExit.GaveUp), result.Count(CustomerExit.QueueFull), 0), (visit.GaveUp, visit.QueueFull, visit.NothingLeft));

        var quiet = new VehicleState();
        StopVisits.Left(quiet, new VisitPlace(1, "a"), SalesSimulator.Close(service));
        Assert.Empty(quiet.StopVisits);
    }

    [Fact]
    public void SellingOutCountsTheTimeLeftAtTheStopUntilItReopens()
    {
        var vehicle = OnRoute(DayOfWeek.Monday, 600, 900);
        var at = StopVisits.Place(vehicle, At(1, 700), NightEnds)!.Value;
        StopVisits.SoldOut(vehicle, at, At(1, 700));
        var visit = Assert.Single(vehicle.StopVisits);
        Assert.Equal((At(1, 700), 200), (visit.SoldOutAt!.Value, visit.MinutesSoldOut));
        StopVisits.Open(vehicle, at, At(1, 700), 150, staffed: true, Keep);
        Assert.Equal(50, visit.MinutesSoldOut);
        StopVisits.Open(vehicle, at, At(1, 850), 100, staffed: true, Keep);
        Assert.Equal(0, visit.MinutesSoldOut);
    }

    private static VehicleState TwoShifts()
    {
        var vehicle = OnRoute(DayOfWeek.Monday, 600, 720);
        vehicle.Schedule!.Stops.Add(new ScheduleStop { Day = DayOfWeek.Monday, SpotKey = "10:20", OpenAt = 960, CloseAt = 1020 });
        return vehicle;
    }

    private static VehicleState Reloaded(VehicleState vehicle)
    {
        var loaded = new SaveCodec().Load(new SaveCodec().Serialize(new SaveState { Vehicles = { vehicle } }));
        Assert.Equal(LoadStatus.Loaded, loaded.Status);
        return loaded.State!.Vehicles.Single();
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public void ALaterShiftAtTheSamePitchKeepsTheEarlierSellout(bool reload)
    {
        var vehicle = TwoShifts();
        var at = new VisitPlace(1, "10:20");
        StopVisits.Open(vehicle, at, At(1, 600), 60, staffed: true, Keep);
        StopVisits.SoldOut(vehicle, at, At(1, 660));
        if (reload) vehicle = Reloaded(vehicle);
        vehicle.HireStop = 1;
        StopVisits.Open(vehicle, at, At(1, 960), 40, staffed: true, Keep);
        Assert.Equal(60, vehicle.StopVisits.Single().MinutesSoldOut);
        StopVisits.SoldOut(vehicle, at, At(1, 1000));
        Assert.Equal(80, vehicle.StopVisits.Single().MinutesSoldOut);
        if (reload) vehicle = Reloaded(vehicle);
        StopVisits.Open(vehicle, at, At(1, 1005), 30, staffed: true, Keep);
        Assert.Equal(65, vehicle.StopVisits.Single().MinutesSoldOut);
    }

    [Fact]
    public void SellingOutAgainInOneShiftCountsEveryMissedMinuteOnce()
    {
        var vehicle = TwoShifts();
        var at = new VisitPlace(1, "10:20");
        StopVisits.SoldOut(vehicle, at, At(1, 660));
        StopVisits.SoldOut(vehicle, at, At(1, 665));
        Assert.Equal(60, vehicle.StopVisits.Single().MinutesSoldOut);
        StopVisits.Open(vehicle, at, At(1, 690), 10, staffed: true, Keep);
        StopVisits.SoldOut(vehicle, at, At(1, 700));
        Assert.Equal(50, vehicle.StopVisits.Single().MinutesSoldOut);
    }

    [Fact]
    public void SellingOutPastMidnightUsesTheStopsOwnDay()
    {
        var vehicle = OnRoute(DayOfWeek.Friday, 1200, 1620);
        var at = StopVisits.Place(vehicle, At(6, 60), NightEnds)!.Value;
        StopVisits.SoldOut(vehicle, at, At(6, 60));
        Assert.Equal(120, vehicle.StopVisits.Single().MinutesSoldOut);
    }

    [Fact]
    public void ThePlayerSellingOutHasNoClosingTimeToMiss()
    {
        var vehicle = new VehicleState { OpenPitch = "a" };
        StopVisits.SoldOut(vehicle, new VisitPlace(1, "a"), At(1, 700));
        Assert.Equal((At(1, 700), 0), (vehicle.StopVisits.Single().SoldOutAt!.Value, vehicle.StopVisits.Single().MinutesSoldOut));
    }

    [Fact]
    public void TotalsStopAtTheirLimit()
    {
        var vehicle = new VehicleState { StopVisits = { new StopVisit { Day = 1, SpotKey = "a", Minutes = int.MaxValue, Customers = int.MaxValue, SalesCents = long.MaxValue } } };
        StopVisits.Open(vehicle, new VisitPlace(1, "a"), At(1, 600), 5, staffed: true, Keep);
        StopVisits.Served(vehicle, new VisitPlace(1, "a"), 1, 500);
        var visit = vehicle.StopVisits.Single();
        Assert.Equal((int.MaxValue, int.MaxValue, long.MaxValue), (visit.Minutes, visit.Customers, visit.SalesCents));
    }

    [Fact]
    public void ResultsSurviveASaveAndSkipEmptyCounters()
    {
        var state = new SaveState();
        var vehicle = StreetSales.GetOrAdd(state, "truck");
        StopVisits.Open(vehicle, new VisitPlace(3, "a"), At(3, 600), 60, staffed: true, Keep);
        StopVisits.Served(vehicle, new VisitPlace(3, "a"), 1, 500);
        var json = new SaveCodec().Serialize(state);
        var saved = (JObject)JObject.Parse(json)["vehicles"]![0]!["stopVisits"]![0]!;
        Assert.Equal(new[] { "customers", "day", "minutes", "salesCents", "spotKey", "units" }, saved.Properties().Select(p => p.Name).OrderBy(n => n, StringComparer.Ordinal));
        var loaded = new SaveCodec().Load(json);
        Assert.Equal(LoadStatus.Loaded, loaded.Status);
        Assert.Equal(json, new SaveCodec().Serialize(loaded.State!));
    }

    [Fact]
    public void ASaveFromBeforeStopResultsLoadsWithNone()
    {
        var document = JObject.Parse(new SaveCodec().Serialize(new SaveState { Vehicles = { new VehicleState { VehicleId = "truck" } } }));
        ((JObject)document["vehicles"]![0]!).Remove("stopVisits");
        var loaded = new SaveCodec().Load(document.ToString());
        Assert.Equal(LoadStatus.Loaded, loaded.Status);
        Assert.Empty(loaded.State!.Vehicles.Single().StopVisits);
        Assert.Empty(loaded.Notes);
    }

    [Fact]
    public void UnusableResultsAreDroppedWithoutLosingTheSave()
    {
        var document = JObject.Parse(new SaveCodec().Serialize(new SaveState { Vehicles = { new VehicleState { VehicleId = "truck", LifetimeSales = 7 } } }));
        document["vehicles"]![0]!["stopVisits"] = JArray.Parse(
            "[null,{\"day\":0,\"spotKey\":\"a\"},{\"day\":2,\"spotKey\":\"\"},{\"day\":2,\"spotKey\":\"a\",\"minutes\":-1}," +
            "{\"day\":2,\"spotKey\":\"a\",\"customers\":4,\"later\":true},{\"day\":2,\"spotKey\":\"a\",\"customers\":9}]");
        var loaded = new SaveCodec().Load(document.ToString());
        Assert.Equal(LoadStatus.Loaded, loaded.Status);
        var vehicle = loaded.State!.Vehicles.Single();
        Assert.Equal(7, vehicle.LifetimeSales);
        Assert.Equal(4, Assert.Single(vehicle.StopVisits).Customers);
        Assert.True((bool)vehicle.StopVisits.Single().ExtensionData["later"]!);
        Assert.Contains("5 unusable stop results", Assert.Single(loaded.Notes));

        document["vehicles"]![0]!["stopVisits"] = JValue.CreateNull();
        Assert.Empty(new SaveCodec().Load(document.ToString()).State!.Vehicles.Single().StopVisits);
    }

    [Fact]
    public void SellingACartForgetsItsResults()
    {
        var state = new SaveState { Vehicles = { new VehicleState { VehicleId = "cart", StopVisits = { new StopVisit { Day = 1, SpotKey = "a" } } } } };
        CartSales.Close(state, "cart", 100);
        Assert.Empty(state.Vehicles.Single().StopVisits);
    }
}
