#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Fleet;
using GleyTrafficSystem;
using UnityEngine;
using UnityEngine.AI;

namespace FoodTrucks
{
    internal static class HatchCheck
    {
        internal const float LaneSearchMetres = 25f;

        public sealed class Result
        {
            public Result(HatchVerdict verdict, SideReading hatch, SideReading opposite, string lanes, string kerb, bool lanesKnown)
            {
                Verdict = verdict;
                LanesKnown = lanesKnown;
                Hatch = hatch;
                Opposite = opposite;
                Lanes = lanes;
                Kerb = kerb;
            }

            public HatchVerdict Verdict { get; }
            public SideReading Hatch { get; }
            public SideReading Opposite { get; }
            public string Lanes { get; }
            public string Kerb { get; }
            public bool LanesKnown { get; }
            public bool Opens => HatchSide.Opens(Verdict);

            public string? RefusalKey => Verdict switch
            {
                HatchVerdict.WrongWay => "foodtrucks:legality_truck_hatch",
                HatchVerdict.NoPavement => "foodtrucks:legality_truck_no_pavement",
                _ => null
            };

            public override string ToString() =>
                $"{Verdict}: hatch side {Hatch}; other side {Opposite}; {Lanes}; {Kerb}";
        }

        public static Result Probe(Vector3 position, Quaternion rotation, TrafficLanes? nearby = null)
        {
            var forward = Flat(rotation * Vector3.forward);
            var right = Flat(rotation * Vector3.right);
            var lanes = nearby != null ? nearby.Within(position, LaneSearchMetres) : TrafficLanes.Near(position, LaneSearchMetres);
            var hatch = Side(position, forward, right, 1, lanes, out var hatchKerb);
            var opposite = Side(position, forward, right, -1, lanes, out var oppositeKerb);
            var verdict = HatchSide.Decide(hatch, opposite);
            var kerb = $"first pavement {Height(hatchKerb)} on the hatch side, {Height(oppositeKerb)} on the other";
            return new Result(verdict, hatch, opposite, lanes.Describe(), kerb, lanes.Known);
        }

        public static Result Probe(Transform truck) => Probe(truck.position, truck.rotation);

        private static SideReading Side(Vector3 position, Vector3 forward, Vector3 right, int side, TrafficLanes lanes, out float? kerbHeight)
        {
            var filter = QueuePerson.Filter;
            var rows = new List<(double, IReadOnlyList<Ground>)>();
            kerbHeight = null;
            foreach (var offset in HatchSide.Offsets)
            {
                var points = new List<Ground>();
                foreach (var along in HatchSide.Along)
                {
                    var wanted = position + right * (side * (float)offset) + forward * (float)along;
                    var walkable = NavMesh.SamplePosition(wanted + Vector3.up * 0.3f, out var hit, 0.6f, filter) && FlatDistance(hit.position, wanted) <= 0.45f;
                    var at = walkable ? hit.position : wanted;
                    var ground = HatchSide.Classify(lanes.Distance(at), Legality.RoadBelow(at), Legality.InParkingLane(at),
                        Legality.NearCrosswalk(at, 0.5f), walkable);
                    if (ground == Ground.Pavement && kerbHeight == null) kerbHeight = hit.position.y - position.y;
                    points.Add(ground);
                }
                rows.Add((offset, points));
            }
            return HatchSide.Read(rows);
        }

        private static string Height(float? metres) => metres is { } m ? $"{m:+0.00;-0.00} m" : "none";

        private static Vector3 Flat(Vector3 v)
        {
            v.y = 0f;
            return v.sqrMagnitude > 1e-6f ? v.normalized : Vector3.forward;
        }

        private static float FlatDistance(Vector3 a, Vector3 b) => new Vector2(a.x - b.x, a.z - b.z).magnitude;
    }

    internal sealed class TrafficLanes
    {
        private const float CellSize = 60f;
        private static TrafficManager? indexedManager;
        private static TrafficLanes? indexFailure;
        private static readonly HashSet<(int X, int Z)> incomplete = new HashSet<(int, int)>();
        private static readonly Dictionary<(int X, int Z), List<(Vector3 A, Vector3 B)>> cells = new Dictionary<(int, int), List<(Vector3, Vector3)>>();
        private readonly List<(Vector3 A, Vector3 B)> segments;
        private readonly string? problem;
        private readonly Vector3 centre;
        private readonly float radius;
        private readonly double height;
        private readonly bool noIndex;

        private TrafficLanes(List<(Vector3, Vector3)> segments, string? problem, Vector3 centre, float radius, double height, bool unavailable = false)
        {
            this.segments = segments;
            this.problem = problem;
            this.centre = centre;
            this.radius = radius;
            this.height = height;
            Unavailable = unavailable;
        }

        private TrafficLanes(string problem) : this(new List<(Vector3, Vector3)>(), problem, default, 0, 0, true) =>
            noIndex = true;

        public static readonly TrafficLanes None = new TrafficLanes("traffic system not running");

        public bool Unavailable { get; }

        public static TrafficLanes Near(Vector3 centre, float radius) => Read(centre, radius).Within(centre, radius);

        private static IEnumerable<(int X, int Z)> Cells(Vector3 a, Vector3 b)
        {
            var minX = Mathf.FloorToInt(Math.Min(a.x, b.x) / CellSize);
            var maxX = Mathf.FloorToInt(Math.Max(a.x, b.x) / CellSize);
            var minZ = Mathf.FloorToInt(Math.Min(a.z, b.z) / CellSize);
            var maxZ = Mathf.FloorToInt(Math.Max(a.z, b.z) / CellSize);
            for (var x = minX; x <= maxX; x++)
            for (var z = minZ; z <= maxZ; z++)
                yield return (x, z);
        }

        private static void Index(TrafficManager manager)
        {
            indexedManager = manager;
            indexFailure = null;
            cells.Clear();
            incomplete.Clear();
            var all = new List<Waypoint>();
            manager.GetClosestWaypoint(Vector3.zero, 100000f, w =>
            {
                if (w != null) all.Add(w);
                return false;
            });
            if (all.Count == 0)
            {
                indexedManager = null;
                indexFailure = new TrafficLanes("no traffic waypoints loaded");
                return;
            }
            foreach (var waypoint in all)
            {
                var a = waypoint.position;
                var isolated = true;
                foreach (var index in (waypoint.neighbors ?? new List<int>()).Concat(waypoint.prev ?? new List<int>()))
                {
                    Waypoint? other;
                    try { other = manager.GetWaypoint(index); }
                    catch (Exception ex) when (ex is ArgumentOutOfRangeException or IndexOutOfRangeException or KeyNotFoundException)
                    {
                        other = null;
                    }
                    if (other == null)
                    {
                        incomplete.UnionWith(Cells(a, a));
                        continue;
                    }
                    Add(a, other.position);
                    isolated = false;
                }
                if (isolated) Add(a, a);
            }

            void Add(Vector3 a, Vector3 b)
            {
                foreach (var cell in Cells(a, b))
                {
                    if (!cells.TryGetValue(cell, out var list)) cells[cell] = list = new List<(Vector3, Vector3)>();
                    list.Add((a, b));
                }
            }
        }

        private static (double X, double Y, double Z) Point(Vector3 p) => (p.x, p.y, p.z);

        public static TrafficLanes Read(Vector3 centre, float radius)
        {
            try
            {
                if (!TrafficManager.HasInstance || !TrafficManager.IsInitialized)
                {
                    indexedManager = null;
                    return None;
                }
                var manager = TrafficManager.Instance;
                if (!ReferenceEquals(manager, indexedManager))
                {
                    try { Index(manager); }
                    catch (Exception ex) { indexFailure = new TrafficLanes("traffic index unreadable: " + ex.Message); }
                }
                if (indexFailure != null) return indexFailure;
                var extent = new Vector3(radius, 0, radius);
                var found = new HashSet<(Vector3 A, Vector3 B)>();
                var missing = false;
                foreach (var cell in Cells(centre - extent, centre + extent))
                {
                    if (incomplete.Contains(cell)) missing = true;
                    if (!cells.TryGetValue(cell, out var list)) continue;
                    foreach (var segment in list)
                        if (LaneGeometry.Within(Point(centre), Point(segment.A), Point(segment.B), radius, double.PositiveInfinity))
                            found.Add(segment);
                }
                return new TrafficLanes(found.ToList(), missing ? "missing traffic waypoint" : null, centre, radius, double.PositiveInfinity, missing);
            }
            catch (Exception ex)
            {
                return new TrafficLanes("traffic lanes unreadable: " + ex.Message);
            }
        }

        private bool Covers(Vector3 point, double margin, double vertical)
        {
            var x = (double)point.x - centre.x;
            var z = (double)point.z - centre.z;
            return Math.Sqrt(x * x + z * z) + margin <= radius && Math.Abs((double)point.y - centre.y) + vertical <= height;
        }

        public TrafficLanes Within(Vector3 centre, float radius)
        {
            if (noIndex) return this;
            if (!Covers(centre, radius, LaneReach.HeightMetres)) return Near(centre, radius);
            var kept = segments.Where(s => LaneGeometry.Within(Point(centre), Point(s.A), Point(s.B), radius, LaneReach.HeightMetres)).ToList();
            var detail = Unavailable ? problem : kept.Count == 0 ? $"no traffic lanes within {radius:F0} m" : null;
            return new TrafficLanes(kept, detail, centre, radius, LaneReach.HeightMetres, Unavailable);
        }

        public float? Distance(Vector3 point)
        {
            if (segments.Count == 0) return null;
            var best = float.MaxValue;
            var p = new Vector2(point.x, point.z);
            foreach (var (a, b) in segments)
            {
                var a2 = new Vector2(a.x, a.z);
                var ab = new Vector2(b.x, b.z) - a2;
                var t = ab.sqrMagnitude > 1e-6f ? Mathf.Clamp01(Vector2.Dot(p - a2, ab) / ab.sqrMagnitude) : 0f;
                var d = (a2 + ab * t - p).magnitude;
                if (d < best) best = d;
            }
            return best;
        }

        private List<((double X, double Y, double Z) A, (double X, double Y, double Z) B)>? solid;

        public (float Distance, Vector3 A, Vector3 B, bool Surrounded)? SurfaceNearest(Vector3 point, out bool unavailable)
        {
            var lanes = noIndex || Covers(point, LaneGeometry.JunctionReach, LaneGeometry.SurfaceHeightMetres)
                ? this : Read(point, (float)LaneGeometry.JunctionReach);
            unavailable = lanes.Unavailable;
            if (lanes.segments.Count == 0) return null;
            lanes.solid ??= lanes.segments.Select(s => (Point(s.A), Point(s.B))).ToList();
            if (!(LaneGeometry.Nearest(Point(point), lanes.solid) is { } found)) return null;
            var (a, b) = lanes.segments[found.Segment];
            return ((float)found.Distance, a, b, found.Surrounded);
        }

        public (Vector3 Point, Vector3 Direction)? Nearest(Vector3 point)
        {
            (Vector3, Vector3)? found = null;
            var best = float.MaxValue;
            var p = new Vector2(point.x, point.z);
            foreach (var (a, b) in segments)
            {
                var a2 = new Vector2(a.x, a.z);
                var ab = new Vector2(b.x, b.z) - a2;
                if (ab.sqrMagnitude < 0.25f) continue;
                var t = Mathf.Clamp01(Vector2.Dot(p - a2, ab) / ab.sqrMagnitude);
                var d = (a2 + ab * t - p).magnitude;
                if (d >= best) continue;
                best = d;
                found = (Vector3.Lerp(a, b, t), new Vector3(ab.x, 0f, ab.y).normalized);
            }
            return found;
        }

        public List<((double X, double Z) A, (double X, double Z) B)> FlatSegments() =>
            segments.Select(s => (((double)s.A.x, (double)s.A.z), ((double)s.B.x, (double)s.B.z))).ToList();

        public bool Known => !Unavailable && segments.Count > 0;

        public string Describe() => problem ?? $"{segments.Count} lane segments near";
    }
}
