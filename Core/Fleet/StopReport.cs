using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Common;
using FoodTrucks.Core.Demand;
using FoodTrucks.Core.Saves;
using Newtonsoft.Json.Linq;

namespace FoodTrucks.Core.Fleet
{
    public sealed class StopResultRules
    {
        public StopResultRules(int keepDays = 14, int minMinutes = 60, double lostShare = 0.15, double unstaffedShare = 0.25,
            int soldOutMinutes = 30, double quietShare = 0.5)
        {
            KeepDays = keepDays;
            MinMinutes = minMinutes;
            LostShare = lostShare;
            UnstaffedShare = unstaffedShare;
            SoldOutMinutes = soldOutMinutes;
            QuietShare = quietShare;
        }

        public int KeepDays { get; }
        public int MinMinutes { get; }
        public double LostShare { get; }
        public double UnstaffedShare { get; }
        public int SoldOutMinutes { get; }
        public double QuietShare { get; }

        internal static StopResultRules Read(DataReader r, JObject obj)
        {
            r.OnlyKeys(obj, "keepDays", "minMinutes", "lostShare", "unstaffedShare", "soldOutMinutes", "quietShare");
            return new StopResultRules(
                r.Integer(obj, "keepDays", 7, 56),
                r.Integer(obj, "minMinutes", 1, 1440),
                r.Number(obj, "lostShare", 0.01, 1),
                r.Number(obj, "unstaffedShare", 0.01, 1),
                r.Integer(obj, "soldOutMinutes", 1, 1440),
                r.Number(obj, "quietShare", 0, 1));
        }
    }

    public enum StopAdvice
    {
        TooEarly,
        Good,
        NobodyServing,
        SoldOut,
        SlowService,
        Quiet
    }

    public sealed class StopResult
    {
        internal StopResult(string spotKey, DayOfWeek? weekday, IReadOnlyCollection<StopVisit> visits)
        {
            SpotKey = spotKey;
            Weekday = weekday;
            Visits = visits.Count;
            LastDay = visits.Count == 0 ? 0 : visits.Max(v => v.Day);
            Minutes = visits.Sum(v => (long)v.Minutes);
            UnstaffedMinutes = visits.Sum(v => (long)v.UnstaffedMinutes);
            Customers = visits.Sum(v => (long)v.Customers);
            Units = visits.Sum(v => (long)v.Units);
            SalesCents = visits.Aggregate(0L, (sum, v) => sum > long.MaxValue - v.SalesCents ? long.MaxValue : sum + v.SalesCents);
            GaveUp = visits.Sum(v => (long)v.GaveUp);
            QueueFull = visits.Sum(v => (long)v.QueueFull);
            NothingLeft = visits.Sum(v => (long)v.NothingLeft);
            MinutesSoldOut = visits.Sum(v => (long)v.MinutesSoldOut);
            LastSoldOutAt = visits.Where(v => v.SoldOutAt != null).OrderByDescending(v => v.Day).FirstOrDefault()?.SoldOutAt;
        }

        public string SpotKey { get; }
        public DayOfWeek? Weekday { get; }
        public int Visits { get; }
        public int LastDay { get; }
        public long Minutes { get; }
        public long UnstaffedMinutes { get; }
        public long Customers { get; }
        public long Units { get; }
        public long SalesCents { get; }
        public long GaveUp { get; }
        public long QueueFull { get; }
        public long NothingLeft { get; }
        public long MinutesSoldOut { get; }
        public long? LastSoldOutAt { get; }
        public StopAdvice Advice { get; internal set; }

        public long OpenMinutes => Minutes + UnstaffedMinutes;
        public long Lost => GaveUp + QueueFull + NothingLeft;
        public double LostShare => ShareOfArrivals(Lost);
        public double WaitingShare => ShareOfArrivals(GaveUp + QueueFull);
        public double NothingLeftShare => ShareOfArrivals(NothingLeft);
        public long CentsPerHour => OpenMinutes <= 0 ? 0 : (long)Math.Round(SalesCents * 60.0 / OpenMinutes, MidpointRounding.AwayFromZero);

        public long MissedCents
        {
            get
            {
                if (Customers <= 0) return 0;
                var walkedAway = Lost * (SalesCents / (double)Customers);
                var afterSellingOut = OpenMinutes <= 0 ? 0 : MinutesSoldOut * (SalesCents / (double)OpenMinutes);
                return (long)Math.Round(walkedAway + afterSellingOut, MidpointRounding.AwayFromZero);
            }
        }

        private double ShareOfArrivals(long count) => count <= 0 ? 0 : count / (double)(Customers + Lost);
    }

    public static class StopReport
    {
        public const int WeekDays = 7;

        public static IReadOnlyList<StopResult> ForDay(StopResultRules rules, VehicleState? vehicle, DayOfWeek weekday, int today)
        {
            var route = (vehicle?.Schedule?.Stops ?? new List<ScheduleStop>()).Where(s => s.Day == weekday)
                .OrderBy(s => s.OpenAt).Select(s => s.SpotKey).Distinct(StringComparer.Ordinal).ToList();
            int Position(string spotKey)
            {
                var at = route.IndexOf(spotKey);
                return at < 0 ? int.MaxValue : at;
            }
            return All(rules, vehicle, today).Where(r => r.Weekday == weekday)
                .OrderBy(r => Position(r.SpotKey)).ThenByDescending(r => r.SalesCents).ThenBy(r => r.SpotKey, StringComparer.Ordinal).ToList();
        }

        public static IReadOnlyList<StopResult> All(StopResultRules rules, VehicleState? vehicle, int today)
        {
            if (rules == null) throw new ArgumentNullException(nameof(rules));
            var results = Within(vehicle, today, rules.KeepDays)
                .GroupBy(v => (Weekday: GameDays.Weekday(v.Day), v.SpotKey))
                .Select(g => new StopResult(g.Key.SpotKey, g.Key.Weekday, g.ToList())).ToList();
            foreach (var result in results) result.Advice = Advise(rules, result, results);
            return results;
        }

        public static StopResult Week(VehicleState? vehicle, int today) =>
            new StopResult(string.Empty, null, Within(vehicle, today, WeekDays).ToList());

        public static StopResult? Best(StopResultRules rules, VehicleState? vehicle, int today)
        {
            var known = All(rules, vehicle, today).Where(r => r.OpenMinutes >= rules.MinMinutes && r.SalesCents > 0).ToList();
            return known.Count < 2 ? null : known.OrderByDescending(r => r.CentsPerHour).ThenBy(r => r.SpotKey, StringComparer.Ordinal).First();
        }

        public static StopResult? MostMissed(StopResultRules rules, VehicleState? vehicle, int today) =>
            All(rules, vehicle, today).Where(r => NeedsAction(r.Advice) && r.MissedCents > 0)
                .OrderByDescending(r => r.MissedCents).ThenBy(r => r.SpotKey, StringComparer.Ordinal).FirstOrDefault();

        public static bool NeedsAction(StopAdvice advice) => advice != StopAdvice.TooEarly && advice != StopAdvice.Good;

        private static IEnumerable<StopVisit> Within(VehicleState? vehicle, int today, int days) =>
            (vehicle?.StopVisits ?? new List<StopVisit>()).Where(v => v != null && v.Day >= 1 && v.Day <= today && v.Day > today - days);

        private static StopAdvice Advise(StopResultRules rules, StopResult result, IReadOnlyList<StopResult> all)
        {
            if (result.OpenMinutes + result.MinutesSoldOut < rules.MinMinutes) return StopAdvice.TooEarly;
            if (result.UnstaffedMinutes >= rules.UnstaffedShare * result.OpenMinutes && result.UnstaffedMinutes > 0) return StopAdvice.NobodyServing;
            if (result.MinutesSoldOut >= (long)rules.SoldOutMinutes * result.Visits || result.NothingLeftShare >= rules.LostShare) return StopAdvice.SoldOut;
            if (result.WaitingShare >= rules.LostShare) return StopAdvice.SlowService;
            var others = all.Where(r => r != result && r.OpenMinutes >= rules.MinMinutes).ToList();
            if (result.OpenMinutes < rules.MinMinutes || others.Count == 0) return StopAdvice.Good;
            var usual = others.Sum(r => (double)r.SalesCents) * 60 / others.Sum(r => (double)r.OpenMinutes);
            return usual > 0 && result.CentsPerHour < rules.QuietShare * usual ? StopAdvice.Quiet : StopAdvice.Good;
        }
    }
}
