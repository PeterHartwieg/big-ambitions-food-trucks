using System;
using System.Linq;
using FoodTrucks.Core.Demand;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Rules;
using FoodTrucks.Core.Saves;
using FoodTrucks.Core.Tests.Demand;
using Newtonsoft.Json.Linq;
using Xunit;

namespace FoodTrucks.Core.Tests.Fleet;

public class StopReportTests
{
    private static readonly StopResultRules Rules = new();

    private static StopVisit Visit(int day, string spot, int minutes = 120, int customers = 40, long cents = 20_000) =>
        new() { Day = day, SpotKey = spot, Minutes = minutes, Customers = customers, Units = customers, SalesCents = cents };

    private static VehicleState Truck(params StopVisit[] visits) => new() { VehicleId = "truck", VehicleType = "truck", StopVisits = visits.ToList() };

    private static StopAdvice AdviceFor(StopVisit visit, params StopVisit[] others) =>
        StopReport.All(Rules, Truck(others.Prepend(visit).ToArray()), 14).Single(r => r.SpotKey == visit.SpotKey).Advice;

    [Fact]
    public void ShippedRulesMatchTheDefaults()
    {
        var shipped = ShippedData.Rules.StopResults;
        Assert.Equal((Rules.KeepDays, Rules.MinMinutes, Rules.LostShare, Rules.UnstaffedShare, Rules.SoldOutMinutes, Rules.QuietShare),
            (shipped.KeepDays, shipped.MinMinutes, shipped.LostShare, shipped.UnstaffedShare, shipped.SoldOutMinutes, shipped.QuietShare));
    }

    [Theory]
    [InlineData("keepDays", 3)]
    [InlineData("lostShare", 0)]
    [InlineData("quietShare", 2)]
    [InlineData("typo", 1)]
    public void BadRulesAreRefusedByName(string key, double value)
    {
        var root = JObject.Parse(ShippedData.RulesJson);
        root["stopResults"]![key] = value;
        Assert.Contains("stopResults." + key, Assert.Throws<DemandDataException>(() => RuleTables.Parse(root.ToString())).Message);
    }

    [Fact]
    public void TheSameWeekdayAndSpotAddUpOverBothWeeks()
    {
        var truck = Truck(Visit(1, "a"), Visit(8, "a", minutes: 60, customers: 10, cents: 4_000), Visit(9, "a"), Visit(8, "b"));
        var monday = StopReport.ForDay(Rules, truck, DayOfWeek.Monday, 14);
        Assert.Equal(new[] { "a", "b" }, monday.Select(r => r.SpotKey).OrderBy(k => k));
        var a = monday.Single(r => r.SpotKey == "a");
        Assert.Equal((2, 8, 180L, 50L, 24_000L, 8_000L), (a.Visits, a.LastDay, a.Minutes, a.Customers, a.SalesCents, a.CentsPerHour));
        Assert.Equal(1, StopReport.ForDay(Rules, truck, DayOfWeek.Monday, 15).Single(r => r.SpotKey == "a").Visits);
    }

    [Fact]
    public void RouteStopsComeFirstInRouteOrder()
    {
        var truck = Truck(Visit(1, "elsewhere", cents: 90_000), Visit(1, "late"), Visit(1, "early", cents: 100));
        truck.Schedule = new HireSchedule { Stops =
        {
            new ScheduleStop { Day = DayOfWeek.Monday, SpotKey = "late", OpenAt = 900, CloseAt = 1000 },
            new ScheduleStop { Day = DayOfWeek.Monday, SpotKey = "early", OpenAt = 600, CloseAt = 800 },
            new ScheduleStop { Day = DayOfWeek.Tuesday, SpotKey = "elsewhere", OpenAt = 100, CloseAt = 200 },
        } };
        Assert.Equal(new[] { "early", "late", "elsewhere" }, StopReport.ForDay(Rules, truck, DayOfWeek.Monday, 3).Select(r => r.SpotKey));
    }

    [Fact]
    public void AShortVisitGetsNoAdviceYet() => Assert.Equal(StopAdvice.TooEarly, AdviceFor(Visit(1, "a", minutes: 59)));

    [Fact]
    public void AWellServedStopIsGood() => Assert.Equal(StopAdvice.Good, AdviceFor(Visit(1, "a")));

    [Fact]
    public void AnEmptyWindowComesBeforeTheQueueItCauses()
    {
        var visit = Visit(1, "a", minutes: 90);
        visit.UnstaffedMinutes = 30;
        visit.GaveUp = 30;
        Assert.Equal(StopAdvice.NobodyServing, AdviceFor(visit));
        visit.UnstaffedMinutes = 29;
        Assert.Equal(StopAdvice.SlowService, AdviceFor(visit));
        visit.Minutes = visit.Customers = 0;
        visit.UnstaffedMinutes = 60;
        Assert.Equal(StopAdvice.NobodyServing, AdviceFor(visit));
    }

    [Fact]
    public void SellingOutEarlyCountsEvenAfterAShortVisit()
    {
        var visit = Visit(1, "a", minutes: 30);
        visit.MinutesSoldOut = 30;
        Assert.Equal(StopAdvice.SoldOut, AdviceFor(visit));
        visit.Minutes = 90;
        visit.MinutesSoldOut = 29;
        Assert.Equal(StopAdvice.Good, AdviceFor(visit));
    }

    [Theory]
    [InlineData(17, 3, 0, StopAdvice.SoldOut)]
    [InlineData(17, 0, 3, StopAdvice.SlowService)]
    [InlineData(18, 0, 3, StopAdvice.Good)]
    [InlineData(18, 3, 0, StopAdvice.Good)]
    public void TheShareOfArrivalsLostDecides(int customers, int nothingLeft, int queueFull, StopAdvice expected)
    {
        var visit = Visit(1, "a", customers: customers);
        visit.NothingLeft = nothingLeft;
        visit.QueueFull = queueFull;
        Assert.Equal(expected, AdviceFor(visit));
    }

    [Fact]
    public void QuietIsMeasuredAgainstTheVehiclesOtherStops()
    {
        Assert.Equal(StopAdvice.Quiet, AdviceFor(Visit(1, "a", cents: 9_900), Visit(2, "b")));
        Assert.Equal(StopAdvice.Good, AdviceFor(Visit(1, "a", cents: 10_000), Visit(2, "b")));
        Assert.Equal(StopAdvice.Good, AdviceFor(Visit(1, "a", cents: 100), Visit(2, "b", minutes: 30)));
        Assert.Equal(StopAdvice.Good, AdviceFor(Visit(1, "a", cents: 0)));
    }

    [Fact]
    public void MissedSalesUseTheStopsOwnAverages()
    {
        var visit = Visit(1, "a");
        visit.GaveUp = 4;
        visit.QueueFull = 3;
        visit.NothingLeft = 3;
        visit.MinutesSoldOut = 60;
        var result = StopReport.All(Rules, Truck(visit), 1).Single();
        Assert.Equal(10, result.Lost);
        Assert.Equal(0.2, result.LostShare, 6);
        Assert.Equal(10 * 500 + 10_000, result.MissedCents);
        visit.Customers = 0;
        Assert.Equal(0, StopReport.All(Rules, Truck(visit), 1).Single().MissedCents);
    }

    [Fact]
    public void TheWeekAddsUpTheLastSevenDaysOnly()
    {
        var week = StopReport.Week(Truck(Visit(1, "a"), Visit(2, "a"), Visit(8, "b"), Visit(9, "b")), 8);
        Assert.Equal((2, 80L, 40_000L, 10_000L), (week.Visits, week.Customers, week.SalesCents, week.CentsPerHour));
        var none = StopReport.Week(null, 8);
        Assert.Equal((0, 0L, 0L, 0.0), (none.Visits, none.CentsPerHour, none.MissedCents, none.LostShare));
    }

    [Fact]
    public void TheBestStopNeedsSomethingToCompareWith()
    {
        Assert.Null(StopReport.Best(Rules, Truck(Visit(1, "a")), 5));
        Assert.Null(StopReport.Best(Rules, Truck(Visit(1, "a"), Visit(2, "b", minutes: 10, cents: 90_000)), 5));
        var best = StopReport.Best(Rules, Truck(Visit(1, "a"), Visit(2, "b", cents: 30_000)), 5)!;
        Assert.Equal(("b", DayOfWeek.Tuesday), (best.SpotKey, best.Weekday!.Value));
    }

    [Fact]
    public void AnHourWithNobodyServingStillCountsAsOpen()
    {
        var partly = Visit(1, "partly", minutes: 60, cents: 12_000);
        partly.UnstaffedMinutes = 120;
        partly.MinutesSoldOut = 60;
        var full = Visit(2, "full", minutes: 180, cents: 24_000);
        var truck = Truck(partly, full);
        var results = StopReport.All(Rules, truck, 5);
        Assert.Equal(new long[] { 4_000, 8_000 }, results.Select(r => r.CentsPerHour));
        Assert.Equal(4_000, results[0].MissedCents);
        Assert.Equal("full", StopReport.Best(Rules, truck, 5)!.SpotKey);
        Assert.Equal(6_000, StopReport.Week(truck, 5).CentsPerHour);
        Assert.Equal(StopAdvice.Good, AdviceFor(Visit(3, "a", minutes: 60, cents: 2_500), partly));
        Assert.Equal(StopAdvice.Quiet, AdviceFor(Visit(3, "a", minutes: 60, cents: 1_900), partly));
    }

    [Fact]
    public void TheMostMissedStopIsOneWithSomethingToFix()
    {
        var slow = Visit(1, "slow");
        slow.GaveUp = 10;
        var busy = Visit(2, "busy", customers: 400, cents: 200_000);
        busy.GaveUp = 30;
        var soldOut = Visit(3, "out");
        soldOut.MinutesSoldOut = 90;
        Assert.Equal("out", StopReport.MostMissed(Rules, Truck(slow, busy, soldOut), 5)!.SpotKey);
        Assert.Null(StopReport.MostMissed(Rules, Truck(busy), 5));
    }
}
