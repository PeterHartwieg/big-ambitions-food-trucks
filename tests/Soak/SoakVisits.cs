using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Common;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using FoodTrucks.Core.Selling;
using FoodTrucks.Core.Tests.Demand;

namespace FoodTrucks.Core.Tests.Soak;

internal sealed partial class SoakWorld
{
    private const long SoakPriceCents = 500;
    private readonly Dictionary<(string Vehicle, int Day, string Spot), (int Customers, int Units, int Lost, int Minutes)> visitsOracle = new();
    private readonly Dictionary<(string Vehicle, int Day, string Spot), HashSet<long>> soldOutOracle = new();

    private void RecordVisit(VehicleState v, VisitPlace at, long from, SalesResult result, int minutes, bool staffed)
    {
        if (v.HireStop is int stop)
            Require(GameDays.Weekday(at.Day) == v.Schedule!.Stops[stop].Day && at.SpotKey == v.OpenPitch, "route visit filed under the wrong weekday or spot");
        StopVisits.Open(v, at, from, minutes, staffed, ShippedData.Rules.StopResults.KeepDays);
        StopVisits.Left(v, at, result);
        foreach (var customer in result.Sales.GroupBy(s => s.CustomerId))
            StopVisits.Served(v, at, customer.Count(), customer.Count() * SoakPriceCents);
        var key = (v.VehicleId, at.Day, at.SpotKey);
        visitsOracle.TryGetValue(key, out var was);
        var lost = result.Count(CustomerExit.GaveUp) + result.Count(CustomerExit.QueueFull) + result.Count(CustomerExit.NothingLeft);
        visitsOracle[key] = (was.Customers + result.Count(CustomerExit.Served), was.Units + result.Sales.Count, was.Lost + lost, was.Minutes + minutes);
        if (soldOutOracle.TryGetValue(key, out var missed)) missed.RemoveWhere(m => m >= from && m < from + minutes);
    }

    private void RecordSoldOut(VehicleState v, VisitPlace at, long minute)
    {
        StopVisits.SoldOut(v, at, minute);
        if (!(v.HireStop is int stop)) return;
        var key = (v.VehicleId, at.Day, at.SpotKey);
        if (!soldOutOracle.TryGetValue(key, out var missed)) soldOutOracle[key] = missed = new HashSet<long>();
        missed.RemoveWhere(m => m >= minute);
        for (var m = minute; m < (at.Day - 1) * 1440L + v.Schedule!.Stops[stop].CloseAt; m++) missed.Add(m);
    }

    private void CheckVisits()
    {
        var rules = ShippedData.Rules.StopResults;
        foreach (var v in state.Vehicles)
        {
            Require(v.StopVisits.Count == 0 || v.StopVisits.Max(x => x.Day) - v.StopVisits.Min(x => x.Day) < rules.KeepDays, "old stop results were kept");
            foreach (var visit in v.StopVisits)
            {
                Require(visitsOracle.TryGetValue((v.VehicleId, visit.Day, visit.SpotKey), out var expected), "stop result for a visit that never happened");
                Require((visit.Customers, visit.Units, visit.GaveUp + visit.QueueFull + visit.NothingLeft, visit.Minutes + visit.UnstaffedMinutes) == expected &&
                        visit.SalesCents == visit.Units * SoakPriceCents, "stop result differs from the simulated visit");
                soldOutOracle.TryGetValue((v.VehicleId, visit.Day, visit.SpotKey), out var missed);
                Require(visit.MinutesSoldOut == (missed?.Count ?? 0), $"sold-out minutes {visit.MinutesSoldOut} differ from the {missed?.Count ?? 0} missed");
            }
            var first = Day - rules.KeepDays;
            var recent = visitsOracle.Where(p => p.Key.Vehicle == v.VehicleId && p.Key.Day > first && p.Key.Day <= Day).ToList();
            var report = StopReport.All(rules, v, Day);
            Require(report.Sum(r => r.Units) == recent.Sum(p => p.Value.Units) && report.Sum(r => r.Lost) == recent.Sum(p => p.Value.Lost),
                "stop report differs from the simulated visits");
        }
    }
}
