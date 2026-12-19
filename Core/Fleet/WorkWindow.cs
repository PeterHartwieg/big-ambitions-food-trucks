using System;
using System.Collections.Generic;
using System.Linq;

namespace FoodTrucks.Core.Fleet
{
    public enum WorkWindowRefusal
    {
        None,
        StaleClick,
        PlayerBusy,
        NoEnergy,
        NoSafeSpot,
        Unreachable,
        MoveFailed,
        WorkNotStarted,
    }

    public enum WorkGround
    {
        Pedestrian,
        PlayerOnly,
    }

    public enum SpotRejection
    {
        None,
        Geometry,
        Height,
    }

    public enum GroundRejection
    {
        None,
        Street,
        NpcAlignment,
        NoLaneData,
        NoSurface,
        Clearance,
    }

    public static class WorkWindow
    {
        public const string NativeNoEnergyKey = "notificationui_notification_insufficient_energy";

        public const double MinBehindExtraMetres = 0.50;
        public const double MaxBehindMetres = 1.5;
        public const double MaxRiseMetres = 0.5;
        public const double FallbackMetres = 3.0;

        public const double NpcSampleMetres = 0.5;
        public const double NpcAlignMetres = 0.10;
        public const double NpcRiseMetres = 0.3;
        public const double NpcNearbyMetres = 2.0;

        public static string NoticeKey(WorkWindowRefusal why)
        {
            switch (why)
            {
                case WorkWindowRefusal.StaleClick: return "foodtrucks:notification_work_window_stale";
                case WorkWindowRefusal.PlayerBusy: return "foodtrucks:notification_work_window_busy";
                case WorkWindowRefusal.NoEnergy: return NativeNoEnergyKey;
                case WorkWindowRefusal.NoSafeSpot: return "foodtrucks:notification_work_window_no_spot";
                case WorkWindowRefusal.Unreachable: return "foodtrucks:notification_work_window_unreachable";
                case WorkWindowRefusal.MoveFailed: return "foodtrucks:notification_work_window_move_failed";
                case WorkWindowRefusal.WorkNotStarted: return "foodtrucks:notification_work_window_not_started";
                default: throw new ArgumentOutOfRangeException(nameof(why), why, "Only a refusal has a notice.");
            }
        }

        public static string Code(WorkWindowRefusal why)
        {
            switch (why)
            {
                case WorkWindowRefusal.None: return "none";
                case WorkWindowRefusal.StaleClick: return "stale_click";
                case WorkWindowRefusal.PlayerBusy: return "player_busy";
                case WorkWindowRefusal.NoEnergy: return "no_energy";
                case WorkWindowRefusal.NoSafeSpot: return "no_safe_spot";
                case WorkWindowRefusal.Unreachable: return "unreachable";
                case WorkWindowRefusal.MoveFailed: return "move_failed";
                case WorkWindowRefusal.WorkNotStarted: return "work_not_started";
                default: throw new ArgumentOutOfRangeException(nameof(why), why, null);
            }
        }

        public static string Code(WorkGround ground) => ground == WorkGround.PlayerOnly ? "player_only" : "pedestrian";

        public static WorkWindowRefusal Before(bool cartOpen, bool alreadyThere, bool playerFree, double energy)
        {
            if (!cartOpen || alreadyThere) return WorkWindowRefusal.StaleClick;
            if (!playerFree) return WorkWindowRefusal.PlayerBusy;
            if (double.IsNaN(energy) || energy <= 0) return WorkWindowRefusal.NoEnergy;
            return WorkWindowRefusal.None;
        }

        public static WorkWindowRefusal AtStart(double energy, bool shown, bool started)
        {
            if (double.IsNaN(energy) || energy <= 0) return WorkWindowRefusal.NoEnergy;
            return shown && started ? WorkWindowRefusal.None : WorkWindowRefusal.WorkNotStarted;
        }

        public static SpotRejection Spot(double behind, double along, double rise, double fromWanted, double clearance)
        {
            if (double.IsNaN(behind) || double.IsNaN(along) || double.IsNaN(rise) || double.IsNaN(fromWanted)) return SpotRejection.Geometry;
            if (behind < clearance - 0.01 || behind > MaxBehindMetres || Math.Abs(along) > CartStance.AcrossMetres || fromWanted > FallbackMetres)
                return SpotRejection.Geometry;
            if (Math.Abs(rise) > MaxRiseMetres) return SpotRejection.Height;
            return SpotRejection.None;
        }

        public static double Clearance(double agentRadius) => MinBehindExtraMetres + agentRadius;

        public static (WorkGround? Ground, GroundRejection Why) Ground(GroundFacts facts)
        {
            if (facts.Street != null) return (null, GroundRejection.Street);
            if (facts.NpcFlat is { } flat && facts.NpcRise is { } rise)
            {
                if (flat <= NpcAlignMetres && Math.Abs(rise) <= NpcRiseMetres) return (WorkGround.Pedestrian, GroundRejection.None);
                return (null, GroundRejection.NpcAlignment);
            }
            if (facts.NpcNearby || !facts.AllowPlayerOnly) return (null, GroundRejection.NpcAlignment);
            if (!facts.LanesKnown) return (null, GroundRejection.NoLaneData);
            if (!facts.HasSurface) return (null, GroundRejection.NoSurface);
            if (!(facts.Clearance is { } room) || room + 1e-6 < facts.AgentRadius) return (null, GroundRejection.Clearance);
            return (WorkGround.PlayerOnly, GroundRejection.None);
        }

        public static string Describe(GroundRejection why)
        {
            switch (why)
            {
                case GroundRejection.Street: return "street";
                case GroundRejection.NpcAlignment: return "NPC sample/alignment";
                case GroundRejection.NoLaneData: return "player-only: no lane data";
                case GroundRejection.NoSurface: return "player-only: no ground collider";
                case GroundRejection.Clearance: return "player-only: clearance";
                default: return "none";
            }
        }

        public static SideChoice<T> ChooseSide<T>(int preferredSide, bool queueShown, Func<int, SideTry<T>> trySide)
        {
            var first = CartStance.Side(preferredSide);
            var tries = new List<SideTry<T>>();
            foreach (var side in new[] { first, -first })
            {
                var attempt = trySide(side);
                tries.Add(new SideTry<T>(side, attempt.Found, attempt.Spot, attempt.Found ? WorkWindowRefusal.None : attempt.Refusal));
                if (attempt.Found)
                    return new SideChoice<T>(side, side != first && queueShown, attempt.Spot, WorkWindowRefusal.None, tries);
            }
            var refusal = tries.Any(t => t.Refusal == WorkWindowRefusal.Unreachable) ? WorkWindowRefusal.Unreachable : WorkWindowRefusal.NoSafeSpot;
            return new SideChoice<T>(first, false, default, refusal, tries);
        }
    }

    public sealed class GroundFacts
    {
        public string? Street { get; set; }
        public double? NpcFlat { get; set; }
        public double? NpcRise { get; set; }
        public bool NpcNearby { get; set; }
        public bool AllowPlayerOnly { get; set; }
        public bool LanesKnown { get; set; }
        public bool HasSurface { get; set; }
        public double? Clearance { get; set; }
        public double AgentRadius { get; set; }
    }

    public readonly struct SideTry<T>
    {
        public SideTry(int side, bool found, T? spot, WorkWindowRefusal refusal)
        {
            Side = side;
            Found = found;
            Spot = spot;
            Refusal = refusal;
        }

        public int Side { get; }
        public bool Found { get; }
        public T? Spot { get; }
        public WorkWindowRefusal Refusal { get; }

        public static SideTry<T> At(T spot) => new SideTry<T>(0, true, spot, WorkWindowRefusal.None);

        public static SideTry<T> Refused(WorkWindowRefusal why)
        {
            if (why != WorkWindowRefusal.NoSafeSpot && why != WorkWindowRefusal.Unreachable)
                throw new ArgumentOutOfRangeException(nameof(why), why, "A side is refused for no safe spot or an unreachable one.");
            return new SideTry<T>(0, false, default, why);
        }
    }

    public sealed class SideChoice<T>
    {
        public SideChoice(int side, bool flipped, T? spot, WorkWindowRefusal refusal, IReadOnlyList<SideTry<T>> tries)
        {
            Side = side;
            Flipped = flipped;
            Spot = spot;
            Refusal = refusal;
            Tries = tries;
        }

        public int Side { get; }
        public bool Flipped { get; }
        public T? Spot { get; }
        public WorkWindowRefusal Refusal { get; }
        public bool Found => Refusal == WorkWindowRefusal.None;
        public IReadOnlyList<SideTry<T>> Tries { get; }
    }

    public sealed class WorkWindowAttempt
    {
        public WorkWindowAttempt(string vehicleId) => VehicleId = vehicleId;

        public string VehicleId { get; }
        public WorkWindowRefusal Refusal { get; private set; }
        public bool Placed { get; private set; }
        public bool Started { get; private set; }
        public WorkGround? Ground { get; private set; }
        public int? Side { get; private set; }
        public bool Flipped { get; private set; }
        public string? Notice { get; private set; }
        public bool Finished => Refusal != WorkWindowRefusal.None || Started;

        public string? Fail(WorkWindowRefusal why)
        {
            if (why == WorkWindowRefusal.None) throw new ArgumentOutOfRangeException(nameof(why), why, "A failure needs a reason.");
            if (Finished) return null;
            Refusal = why;
            Notice = WorkWindow.NoticeKey(why);
            return Notice;
        }

        public void Place(WorkGround ground, int side, bool flipped)
        {
            if (Finished) throw new InvalidOperationException("This attempt has ended.");
            Placed = true;
            Ground = ground;
            Side = CartStance.Side(side);
            Flipped = flipped;
        }

        public bool Start()
        {
            if (Finished || !Placed) return false;
            Started = true;
            return true;
        }

        public string Outcome => Started ? "working" : Refusal != WorkWindowRefusal.None ? WorkWindow.Code(Refusal) : Placed ? "placed" : "pending";
    }

    public static class StreetSurface
    {
        public const double AboveMetres = 0.3;
        public const double BelowMetres = 0.35;

        private const double TieMetres = 0.0001;

        public static bool AtSurface(double pointY, double top, double y) =>
            y <= top && top - y <= TieMetres && pointY - y <= BelowMetres;

        public static bool SharedGroundPlane(bool lanesKnown, double? laneMetres, bool spansRoadside, bool surrounded) =>
            lanesKnown && spansRoadside && !surrounded &&
            (laneMetres == null || (laneMetres > HatchSide.RoadsideMetres && !double.IsInfinity(laneMetres.Value)));

        public static int? SurfaceIndex(double pointY, IReadOnlyList<(double Y, bool Road)> hits) =>
            SurfaceIndex(pointY, hits, out _);

        public static int? SurfaceIndex(double pointY, IReadOnlyList<(double Y, bool Road)> hits, out double top)
        {
            top = double.NegativeInfinity;
            foreach (var hit in hits)
                if (hit.Y <= pointY + AboveMetres && pointY - hit.Y <= BelowMetres && hit.Y > top) top = hit.Y;
            int? best = null;
            for (var i = 0; i < hits.Count; i++)
            {
                var hit = hits[i];
                if (!AtSurface(pointY, top, hit.Y)) continue;
                if (best == null || (hit.Road && !hits[best.Value].Road) ||
                    (hit.Road == hits[best.Value].Road && hit.Y > hits[best.Value].Y)) best = i;
            }
            return best;
        }
    }

    public static class LaneGeometry
    {
        public const double SurfaceHeightMetres = 1.5;
        public const double JunctionReach = 3 * HatchSide.RoadsideMetres;
        private const double Cos120Degrees = -0.5;
        private static readonly double Cos15Degrees = Math.Cos(Math.PI / 12);

        private static (double X, double Z, double Distance, double T)? Offset((double X, double Y, double Z) point,
            (double X, double Y, double Z) a, (double X, double Y, double Z) b, double maxHeight)
        {
            var low = 0.0;
            var high = 1.0;
            var dy = b.Y - a.Y;
            if (dy == 0)
            {
                if (Math.Abs(a.Y - point.Y) > maxHeight) return null;
            }
            else
            {
                var start = (point.Y - a.Y - maxHeight) / dy;
                var end = (point.Y - a.Y + maxHeight) / dy;
                low = Math.Max(low, Math.Min(start, end));
                high = Math.Min(high, Math.Max(start, end));
                if (low > high) return null;
            }
            var abx = b.X - a.X;
            var abz = b.Z - a.Z;
            var length = abx * abx + abz * abz;
            var projection = length > 0 ? ((point.X - a.X) * abx + (point.Z - a.Z) * abz) / length : 0;
            var t = Math.Max(low, Math.Min(high, projection));
            var dx = a.X + abx * t - point.X;
            var dz = a.Z + abz * t - point.Z;
            return (dx, dz, Math.Sqrt(dx * dx + dz * dz), t);
        }

        public static bool Within((double X, double Y, double Z) centre, (double X, double Y, double Z) a,
            (double X, double Y, double Z) b, double radius, double height) =>
            Offset(centre, a, b, height)?.Distance <= radius;

        public static (double Distance, int Segment, bool Surrounded)? Nearest((double X, double Y, double Z) point,
            IReadOnlyList<((double X, double Y, double Z) A, (double X, double Y, double Z) B)> segments, double maxHeight = SurfaceHeightMetres)
        {
            var best = double.PositiveInfinity;
            var index = -1;
            for (var i = 0; i < segments.Count; i++)
            {
                var (a, b) = segments[i];
                if (!(Offset(point, a, b, maxHeight) is { } offset) || offset.Distance >= best) continue;
                best = offset.Distance;
                index = i;
            }
            if (index < 0) return null;
            if (best > HatchSide.RoadsideMetres && best <= JunctionReach)
            {
                var continuing = new List<((double, double, double) Start, (double, double, double) End, double X, double Z, double T)>();
                var approaches = new List<(double X, double Z, double Distance, (double, double, double)? Endpoint, double Dx, double Dz)>();
                foreach (var (a, b) in segments)
                {
                    if (!(Offset(point, a, b, maxHeight) is { } offset)) continue;
                    var dx = b.X - a.X;
                    var dz = b.Z - a.Z;
                    var length = Math.Sqrt(dx * dx + dz * dz);
                    if (length > 0)
                    {
                        dx /= length;
                        dz /= length;
                        continuing.Add((a, b, dx, dz, offset.T));
                        continuing.Add((b, a, -dx, -dz, 1 - offset.T));
                    }
                    if (offset.Distance > JunctionReach) continue;
                    approaches.Add((offset.X, offset.Z, offset.Distance, offset.T == 0 ? a : offset.T == 1 ? b : null,
                        offset.T == 0 ? -dx : dx, offset.T == 0 ? -dz : dz));
                }
                var outgoing = continuing.ToLookup(c => c.Start);
                bool ContinuesStraight((double, double, double) start, double dx, double dz)
                {
                    var pending = new Stack<((double, double, double) Previous, (double, double, double) Current, double X, double Z)>();
                    var visited = new HashSet<(double, double, double)>();
                    pending.Push((start, start, dx, dz));
                    while (pending.Count > 0)
                    {
                        var (previous, current, x, z) = pending.Pop();
                        if (!visited.Add(current)) continue;
                        var terminal = current != start;
                        foreach (var c in outgoing[current])
                        {
                            if (c.End == previous || (current == start && c.T == 0)) continue;
                            terminal = false;
                            if (x * c.X + z * c.Z < Cos15Degrees) continue;
                            var crossesProjection = c.T > 0 && c.T < 1;
                            pending.Push((current, c.End, crossesProjection ? c.X : x, crossesProjection ? c.Z : z));
                        }
                        if (terminal) return true;
                    }
                    return false;
                }

                approaches.RemoveAll(p => p.Endpoint is { } end && ContinuesStraight(end, p.Dx, p.Dz));
                for (var i = 0; i < approaches.Count; i++)
                {
                    var offset = approaches[i];
                    for (var j = 0; j < i; j++)
                    {
                        var other = approaches[j];
                        var dot = offset.X * other.X + offset.Z * other.Z;
                        if (dot <= Cos120Degrees * offset.Distance * other.Distance) return (best, index, true);
                    }
                }
            }
            return (best, index, false);
        }
    }
}
