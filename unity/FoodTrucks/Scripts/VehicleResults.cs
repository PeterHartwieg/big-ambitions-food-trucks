#nullable enable
using System;
using System.Linq;
using Extensions;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using UI;
using UnityEngine;

namespace FoodTrucks
{
    internal static class VehicleResults
    {
        private static readonly float[] Columns = { 0f, 0.36f, 0.5f, 0.61f, 0.76f, 0.88f };

        internal static void Week(Transform column, StopResultRules rules, VehicleState? vehicle, string kind)
        {
            var box = new BizManParts.Box(column, Text("foodtrucks:results_week_header"));
            var today = Today();
            var week = StopReport.Week(vehicle, today);
            if (week.Visits == 0)
            {
                box.Paragraph(Text("foodtrucks:results_none"));
                return;
            }
            box.Row(Text("foodtrucks:results_served"), Count(week.Customers));
            box.Row(Text("foodtrucks:results_per_hour"), CartSelling.Money(week.CentsPerHour));
            box.Row(Text("foodtrucks:results_left"), Left(week), "", LostColour(rules, week));
            foreach (var (key, count) in new[] { ("gave_up", week.GaveUp), ("queue_full", week.QueueFull), ("nothing_left", week.NothingLeft) })
                if (count > 0) box.Row(Text("foodtrucks:results_" + key), Count(count));
            if (week.UnstaffedMinutes > 0) box.Row(Text("foodtrucks:results_unstaffed"), Time(week.UnstaffedMinutes));
            if (StopReport.Best(rules, vehicle, today) is { } best)
                box.Paragraph(Format("foodtrucks:results_best", ("day", BizManWeekPlan.DayName(best.Weekday!.Value)), ("place", Place(vehicle, best)),
                    ("amount", CartSelling.Money(best.CentsPerHour))));
            if (!(StopReport.MostMissed(rules, vehicle, today) is { } missed)) return;
            box.Paragraph(Format("foodtrucks:results_most_missed", ("day", BizManWeekPlan.DayName(missed.Weekday!.Value)), ("place", Place(vehicle, missed)),
                ("amount", CartSelling.Money(missed.MissedCents)), ("days", rules.KeepDays.ToString())));
            box.Paragraph(Advice(missed, kind), Orange());
        }

        internal static void Day(Transform column, StopResultRules rules, VehicleState? vehicle, string kind, DayOfWeek day)
        {
            var box = new BizManParts.Box(column, Format("foodtrucks:results_day_header", ("day", BizManWeekPlan.DayName(day)), ("days", rules.KeepDays.ToString())));
            var results = StopReport.ForDay(rules, vehicle, day, Today()).Select(r => (Result: r, Place: Place(vehicle, r))).ToList();
            if (results.Count == 0)
            {
                box.Paragraph(Text("foodtrucks:results_day_none"));
                return;
            }
            box.TableHeader(Columns, Text("foodtrucks:results_column_stop"), Text("foodtrucks:results_column_open"), Text("foodtrucks:results_column_served"),
                Text("foodtrucks:results_column_left"), Text("foodtrucks:results_column_hour"), Text("foodtrucks:results_column_missed"));
            foreach (var (result, place) in results)
                box.TableRow(Columns, new[]
                {
                    place, Time(result.OpenMinutes), Count(result.Customers), Left(result), CartSelling.Money(result.CentsPerHour),
                    result.MissedCents == 0 ? "-" : Format("foodtrucks:results_about", ("amount", CartSelling.Money(result.MissedCents))),
                }, new[] { null, null, null, LostColour(rules, result), null, null }, null);
            foreach (var (result, place) in results.Where(r => StopReport.NeedsAction(r.Result.Advice)))
                box.Paragraph(Format("foodtrucks:results_advice", ("place", place), ("advice", Advice(result, kind))), Orange());
        }

        private static string Advice(StopResult result, string kind)
        {
            switch (result.Advice)
            {
                case StopAdvice.NobodyServing:
                    return Format("foodtrucks:results_advice_nobodyserving", ("time", Time(result.UnstaffedMinutes)));
                case StopAdvice.SoldOut:
                    return result.MinutesSoldOut == 0 ? Text("foodtrucks:results_advice_soldout")
                        : Format("foodtrucks:results_advice_soldout_early", ("time", Time(result.MinutesSoldOut / result.Visits)));
                case StopAdvice.SlowService:
                    return Format("foodtrucks:results_advice_slowservice_" + (kind == "truck" ? "truck" : "cart"), ("percent", Percent(result.WaitingShare)));
                case StopAdvice.Quiet:
                    return Text("foodtrucks:results_advice_quiet");
                default:
                    return "";
            }
        }

        private static string Place(VehicleState? vehicle, StopResult result)
        {
            var stops = vehicle?.Schedule?.Stops.Where(s => s.SpotKey == result.SpotKey).ToList();
            var stop = stops?.FirstOrDefault(s => s.Day == result.Weekday) ?? stops?.FirstOrDefault();
            if (stop != null) return RouteStops.Label(stop);
            return World.TryParsePitch(result.SpotKey, out var x, out var z)
                ? RouteStops.Label(new ScheduleStop { SpotKey = result.SpotKey, X = x, Z = z })
                : result.SpotKey;
        }

        private static int Today() => Math.Max(1, SaveGameManager.Current?.Day ?? 1);

        private static string Count(long count) => count.ToString("N0", CultureHelper.CultureInfo);

        private static string Left(StopResult result) => result.Lost == 0 ? "0"
            : Format("foodtrucks:results_left_value", ("count", Count(result.Lost)), ("percent", Percent(result.LostShare)));

        private static string Percent(double share) => Math.Round(share * 100).ToString("F0", System.Globalization.CultureInfo.InvariantCulture);

        private static string Time(long minutes) =>
            Format("foodtrucks:results_time", ("hours", (minutes / 60).ToString()), ("minutes", (minutes % 60).ToString()));

        private static Color? LostColour(StopResultRules rules, StopResult result) =>
            result.LostShare >= rules.LostShare ? (Color)InstanceBehavior<GlobalReferences>.Instance.colors.lightRed : (Color?)null;

        private static Color? Orange() => (Color)InstanceBehavior<GlobalReferences>.Instance.colors.orange;

        private static string Text(string key) => BizManVehiclePage.Text(key);

        private static string Format(string key, params (string Key, string Value)[] values) => BizManVehiclePage.Format(key, values);
    }
}
