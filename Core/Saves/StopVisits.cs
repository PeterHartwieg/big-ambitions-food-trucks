using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using FoodTrucks.Core.Common;
using FoodTrucks.Core.Reputation;
using FoodTrucks.Core.Selling;

namespace FoodTrucks.Core.Saves
{
    public class StopVisit
    {
        public int Day { get; set; }
        public string SpotKey { get; set; } = string.Empty;
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int Minutes { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int UnstaffedMinutes { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int Customers { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int Units { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public long SalesCents { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int GaveUp { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int QueueFull { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int NothingLeft { get; set; }
        public long? SoldOutAt { get; set; }
        public long? SoldOutUntil { get; set; }
        [JsonProperty(DefaultValueHandling = DefaultValueHandling.Ignore)] public int MinutesSoldOut { get; set; }

        [JsonExtensionData]
        public IDictionary<string, JToken> ExtensionData { get; set; } = new Dictionary<string, JToken>();
    }

    public readonly struct VisitPlace
    {
        public VisitPlace(int day, string spotKey)
        {
            Day = day;
            SpotKey = spotKey;
        }

        public int Day { get; }
        public string SpotKey { get; }
    }

    public static class StopVisits
    {
        public static VisitPlace? Place(VehicleState vehicle, long minute, int nightEnds)
        {
            if (vehicle == null) throw new ArgumentNullException(nameof(vehicle));
            var spotKey = vehicle.OpenPitch;
            if (string.IsNullOrEmpty(spotKey) || minute < 0) return null;
            var day = WorkDay(vehicle, minute, nightEnds);
            return day < 1 ? (VisitPlace?)null : new VisitPlace(day, spotKey!);
        }

        public static void Open(VehicleState vehicle, VisitPlace at, long from, int minutes, bool staffed, int keepDays)
        {
            if (vehicle == null) throw new ArgumentNullException(nameof(vehicle));
            if (keepDays < 1) throw new ArgumentOutOfRangeException(nameof(keepDays));
            if (minutes <= 0) return;
            var visit = GetOrAdd(vehicle, at);
            vehicle.StopVisits.RemoveAll(v => v.Day <= at.Day - keepDays);
            if (staffed) visit.Minutes = Sum(visit.Minutes, minutes);
            else visit.UnstaffedMinutes = Sum(visit.UnstaffedMinutes, minutes);
            visit.MinutesSoldOut = Math.Max(0, visit.MinutesSoldOut - StillSoldOut(visit, from, from + minutes));
        }

        public static void Served(VehicleState vehicle, VisitPlace at, int units, long cents)
        {
            if (vehicle == null) throw new ArgumentNullException(nameof(vehicle));
            if (units <= 0 || cents < 0) return;
            var visit = GetOrAdd(vehicle, at);
            visit.Customers = Sum(visit.Customers, 1);
            visit.Units = Sum(visit.Units, units);
            visit.SalesCents = visit.SalesCents > long.MaxValue - cents ? long.MaxValue : visit.SalesCents + cents;
        }

        public static void Left(VehicleState vehicle, VisitPlace at, SalesResult result)
        {
            if (vehicle == null) throw new ArgumentNullException(nameof(vehicle));
            if (result == null) throw new ArgumentNullException(nameof(result));
            var gaveUp = result.Count(CustomerExit.GaveUp);
            var queueFull = result.Count(CustomerExit.QueueFull);
            var nothingLeft = result.Count(CustomerExit.NothingLeft);
            if (gaveUp + queueFull + nothingLeft == 0) return;
            var visit = GetOrAdd(vehicle, at);
            visit.GaveUp = Sum(visit.GaveUp, gaveUp);
            visit.QueueFull = Sum(visit.QueueFull, queueFull);
            visit.NothingLeft = Sum(visit.NothingLeft, nothingLeft);
        }

        public static void SoldOut(VehicleState vehicle, VisitPlace at, long minute)
        {
            if (vehicle == null) throw new ArgumentNullException(nameof(vehicle));
            var visit = GetOrAdd(vehicle, at);
            var stop = RunningStop(vehicle);
            if (stop != null && at.Day >= 1 && GameDays.Weekday(at.Day) == stop.Day)
            {
                var closes = (at.Day - 1) * 1440L + stop.CloseAt;
                var missed = (int)Math.Max(0, Math.Min(1440, closes - minute));
                var earlier = Math.Max(0, visit.MinutesSoldOut - StillSoldOut(visit, minute, long.MaxValue));
                visit.MinutesSoldOut = Sum(earlier, missed);
                visit.SoldOutUntil = minute + missed;
            }
            visit.SoldOutAt = minute;
        }

        private static int StillSoldOut(StopVisit visit, long from, long until)
        {
            if (!(visit.SoldOutAt is long start) || !(visit.SoldOutUntil is long end)) return 0;
            return (int)Math.Max(0, Math.Min(1440, Math.Min(end, until) - Math.Max(start, from)));
        }

        internal static List<string> Repair(VehicleState vehicle)
        {
            var notes = new List<string>();
            var kept = new List<StopVisit>();
            var seen = new HashSet<(int, string)>();
            var saved = vehicle.StopVisits ?? new List<StopVisit>();
            foreach (var visit in saved)
                if (visit != null && visit.Day >= 1 && !string.IsNullOrEmpty(visit.SpotKey) && visit.Minutes >= 0 && visit.UnstaffedMinutes >= 0 &&
                    visit.Customers >= 0 && visit.Units >= 0 && visit.SalesCents >= 0 && visit.GaveUp >= 0 && visit.QueueFull >= 0 &&
                    visit.NothingLeft >= 0 && visit.MinutesSoldOut >= 0 && !(visit.SoldOutAt < 0) && !(visit.SoldOutUntil < 0) && seen.Add((visit.Day, visit.SpotKey)))
                    kept.Add(visit);
            if (kept.Count < saved.Count)
                notes.Add($"Vehicle {vehicle.VehicleId}: {saved.Count - kept.Count} unusable stop results dropped.");
            vehicle.StopVisits = kept;
            return notes;
        }

        private static int WorkDay(VehicleState vehicle, long minute, int nightEnds)
        {
            var stop = RunningStop(vehicle);
            var calendar = GameDays.DayOf(minute);
            if (stop != null)
                for (var day = calendar; day >= Math.Max(1, calendar - 1); day--)
                    if (GameDays.Weekday(day) == stop.Day) return day;
            return ReputationBook.ServiceDay(minute, nightEnds);
        }

        private static ScheduleStop? RunningStop(VehicleState vehicle) =>
            vehicle.HireStop is int index && index >= 0 ? vehicle.Schedule?.Stops?.ElementAtOrDefault(index) : null;

        private static StopVisit GetOrAdd(VehicleState vehicle, VisitPlace at)
        {
            if (string.IsNullOrEmpty(at.SpotKey)) throw new ArgumentException("The visit must name its spot.", nameof(at));
            vehicle.StopVisits ??= new List<StopVisit>();
            var visit = vehicle.StopVisits.Find(v => v.Day == at.Day && string.Equals(v.SpotKey, at.SpotKey, StringComparison.Ordinal));
            if (visit == null) vehicle.StopVisits.Add(visit = new StopVisit { Day = at.Day, SpotKey = at.SpotKey });
            return visit;
        }

        private static int Sum(int a, int b) => a > int.MaxValue - b ? int.MaxValue : a + b;
    }
}
