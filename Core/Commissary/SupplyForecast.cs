using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Common;
using FoodTrucks.Core.Demand;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using FoodTrucks.Core.Selling;

namespace FoodTrucks.Core.Commissary
{
    public sealed class SupplyVehicle
    {
        public SupplyVehicle(VehicleState state, IReadOnlyDictionary<string, int> onBoard, IReadOnlyCollection<string> foods, int crew)
        {
            State = state ?? throw new ArgumentNullException(nameof(state));
            OnBoard = onBoard ?? throw new ArgumentNullException(nameof(onBoard));
            Foods = foods ?? throw new ArgumentNullException(nameof(foods));
            CrewRoute = crew > 0 && WeekPlan.RunsAnyDay(state.Schedule);
        }

        public VehicleState State { get; }
        public IReadOnlyDictionary<string, int> OnBoard { get; }
        public IReadOnlyCollection<string> Foods { get; }
        public bool CrewRoute { get; }

        public static SupplyVehicle Of(DemandTables tables, VehicleState state, string? vehicleType, IEnumerable<CargoLine> cargo, int crew)
        {
            var onBoard = new Dictionary<string, int>(StringComparer.Ordinal);
            var foods = new HashSet<string>(StringComparer.Ordinal);
            foreach (var pool in Storage.Of(tables, vehicleType, cargo)?.Pools ?? Array.Empty<StoragePool>())
            {
                foods.UnionWith(pool.Piece.Products);
                foreach (var pair in pool.Units) onBoard[pair.Key] = pair.Value;
            }
            return new SupplyVehicle(state, onBoard, foods, crew);
        }
    }

    public sealed class SupplyFood
    {
        internal SupplyFood(string itemName, double perDay, int inStock, int onBoard, int onTheWay, int? runsOutDay, int? nextShortDay, bool byLogistics,
            IReadOnlyList<string> crewVehicles)
        {
            ItemName = itemName;
            PerDay = perDay;
            InStock = inStock;
            OnBoard = onBoard;
            OnTheWay = onTheWay;
            RunsOutDay = runsOutDay;
            NextShortDay = nextShortDay;
            ByLogistics = byLogistics;
            CrewVehicles = crewVehicles;
        }

        public string ItemName { get; }
        public double PerDay { get; }
        public int InStock { get; }
        public int OnBoard { get; }
        public int OnTheWay { get; }
        public int? RunsOutDay { get; }
        public int? NextShortDay { get; }
        public bool ByLogistics { get; }
        public IReadOnlyList<string> CrewVehicles { get; }
    }

    public sealed class SupplyForecast
    {
        public const int DaysAhead = 7;
        private const double ShortUnits = 0.5;
        private const int MinutesPerDay = 1440;

        private SupplyForecast(string commissaryId, int today, IReadOnlyList<SupplyFood> foods, IReadOnlyList<(string ItemName, int Boxes)> suggested)
        {
            CommissaryId = commissaryId;
            Today = today;
            Foods = foods;
            Suggested = suggested;
        }

        public string CommissaryId { get; }
        public int Today { get; }
        public IReadOnlyList<SupplyFood> Foods { get; }
        public IReadOnlyList<(string ItemName, int Boxes)> Suggested { get; }

        public IReadOnlyList<SupplyFood> RunningOut =>
            Foods.Where(f => f.NextShortDay != null).OrderBy(f => f.RunsOutDay).ThenBy(f => f.ItemName, StringComparer.Ordinal).ToList();

        public IReadOnlyList<VehicleWarning> Warnings() =>
            RunningOut.Where(f => f.NextShortDay == Today + 1)
                .SelectMany(f => f.CrewVehicles.Select(id => new VehicleWarning(VehicleWarningKind.SupplyRunningOut, id, f.ItemName))).ToList();

        public static SupplyForecast For(CommissaryState state, CommissaryRules rules, string commissaryId, IEnumerable<SupplyVehicle> vehicles,
            int today, int minute, Func<string, int?> boxSize, IReadOnlyCollection<string>? byLogistics = null, bool unlimited = false)
        {
            if (state == null) throw new ArgumentNullException(nameof(state));
            if (rules == null) throw new ArgumentNullException(nameof(rules));
            if (string.IsNullOrWhiteSpace(commissaryId)) throw new ArgumentException("ID must not be empty.", nameof(commissaryId));
            if (vehicles == null) throw new ArgumentNullException(nameof(vehicles));
            if (boxSize == null) throw new ArgumentNullException(nameof(boxSize));
            if (today < 1) throw new ArgumentOutOfRangeException(nameof(today));
            if (minute < 0 || minute >= MinutesPerDay) throw new ArgumentOutOfRangeException(nameof(minute));

            var here = new HashSet<string>(state.Spaces.Where(s => s.CommissaryId == commissaryId).Select(s => s.VehicleId), StringComparer.Ordinal);
            var fleet = vehicles.Where(v => here.Contains(v.State.VehicleId)).OrderBy(v => v.State.VehicleId, StringComparer.Ordinal).ToList();
            var plans = new List<FoodPlan>();
            foreach (var item in fleet.SelectMany(v => v.Foods).Distinct(StringComparer.Ordinal).OrderBy(i => i, StringComparer.Ordinal))
            {
                var held = CommissaryLogistics.Held(state, commissaryId, item);
                var arrivals = Arrivals(state, rules, commissaryId, item, today, boxSize(item), unlimited);
                var supplied = held > 0 || arrivals.Any(n => n > 0);
                var uses = fleet.Where(v => v.Foods.Contains(item)).Select(v => new Use(v, item, today, minute, supplied)).ToList();
                if (uses.All(u => u.Need.Sum() <= 0)) continue;
                plans.Add(new FoodPlan(item, uses, held, arrivals, byLogistics?.Contains(item) == true));
            }

            var suggested = Suggest(state, rules, plans, today, boxSize, unlimited);
            return new SupplyForecast(commissaryId, today, plans.Select(p => p.Food(today)).ToList(), suggested);
        }

        private static long[] Arrivals(CommissaryState state, CommissaryRules rules, string commissaryId, string item, int today, int? box, bool unlimited)
        {
            var arrivals = new long[DaysAhead + 1];
            foreach (var order in state.Orders.Where(o => o.CommissaryId == commissaryId && o.ItemName == item))
            {
                var index = Math.Max(0, order.DeliverDay - today);
                if (index <= DaysAhead) arrivals[index] += order.Units;
            }
            if (box == null) return arrivals;
            var left = new Dictionary<int, long>();
            for (var i = 0; i <= DaysAhead; i++)
            {
                var day = today + i;
                var week = CommissarySupply.WeekStart(day);
                if (!left.ContainsKey(week)) left[week] = Math.Max(0, rules.FoodBoxLimit(item) - (long)CommissaryStandingOrders.Booked(state, item, day));
                foreach (var standing in state.StandingOrders.Where(s => CommissaryStandingOrders.DeliversOn(s, day)).OrderBy(s => s.Id))
                {
                    if (!CommissaryOrdering.CanOrder(state, standing.CommissaryId)) continue;
                    foreach (var line in standing.Lines.Where(l => l.ItemName == item))
                    {
                        long boxes = line.Boxes;
                        if (line.Capped && !unlimited)
                        {
                            boxes = Math.Min(boxes, left[week]);
                            left[week] -= boxes;
                        }
                        if (standing.CommissaryId == commissaryId) arrivals[i] += boxes * box.Value;
                    }
                }
            }
            return arrivals;
        }

        private static IReadOnlyList<(string ItemName, int Boxes)> Suggest(CommissaryState state, CommissaryRules rules, List<FoodPlan> plans, int today,
            Func<string, int?> boxSize, bool unlimited)
        {
            var open = plans.Where(p => !p.ByLogistics && boxSize(p.ItemName) > 0)
                .Select(p => (Plan: p, Box: boxSize(p.ItemName)!.Value, Left: CommissarySupply.Left(state, rules, p.ItemName, today + 1, unlimited)))
                .ToList();
            var boxes = new Dictionary<string, int>(StringComparer.Ordinal);
            for (var placed = 0; placed < CommissaryOrdering.MaxBoxesPerOrder; placed++)
            {
                string? pick = null;
                var pickDay = int.MaxValue;
                var pickShort = 0.0;
                foreach (var (plan, box, left) in open)
                {
                    boxes.TryGetValue(plan.ItemName, out var have);
                    if (have >= left) continue;
                    var missing = plan.Shortfalls((long)have * box);
                    var day = Array.FindIndex(missing, 1, m => m >= ShortUnits);
                    if (day < 0) continue;
                    var total = missing.Skip(1).Sum();
                    if (day > pickDay || (day == pickDay && total <= pickShort)) continue;
                    (pick, pickDay, pickShort) = (plan.ItemName, day, total);
                }
                if (pick == null) break;
                boxes[pick] = (boxes.TryGetValue(pick, out var count) ? count : 0) + 1;
            }
            return plans.Where(p => boxes.ContainsKey(p.ItemName)).Select(p => (p.ItemName, boxes[p.ItemName])).ToList();
        }

        private sealed class Use
        {
            public Use(SupplyVehicle vehicle, string item, int today, int minute, bool supplied)
            {
                VehicleId = vehicle.State.VehicleId;
                CrewRoute = vehicle.CrewRoute;
                OnBoard = vehicle.OnBoard.TryGetValue(item, out var units) ? units : 0;
                Need = new double[DaysAhead + 1];

                var schedule = vehicle.State.Schedule;
                var routed = WeekPlan.RunsAnyDay(schedule);
                var sold = (vehicle.State.Sold ?? new List<SoldDay>())
                    .Where(d => d?.Units != null && d.Day >= today - DaysAhead && d.Day <= today && d.Units.Values.Any(n => n > 0)).ToList();
                if (OnBoard == 0 && !supplied &&
                    sold.OrderByDescending(d => d.Day).Take(SoldCounts.RecentDays).All(d => Units(d, item) == 0)) return;

                int ShiftOf(int day) => routed && !Runs(schedule, day) && LateMinutes(schedule, day - 1) > 0 ? day - 1 : day;
                int SoldOn(int day) => sold.Where(d => d.Day == day).Sum(d => Units(d, item));
                var lastNightCounts = ShiftOf(today) < today && SoldOn(today - DaysAhead) == 0;
                var past = sold.Where(d => d.Day < today || lastNightCounts).ToList();
                var withItem = past.Where(d => Units(d, item) > 0).ToList();
                if (withItem.Count == 0) return;
                var first = withItem.Min(d => ShiftOf(d.Day));
                var total = withItem.Sum(d => (double)Units(d, item));
                PerDay = total / (routed
                    ? past.Select(d => ShiftOf(d.Day)).Where(d => d >= first).Select(d => d % 7).Distinct().Count()
                    : today - first);
                for (var i = 0; i <= DaysAhead; i++)
                    if (!routed || Runs(schedule, today + i)) Need[i] = PerDay;

                var soldToday = (double)SoldOn(today);
                var late = routed && sold.Any(d => d.Day == today - 1) ? LateMinutes(schedule, today - 1) : 0;
                var lastNight = late == 0 ? 0 : PerDay * late / OpenMinutes(schedule, today - 1);
                Need[0] = late > 0 && minute < LateEnd(schedule, today - 1)
                    ? Need[0] + Math.Max(0, lastNight - soldToday)
                    : Math.Max(0, Need[0] - Math.Max(0, soldToday - lastNight));
            }

            private static bool Runs(HireSchedule? schedule, int day) => day >= 1 && WeekPlan.RunsOn(schedule, GameDays.Weekday(day));

            private static IEnumerable<ScheduleStop> Stops(HireSchedule? schedule, int day) =>
                Runs(schedule, day) ? WeekPlan.StopsOf(schedule, GameDays.Weekday(day)).Select(i => schedule!.Stops[i]) : Enumerable.Empty<ScheduleStop>();

            private static int LateMinutes(HireSchedule? schedule, int day) =>
                Stops(schedule, day).Sum(s => Math.Max(0, s.CloseAt - Math.Max(s.OpenAt, MinutesPerDay)));

            private static int OpenMinutes(HireSchedule? schedule, int day) => Stops(schedule, day).Sum(s => Math.Max(0, s.CloseAt - s.OpenAt));

            private static int LateEnd(HireSchedule? schedule, int day) => Stops(schedule, day).Max(s => s.CloseAt) - MinutesPerDay;

            public string VehicleId { get; }
            public bool CrewRoute { get; }
            public int OnBoard { get; }
            public double PerDay { get; }
            public double[] Need { get; }

            private static int Units(SoldDay day, string item) => day.Units.TryGetValue(item, out var units) ? Math.Max(0, units) : 0;
        }

        private sealed class FoodPlan
        {
            private readonly IReadOnlyList<Use> uses;
            private readonly long inStock;
            private readonly long[] arrivals;

            public FoodPlan(string itemName, IReadOnlyList<Use> uses, long inStock, long[] arrivals, bool byLogistics)
            {
                ItemName = itemName;
                this.uses = uses;
                this.inStock = inStock;
                this.arrivals = arrivals;
                ByLogistics = byLogistics;
            }

            public string ItemName { get; }
            public bool ByLogistics { get; }

            public double[] Shortfalls(long orderedForTomorrow)
            {
                var onBoard = uses.Select(u => (double)u.OnBoard).ToArray();
                var stock = (double)inStock;
                var missing = new double[DaysAhead + 1];
                for (var i = 0; i <= DaysAhead; i++)
                {
                    stock += arrivals[i] + (i == 1 ? orderedForTomorrow : 0);
                    for (var v = 0; v < uses.Count; v++)
                    {
                        var need = uses[v].Need[i];
                        var own = Math.Min(onBoard[v], need);
                        onBoard[v] -= own;
                        var drawn = Math.Min(stock, need - own);
                        stock -= drawn;
                        missing[i] += need - own - drawn;
                    }
                }
                return missing;
            }

            public SupplyFood Food(int today)
            {
                var missing = Shortfalls(0);
                int? ShortFrom(int index)
                {
                    var day = ByLogistics ? -1 : Array.FindIndex(missing, index, m => m >= ShortUnits);
                    return day < 0 ? (int?)null : today + day;
                }
                var crew = uses.Where(u => u.CrewRoute && u.Need[0] + u.Need[1] - u.OnBoard >= ShortUnits).Select(u => u.VehicleId).ToList();
                return new SupplyFood(ItemName, uses.Sum(u => u.PerDay), Whole(inStock), Whole(uses.Sum(u => (long)u.OnBoard)), Whole(arrivals.Sum()),
                    ShortFrom(0), ShortFrom(1), ByLogistics, crew);
            }

            private static int Whole(long units) => (int)Math.Min(int.MaxValue, units);
        }
    }
}
