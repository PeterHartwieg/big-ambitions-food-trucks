using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Commissary;
using FoodTrucks.Core.Common;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using FoodTrucks.Core.Selling;
using FoodTrucks.Core.Tests.Demand;
using Xunit;

namespace FoodTrucks.Core.Tests.Commissary;

public class SupplyForecastTests
{
    private const string Site = "hells-kitchen";
    private const string Other = "murray-hill";
    private const string HotDog = "ba:itemname_hotdog";
    private const string Fries = "ba:itemname_fries";
    private const int Today = 15;
    private const int Box = 20;
    private const int Noon = 720;

    private static readonly CommissaryRules Rules = new(foodBoxesPerWeek: 20);

    private static CommissaryState State(params string[] vehicles)
    {
        var state = new CommissaryState { Unlocked = { Site, Other } };
        foreach (var id in vehicles) state.Spaces.Add(new CommissarySpace { VehicleId = id, Kind = "truck", CommissaryId = Site, SinceDay = 1 });
        return state;
    }

    private static void Stock(CommissaryState state, string item, int units, string site = Site)
    {
        if (!state.Stock.TryGetValue(site, out var lines)) state.Stock[site] = lines = new List<CommissaryStockLine>();
        lines.Add(new CommissaryStockLine { ItemName = item, Units = units, BatchId = state.NextBatchId++ });
    }

    private static HireSchedule Route(params DayOfWeek[] days) => new()
    {
        Stops = days.Select(d => new ScheduleStop { Day = d, SpotKey = "office", X = 100, Z = 100, OpenAt = 660, CloseAt = 840 }).ToList()
    };

    private static HireSchedule EveryDay => Route(WeekPlan.Days.ToArray());

    private static SupplyVehicle Vehicle(string id, HireSchedule? route, int onBoard, params (int Day, int Units)[] sold) =>
        Vehicle(id, route, new Dictionary<string, int> { [HotDog] = onBoard }, sold.Select(s => (s.Day, HotDog, s.Units)).ToArray());

    private static SupplyVehicle Vehicle(string id, HireSchedule? route, Dictionary<string, int> onBoard, params (int Day, string Item, int Units)[] sold)
    {
        var state = new VehicleState { VehicleId = id, VehicleType = "truck", Schedule = route };
        foreach (var (day, item, units) in sold) SoldCounts.Record(state, day, item, units);
        return new SupplyVehicle(state, onBoard, new[] { HotDog, Fries }, crew: 1);
    }

    private static (int, int)[] Week(int units) => Enumerable.Range(Today - 7, 7).Select(d => (d, units)).ToArray();

    private static SupplyForecast For(CommissaryState state, params SupplyVehicle[] vehicles) => For(state, null, vehicles);

    private static SupplyForecast For(CommissaryState state, string[]? logistics, params SupplyVehicle[] vehicles) =>
        SupplyForecast.For(state, Rules, Site, vehicles, Today, Noon, _ => Box, logistics);

    [Fact]
    public void StockOnBoardAndAtTheCommissaryLastsTheDaysItCovers()
    {
        var state = State("a");
        Stock(state, HotDog, 90);
        Stock(state, HotDog, 500, Other);

        var food = Assert.Single(For(state, Vehicle("a", EveryDay, 40, Week(30))).Foods);

        Assert.Equal((HotDog, 30.0, 90, 40, 0), (food.ItemName, food.PerDay, food.InStock, food.OnBoard, food.OnTheWay));
        Assert.Equal(Today + 4, food.RunsOutDay);
        Assert.Equal(Today + 4, food.NextShortDay);
    }

    [Fact]
    public void NothingIsForecastWithoutSalesEquipmentOrASpaceHere()
    {
        var state = State("a", "b");
        var bare = new SupplyVehicle(Vehicle("b", EveryDay, 0, Week(30)).State, new Dictionary<string, int>(), Array.Empty<string>(), 1);
        var forecast = For(state, Vehicle("a", EveryDay, 0), bare, Vehicle("elsewhere", EveryDay, 0, Week(30)));
        Assert.Empty(forecast.Foods);
        Assert.Empty(forecast.Suggested);
        Assert.Empty(forecast.Warnings());
    }

    [Fact]
    public void ClosedDaysUseNothingAndDoNotThinOutTheDailyFigure()
    {
        var open = new[] { GameDays.Weekday(Today + 1), GameDays.Weekday(Today + 5) };
        var state = State("a");
        Stock(state, HotDog, 50);

        var food = Assert.Single(For(state, Vehicle("a", Route(open), 0, (Today - 6, 50), (Today - 2, 50))).Foods);

        Assert.Equal(50, food.PerDay);
        Assert.Equal(Today + 5, food.RunsOutDay);
    }

    [Fact]
    public void WithoutARouteTheDailyFigureCountsEveryDaySinceTheFirstSale()
    {
        var food = Assert.Single(For(State("a"), Vehicle("a", null, 0, (Today - 4, 60), (Today - 1, 20))).Foods);
        Assert.Equal(20, food.PerDay);
    }

    [Fact]
    public void AFoodAddedLaterCountsFromItsFirstSaleOnly()
    {
        var sold = Enumerable.Range(Today - 7, 7).Select(d => (d, Fries, 10)).Append((Today - 1, HotDog, 40)).ToArray();
        var foods = For(State("a"), Vehicle("a", EveryDay, new Dictionary<string, int>(), sold)).Foods;
        Assert.Equal(40, foods.Single(f => f.ItemName == HotDog).PerDay);
        Assert.Equal(10, foods.Single(f => f.ItemName == Fries).PerDay);
    }

    [Fact]
    public void OneVehiclesStockDoesNotFeedAnother()
    {
        var state = State("a", "b");
        var forecast = For(state, Vehicle("a", EveryDay, 1000, Week(10)), Vehicle("b", EveryDay, 0, Week(10)));
        Assert.Equal(Today, Assert.Single(forecast.Foods).RunsOutDay);
        Assert.Equal(new VehicleWarning(VehicleWarningKind.SupplyRunningOut, "b", HotDog), Assert.Single(forecast.Warnings()));
    }

    [Fact]
    public void TheWarningHoldsThroughTodaysSales()
    {
        var states = new List<bool>();
        for (var sold = 0; sold <= 50; sold += 5)
        {
            var state = State("a");
            Stock(state, HotDog, 20);
            var truck = Vehicle("a", EveryDay, 50 - sold, Week(40).Append((Today, sold)).ToArray());
            states.Add(For(state, truck).Warnings().Count == 1);
        }
        Assert.All(states, Assert.True);

        states.Clear();
        for (var sold = 0; sold <= 60; sold += 5)
        {
            var state = State("a");
            Stock(state, HotDog, 25);
            states.Add(For(state, Vehicle("a", EveryDay, 60 - sold, Week(40).Append((Today, sold)).ToArray())).Warnings().Count == 1);
        }
        Assert.Equal(states.OrderBy(s => s), states);
        Assert.False(states[0]);
        Assert.True(states[^1]);
    }

    [Fact]
    public void OnlyCrewsOnARouteGetTheWarningAndAnOrderClearsIt()
    {
        var state = State("a");
        var truck = Vehicle("a", EveryDay, 40, Week(40));
        var byHand = new SupplyVehicle(truck.State, truck.OnBoard, truck.Foods, crew: 0);
        Assert.Empty(For(state, byHand).Warnings());
        Assert.Empty(For(state, Vehicle("a", null, 40, Week(40))).Warnings());
        Assert.Single(For(state, truck).Warnings());

        state.Orders.Add(new CommissaryOrder { Id = 1, CommissaryId = Site, ItemName = HotDog, Units = 40, OrderedDay = Today, DeliverDay = Today + 1, CappedBoxes = 2 });
        var after = For(state, truck);
        Assert.Empty(after.Warnings());
        Assert.Equal(40, Assert.Single(after.Foods).OnTheWay);
        Assert.Equal(Today + 2, Assert.Single(after.Foods).RunsOutDay);
    }

    [Fact]
    public void AShortageOnlyTodayAsksForNoOrder()
    {
        var state = State("a");
        state.Orders.Add(new CommissaryOrder { Id = 1, CommissaryId = Site, ItemName = HotDog, Units = 1000, OrderedDay = Today, DeliverDay = Today + 1 });
        var forecast = For(state, Vehicle("a", EveryDay, 0, Week(40)));
        Assert.Equal((Today, (int?)null), (Assert.Single(forecast.Foods).RunsOutDay!.Value, Assert.Single(forecast.Foods).NextShortDay));
        Assert.Empty(forecast.RunningOut);
        Assert.Empty(forecast.Warnings());
        Assert.Empty(forecast.Suggested);
    }

    [Fact]
    public void StandingOrdersCountUntilTheWeeklyLimitCutsThem()
    {
        var state = State("a", "z");
        state.Spaces[1].CommissaryId = Other;
        state.StandingOrders.Add(Daily(1, Other, 2));
        state.StandingOrders.Add(Daily(2, Site, 2));
        Assert.Equal(15, CommissarySupply.WeekStart(Today));

        var forecast = For(state, Vehicle("a", EveryDay, 40, Week(40)));

        Assert.Equal((5 * 2 + 2) * Box, Assert.Single(forecast.Foods).OnTheWay);
        Assert.Equal(Today + 6, Assert.Single(forecast.Foods).RunsOutDay);
        Assert.Empty(forecast.Suggested);
    }

    private static CommissaryStandingOrder Daily(long id, string site, int boxes) => new()
    {
        Id = id, CommissaryId = site, Repeat = CommissaryRepeat.Daily, CreatedDay = Today - 1, NextDay = Today + 1,
        Lines = { new CommissaryStandingLine { ItemName = HotDog, Boxes = boxes } }
    };

    [Fact]
    public void TheSuggestionCoversTheWeekAndCanBePlaced()
    {
        var state = State("a");
        var forecast = For(state, Vehicle("a", EveryDay, 20, Week(20)));
        Assert.Equal((HotDog, 7), Assert.Single(forecast.Suggested));

        var quote = CommissaryOrdering.Quote(Rules, forecast.Suggested.Select(s => new CommissaryOrderRequest(s.ItemName, Box, 100, s.Boxes)));
        CommissaryOrdering.Place(state, Rules, Site, quote, (Today, 600));
        var after = For(state, Vehicle("a", EveryDay, 20, Week(20)));
        Assert.Empty(after.RunningOut);
        Assert.Empty(after.Suggested);
    }

    [Fact]
    public void AFullOrderGoesToTheSoonestShortagesFirst()
    {
        var state = State("a");
        Stock(state, Fries, 100);
        var sold = Enumerable.Range(Today - 7, 7).SelectMany(d => new[] { (d, HotDog, 40), (d, Fries, 40) }).ToArray();
        var forecast = For(state, Vehicle("a", EveryDay, new Dictionary<string, int>(), sold));

        Assert.Equal(new[] { HotDog, Fries }, forecast.RunningOut.Select(f => f.ItemName));
        Assert.Equal(CommissaryOrdering.MaxBoxesPerOrder, forecast.Suggested.Sum(s => s.Boxes));
        Assert.True(forecast.Suggested.Single(s => s.ItemName == HotDog).Boxes > forecast.Suggested.Single(s => s.ItemName == Fries).Boxes);
    }

    [Theory]
    [InlineData(18, 2)]
    [InlineData(20, 0)]
    public void TheSuggestionStaysInsideTheWeeklyLimit(int used, int expected)
    {
        var state = State("a");
        state.WeekBoxes.Add(new CommissaryWeekBoxes { CommissaryId = Other, ItemName = HotDog, WeekStart = Today, Boxes = used });
        var truck = Vehicle("a", EveryDay, 0, Week(40));
        Assert.Equal(expected, For(state, truck).Suggested.Sum(s => s.Boxes));
        Assert.Single(For(state, truck).RunningOut);
        Assert.Equal(10, SupplyForecast.For(state, Rules, Site, new[] { truck }, Today, Noon, _ => Box, unlimited: true).Suggested.Sum(s => s.Boxes));
    }

    [Fact]
    public void AFoodOnALogisticsPlanOrNotSoldByPhoneIsNotSuggested()
    {
        var truck = Vehicle("a", EveryDay, 0, Week(40));
        var planned = For(State("a"), new[] { HotDog }, truck);
        Assert.True(Assert.Single(planned.Foods).ByLogistics);
        Assert.Empty(planned.RunningOut);
        Assert.Empty(planned.Warnings());
        Assert.Empty(planned.Suggested);

        var unsold = SupplyForecast.For(State("a"), Rules, Site, new[] { truck }, Today, Noon, _ => null);
        Assert.Single(unsold.RunningOut);
        Assert.Empty(unsold.Suggested);
    }

    private static HireSchedule Late(params DayOfWeek[] days)
    {
        var route = Route(days);
        foreach (var stop in route.Stops) (stop.OpenAt, stop.CloseAt) = (1080, 1620);
        return route;
    }

    private static SupplyFood LateFood(int today, int minute, int stock, HireSchedule route, params (int Day, int Units)[] sold)
    {
        var state = State("a");
        if (stock > 0) Stock(state, HotDog, stock);
        return Assert.Single(SupplyForecast.For(state, Rules, Site, new[] { Vehicle("a", route, 0, sold) }, today, minute, _ => Box).Foods);
    }

    [Fact]
    public void ALateShiftCountsOnceAndNeedsItsStockOnTheDayItStarts()
    {
        const int friday = 19;
        Assert.Equal(DayOfWeek.Friday, GameDays.Weekday(friday));
        var state = State("a");
        Stock(state, HotDog, 60);
        var truck = Vehicle("a", Late(DayOfWeek.Friday), 0, (friday - 7, 60), (friday - 6, 60));

        var forecast = SupplyForecast.For(state, Rules, Site, new[] { truck }, friday - 1, Noon, _ => Box);

        var food = Assert.Single(forecast.Foods);
        Assert.Equal((120.0, (int?)friday), (food.PerDay, food.RunsOutDay));
        Assert.Single(forecast.Warnings());
        Assert.Equal((HotDog, 3), Assert.Single(forecast.Suggested));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(1)]
    [InlineData(2)]
    [InlineData(3)]
    [InlineData(4)]
    [InlineData(5)]
    [InlineData(6)]
    public void NeighbouringLateShiftsKeepTheirFigureOnEveryDayOfTheWeek(int offset)
    {
        const int friday = 19;
        var today = friday + offset;
        var sold = new[] { (friday - 7, 60), (friday - 6, 120), (friday - 5, 60), (friday, 60), (friday + 1, 120), (friday + 2, 60) }
            .Where(s => s.Item1 >= today - 7 && s.Item1 < today).ToArray();
        Assert.Equal(120, LateFood(today, Noon, 0, Late(DayOfWeek.Friday, DayOfWeek.Saturday), sold).PerDay);
    }

    [Fact]
    public void TheFirstLateShiftIncludesItsSalesAfterMidnight()
    {
        Assert.Equal(120, LateFood(20, Noon, 0, Late(DayOfWeek.Friday), (19, 60), (20, 60)).PerDay);
    }

    [Fact]
    public void LastNightsSalesDoNotUseUpTonightsNeed()
    {
        var route = Late(DayOfWeek.Friday, DayOfWeek.Saturday);
        var past = new[] { (13, 120), (14, 60), (19, 60) };
        Assert.Equal(26, LateFood(20, Noon, 120, route, past.Append((20, 40)).ToArray()).RunsOutDay);
        Assert.Equal(20, LateFood(20, Noon, 119, route, past.Append((20, 40)).ToArray()).RunsOutDay);
        Assert.Equal(20, LateFood(20, 60, 120, route, past.Append((20, 10)).ToArray()).RunsOutDay);
    }

    [Fact]
    public void ADroppedFoodDisappearsAfterTwoSellingDays()
    {
        var route = EveryDay;
        SupplyForecast After(int days, CommissaryState state, int onBoard = 0)
        {
            var sold = Enumerable.Range(Today - 7, 7).Select(d => (d, d < Today - days ? HotDog : Fries, 40)).ToArray();
            return For(state, Vehicle("a", route, new Dictionary<string, int> { [HotDog] = onBoard, [Fries] = 1000 }, sold));
        }

        Assert.Single(After(1, State("a")).Warnings());
        var dropped = After(2, State("a"));
        Assert.Equal(Fries, Assert.Single(dropped.Foods).ItemName);
        Assert.Empty(dropped.Warnings());
        Assert.Empty(dropped.Suggested);

        Assert.Contains(After(2, State("a"), onBoard: 1).Foods, f => f.ItemName == HotDog);
        var stocked = State("a");
        Stock(stocked, HotDog, 5);
        Assert.Contains(After(2, stocked).Foods, f => f.ItemName == HotDog);
        var ordered = State("a");
        ordered.StandingOrders.Add(Daily(1, Site, 1));
        Assert.Contains(After(2, ordered).Foods, f => f.ItemName == HotDog);
    }

    [Fact]
    public void AVehicleIsReadFromItsFittedPieces()
    {
        var state = new VehicleState { VehicleId = "a", Schedule = EveryDay };
        var cargo = new[] { new CargoLine("ba:itemname_hotdoggrill", 1, false), new CargoLine(HotDog, 12, false), new CargoLine(Fries, 5, false) };
        var vehicle = SupplyVehicle.Of(ShippedData.Tables, state, "truck", cargo, 1);
        Assert.Equal(12, vehicle.OnBoard[HotDog]);
        Assert.Contains(HotDog, vehicle.Foods);
        Assert.DoesNotContain(Fries, vehicle.Foods);
        Assert.True(vehicle.CrewRoute);
        Assert.Empty(SupplyVehicle.Of(ShippedData.Tables, state, null, cargo, 1).Foods);
    }

    [Fact]
    public void AForecastChangesNothingInTheSave()
    {
        var state = State("a");
        Stock(state, HotDog, 30);
        state.StandingOrders.Add(Daily(1, Site, 2));
        var truck = Vehicle("a", EveryDay, 10, Week(40));
        var save = new SaveState { Commissary = state, Vehicles = { truck.State } };
        var before = Newtonsoft.Json.JsonConvert.SerializeObject(save);
        For(state, truck);
        Assert.Equal(before, Newtonsoft.Json.JsonConvert.SerializeObject(save));
    }
}
