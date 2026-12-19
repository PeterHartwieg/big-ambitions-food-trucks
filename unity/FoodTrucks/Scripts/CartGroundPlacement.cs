#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Fleet;
using UnityEngine;
using UnityEngine.AI;

namespace FoodTrucks
{
    internal sealed class PlacementTally
    {
        private readonly Dictionary<string, int> counts = new Dictionary<string, int>();

        public PlacementTally(bool playerOnly = false, string allowedTest = "allowed")
        {
            PlayerOnly = playerOnly;
            AllowedTest = allowedTest;
        }

        public bool PlayerOnly { get; }
        public string AllowedTest { get; }
        public bool Blocked { get; private set; }
        public string? SurfaceDetail { get; set; }
        public string? FirstStreet { get; private set; }

        public WorkWindowRefusal Refusal => Blocked ? WorkWindowRefusal.Unreachable : WorkWindowRefusal.NoSafeSpot;

        public void Add(string test) => counts[test] = counts.TryGetValue(test, out var count) ? count + 1 : 1;

        public void Street(string test, string? detail, Vector3 at)
        {
            Add("street");
            FirstStreet ??= $"{test}{(detail == null ? "" : " (" + detail + ")")} at {at}";
        }

        public void Refused()
        {
            Blocked = true;
            Add(AllowedTest);
        }

        public override string ToString() =>
            (counts.Count == 0 ? "no rejections" : "rejected by " + string.Join(", ", counts.OrderBy(p => p.Key, StringComparer.Ordinal).Select(p => $"{p.Key} {p.Value}"))) +
            (FirstStreet == null ? "" : $"; first street: {FirstStreet}");
    }

    internal static class CartGroundPlacement
    {
        private const float FallbackMetres = (float)WorkWindow.FallbackMetres;
        private const float SampleStep = 0.25f;

        internal static bool IsSafe(Vector3 p, TrafficLanes lanes) =>
            Ground(p, lanes, new PlacementTally(), 0f, Extensions.NavMeshHelper.NpcNavMeshFilter, out _) == WorkGround.Pedestrian;

        private static WorkGround? Ground(Vector3 p, TrafficLanes lanes, PlacementTally tally, float radius, NavMeshQueryFilter filter, out string? detail)
        {
            var facts = new GroundFacts { AllowPlayerOnly = tally.PlayerOnly, AgentRadius = radius, LanesKnown = !lanes.Unavailable };
            facts.Street = QueueLine.OnStreet(p, lanes, out detail, out var hasSurface);
            if (facts.Street == null)
            {
                var npc = Extensions.NavMeshHelper.NpcNavMeshFilter;
                if (NavMesh.SamplePosition(p, out var pedestrian, (float)WorkWindow.NpcSampleMetres, npc))
                {
                    var dx = p.x - pedestrian.position.x;
                    var dz = p.z - pedestrian.position.z;
                    facts.NpcFlat = Math.Sqrt(dx * dx + dz * dz);
                    facts.NpcRise = p.y - pedestrian.position.y;
                    facts.NpcNearby = true;
                }
                else if (tally.PlayerOnly)
                {
                    facts.NpcNearby = NavMesh.SamplePosition(p, out _, (float)WorkWindow.NpcNearbyMetres, npc);
                    if (!facts.NpcNearby)
                    {
                        facts.HasSurface = hasSurface;
                        facts.Clearance = NavMesh.FindClosestEdge(p, out var edge, filter) ? edge.distance : (double?)null;
                    }
                }
            }
            var (ground, why) = WorkWindow.Ground(facts);
            if (why == GroundRejection.Street) tally.Street(facts.Street!, detail, p);
            else if (why != GroundRejection.None) tally.Add(WorkWindow.Describe(why));
            return ground;
        }

        internal static bool Find(Transform cart, int side, float radius, (double X, double Z) preferred,
            NavMeshQueryFilter filter, TrafficLanes lanes, Func<Vector3, bool> allowed,
            out Vector3 spot, out string placement, out bool behindCart) =>
            Find(cart, side, radius, preferred, filter, lanes, allowed, new PlacementTally(), out spot, out placement, out behindCart, out _);

        internal static bool Find(Transform cart, int side, float radius, (double X, double Z) preferred,
            NavMeshQueryFilter filter, TrafficLanes lanes, Func<Vector3, bool> allowed, PlacementTally tally,
            out Vector3 spot, out string placement, out bool behindCart, out WorkGround ground)
        {
            var center = cart.position;
            var outward = CartStanceWorld.Facing(cart, side);
            var forward = CartStanceWorld.Forward(cart);
            var clearance = (float)WorkWindow.Clearance(radius);
            var behind = CartStanceWorld.Point(cart, (-CartStance.Side(side) * Mathf.Max((float)Math.Abs(preferred.X), clearance), preferred.Z));
            behindCart = true;

            WorkGround? Valid(Vector3 p)
            {
                var why = WorkWindow.Spot(Vector3.Dot(center - p, outward), Vector3.Dot(p - behind, forward), p.y - center.y,
                    Vector3.Distance(p, behind), clearance);
                if (why != SpotRejection.None)
                {
                    tally.Add(why == SpotRejection.Height ? "height" : "geometry");
                    return null;
                }
                var found = Ground(p, lanes, tally, radius, filter, out var detail);
                if (found == null) return null;
                if (allowed(p))
                {
                    tally.SurfaceDetail = detail;
                    return found;
                }
                tally.Refused();
                return null;
            }

            if (NavMesh.SamplePosition(behind, out var exact, 0.1f, filter))
            {
                if (Valid(exact.position) is { } exactGround)
                {
                    spot = exact.position;
                    ground = exactGround;
                    placement = "behind the cart at the equipment centre, opposite the queue";
                    return true;
                }
            }
            else tally.Add("mesh sample");
            Vector3? best = null;
            var bestGround = WorkGround.Pedestrian;
            if (NavMesh.SamplePosition(behind, out var nearest, FallbackMetres, filter))
            {
                if (Valid(nearest.position) is { } nearestGround)
                {
                    best = nearest.position;
                    bestGround = nearestGround;
                }
            }
            else tally.Add("mesh sample");
            for (var across = -FallbackMetres; across <= FallbackMetres; across += SampleStep)
            for (var along = -FallbackMetres; along <= FallbackMetres; along += SampleStep)
            {
                var probe = behind + outward * across + forward * along;
                if (!NavMesh.SamplePosition(probe, out var hit, SampleStep, filter))
                {
                    tally.Add("mesh sample");
                    continue;
                }
                if (best.HasValue && (hit.position - behind).sqrMagnitude >= (best.Value - behind).sqrMagnitude) continue;
                if (Valid(hit.position) is { } hitGround)
                {
                    best = hit.position;
                    bestGround = hitGround;
                }
            }
            if (best.HasValue)
            {
                spot = best.Value;
                ground = bestGround;
                placement = "at a fallback behind the cart, opposite the queue";
                return true;
            }
            spot = center;
            ground = WorkGround.Pedestrian;
            placement = "left where they stand";
            return false;
        }
    }
}
