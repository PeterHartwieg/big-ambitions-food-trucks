using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Fleet;
using Xunit;

namespace FoodTrucks.Core.Tests.Fleet;

public class WorkWindowTests
{
    [Theory]
    [InlineData(false, false, true, 50.0, WorkWindowRefusal.StaleClick)]
    [InlineData(true, true, true, 50.0, WorkWindowRefusal.StaleClick)]
    [InlineData(false, false, false, 0.0, WorkWindowRefusal.StaleClick)]
    [InlineData(true, false, false, 0.0, WorkWindowRefusal.PlayerBusy)]
    [InlineData(true, false, false, 50.0, WorkWindowRefusal.PlayerBusy)]
    [InlineData(true, false, true, 0.0, WorkWindowRefusal.NoEnergy)]
    [InlineData(true, false, true, -1.0, WorkWindowRefusal.NoEnergy)]
    [InlineData(true, false, true, double.NaN, WorkWindowRefusal.NoEnergy)]
    [InlineData(true, false, true, 0.01, WorkWindowRefusal.None)]
    public void RefusalsBeforeMovingThePlayerFollowAFixedPriority(bool open, bool there, bool free, double energy, WorkWindowRefusal expected)
    {
        Assert.Equal(expected, WorkWindow.Before(open, there, free, energy));
    }

    [Theory]
    [InlineData(0.0, true, true, WorkWindowRefusal.NoEnergy)]
    [InlineData(10.0, false, false, WorkWindowRefusal.WorkNotStarted)]
    [InlineData(10.0, true, false, WorkWindowRefusal.WorkNotStarted)]
    [InlineData(10.0, true, true, WorkWindowRefusal.None)]
    public void StartupIsRecheckedWhenTheWorkPanelOpens(double energy, bool shown, bool started, WorkWindowRefusal expected)
    {
        Assert.Equal(expected, WorkWindow.AtStart(energy, shown, started));
    }

    [Fact]
    public void EveryRefusalHasItsOwnNoticeAndZeroEnergyUsesTheNativeKey()
    {
        var refusals = Enum.GetValues(typeof(WorkWindowRefusal)).Cast<WorkWindowRefusal>().Where(r => r != WorkWindowRefusal.None).ToList();
        var keys = refusals.Select(WorkWindow.NoticeKey).ToList();
        Assert.Equal(keys.Count, keys.Distinct().Count());
        Assert.Equal("notificationui_notification_insufficient_energy", WorkWindow.NoticeKey(WorkWindowRefusal.NoEnergy));
        Assert.All(refusals.Where(r => r != WorkWindowRefusal.NoEnergy), r => Assert.StartsWith("foodtrucks:notification_work_window_", WorkWindow.NoticeKey(r)));
        Assert.Throws<ArgumentOutOfRangeException>(() => WorkWindow.NoticeKey(WorkWindowRefusal.None));
        Assert.Equal(refusals.Count + 1, Enum.GetValues(typeof(WorkWindowRefusal)).Cast<WorkWindowRefusal>().Select(WorkWindow.Code).Distinct().Count());
    }

    [Fact]
    public void TheQueueSideIsKeptWhenThePlayerFitsThere()
    {
        var tried = new List<int>();
        var choice = WorkWindow.ChooseSide(-1, queueShown: true, side => { tried.Add(side); return SideTry<string>.At("spot" + side); });
        Assert.True(choice.Found);
        Assert.Equal(-1, choice.Side);
        Assert.False(choice.Flipped);
        Assert.Equal("spot-1", choice.Spot);
        Assert.Equal(new[] { -1 }, tried);
    }

    [Fact]
    public void TheOppositeSideIsTriedAndAShownQueueFlips()
    {
        var choice = WorkWindow.ChooseSide(1, queueShown: true, side => side == 1 ? SideTry<string>.Refused(WorkWindowRefusal.NoSafeSpot) : SideTry<string>.At("other"));
        Assert.True(choice.Found);
        Assert.Equal(-1, choice.Side);
        Assert.True(choice.Flipped);
        Assert.Equal("other", choice.Spot);
        Assert.Equal(new[] { 1, -1 }, choice.Tries.Select(t => t.Side));
    }

    [Fact]
    public void WithoutAShownQueueTheOtherSideNeedsNoFlip()
    {
        var choice = WorkWindow.ChooseSide(1, queueShown: false, side => side == 1 ? SideTry<string>.Refused(WorkWindowRefusal.Unreachable) : SideTry<string>.At("other"));
        Assert.Equal(-1, choice.Side);
        Assert.False(choice.Flipped);
    }

    [Theory]
    [InlineData(WorkWindowRefusal.NoSafeSpot, WorkWindowRefusal.NoSafeSpot, WorkWindowRefusal.NoSafeSpot)]
    [InlineData(WorkWindowRefusal.Unreachable, WorkWindowRefusal.NoSafeSpot, WorkWindowRefusal.Unreachable)]
    [InlineData(WorkWindowRefusal.NoSafeSpot, WorkWindowRefusal.Unreachable, WorkWindowRefusal.Unreachable)]
    public void BothSidesFailingNamesTheMostSpecificReason(WorkWindowRefusal first, WorkWindowRefusal second, WorkWindowRefusal expected)
    {
        var choice = WorkWindow.ChooseSide(0, queueShown: true, side => SideTry<string>.Refused(side == 1 ? first : second));
        Assert.False(choice.Found);
        Assert.False(choice.Flipped);
        Assert.Equal(1, choice.Side);
        Assert.Equal(expected, choice.Refusal);
        Assert.Equal(2, choice.Tries.Count);
    }

    [Fact]
    public void ASideIsOnlyRefusedForPlacementReasons()
    {
        Assert.Throws<ArgumentOutOfRangeException>(() => SideTry<int>.Refused(WorkWindowRefusal.NoEnergy));
        Assert.Throws<ArgumentOutOfRangeException>(() => SideTry<int>.Refused(WorkWindowRefusal.None));
    }

    [Theory]
    [InlineData(0.79, 0.0, 0.0, 0.0, SpotRejection.None)]
    [InlineData(0.789, 0.0, 0.0, 0.0, SpotRejection.Geometry)]
    [InlineData(0.78, 0.0, 0.0, 0.0, SpotRejection.Geometry)]
    [InlineData(1.5, 0.0, 0.0, 0.0, SpotRejection.None)]
    [InlineData(1.51, 0.0, 0.0, 0.0, SpotRejection.Geometry)]
    [InlineData(1.0, 0.35, 0.0, 0.0, SpotRejection.None)]
    [InlineData(1.0, -0.36, 0.0, 0.0, SpotRejection.Geometry)]
    [InlineData(1.0, 0.0, 0.5, 0.0, SpotRejection.None)]
    [InlineData(1.0, 0.0, -0.51, 0.0, SpotRejection.Height)]
    [InlineData(1.0, 0.0, 0.0, 3.0, SpotRejection.None)]
    [InlineData(1.0, 0.0, 0.0, 3.01, SpotRejection.Geometry)]
    [InlineData(double.NaN, 0.0, 0.0, 0.0, SpotRejection.Geometry)]
    public void TheWorkerStripBehindTheCounterHasFixedBoundaries(double behind, double along, double rise, double fromWanted, SpotRejection expected)
    {
        Assert.Equal(0.8, WorkWindow.Clearance(0.3), 6);
        Assert.Equal(expected, WorkWindow.Spot(behind, along, rise, fromWanted, WorkWindow.Clearance(0.3)));
    }

    private static GroundFacts PlayerOnly() => new GroundFacts
    {
        AllowPlayerOnly = true, LanesKnown = true, HasSurface = true, Clearance = 0.6, AgentRadius = 0.3,
    };

    [Fact]
    public void AnAlignedNpcPointIsPedestrianGround()
    {
        var facts = new GroundFacts { NpcFlat = 0.1, NpcRise = -0.3, NpcNearby = true };
        Assert.Equal((WorkGround.Pedestrian, GroundRejection.None), WorkWindow.Ground(facts));
    }

    [Theory]
    [InlineData(0.11, 0.0)]
    [InlineData(0.0, 0.31)]
    public void AMisalignedNpcPointIsRefusedEvenWithPlayerOnlyAllowed(double flat, double rise)
    {
        var facts = PlayerOnly();
        facts.NpcFlat = flat;
        facts.NpcRise = rise;
        facts.NpcNearby = true;
        Assert.Equal(((WorkGround?)null, GroundRejection.NpcAlignment), WorkWindow.Ground(facts));
    }

    [Fact]
    public void ThePavementEdgeIsNotTreatedAsAMissingNpcMesh()
    {
        var facts = PlayerOnly();
        facts.NpcNearby = true;
        Assert.Equal(((WorkGround?)null, GroundRejection.NpcAlignment), WorkWindow.Ground(facts));
    }

    [Fact]
    public void StreetsAreRefusedBeforeAnyMeshEvidence()
    {
        var facts = new GroundFacts { Street = "parking lane", NpcFlat = 0, NpcRise = 0, NpcNearby = true };
        Assert.Equal(((WorkGround?)null, GroundRejection.Street), WorkWindow.Ground(facts));
        var open = PlayerOnly();
        open.Street = "Crosswalk trigger";
        Assert.Equal(((WorkGround?)null, GroundRejection.Street), WorkWindow.Ground(open));
    }

    [Fact]
    public void PlayerOnlyGroundNeedsPositivePedestrianEvidence()
    {
        Assert.Equal((WorkGround.PlayerOnly, GroundRejection.None), WorkWindow.Ground(PlayerOnly()));

        var crew = PlayerOnly();
        crew.AllowPlayerOnly = false;
        Assert.Equal(((WorkGround?)null, GroundRejection.NpcAlignment), WorkWindow.Ground(crew));

        var lanes = PlayerOnly();
        lanes.LanesKnown = false;
        Assert.Equal(((WorkGround?)null, GroundRejection.NoLaneData), WorkWindow.Ground(lanes));

        var nothing = PlayerOnly();
        nothing.HasSurface = false;
        Assert.Equal(((WorkGround?)null, GroundRejection.NoSurface), WorkWindow.Ground(nothing));

        var tight = PlayerOnly();
        tight.Clearance = 0.29;
        Assert.Equal(((WorkGround?)null, GroundRejection.Clearance), WorkWindow.Ground(tight));

        var unknown = PlayerOnly();
        unknown.Clearance = null;
        Assert.Equal(((WorkGround?)null, GroundRejection.Clearance), WorkWindow.Ground(unknown));

        var exact = PlayerOnly();
        exact.Clearance = 0.3;
        Assert.Equal((WorkGround.PlayerOnly, GroundRejection.None), WorkWindow.Ground(exact));
    }

    [Fact]
    public void AnAttemptGivesExactlyOneNotice()
    {
        var attempt = new WorkWindowAttempt("cart");
        Assert.Equal("pending", attempt.Outcome);
        Assert.Equal("foodtrucks:notification_work_window_no_spot", attempt.Fail(WorkWindowRefusal.NoSafeSpot));
        Assert.Null(attempt.Fail(WorkWindowRefusal.MoveFailed));
        Assert.Null(attempt.Fail(WorkWindowRefusal.WorkNotStarted));
        Assert.False(attempt.Start());
        Assert.Equal("no_safe_spot", attempt.Outcome);
        Assert.Throws<InvalidOperationException>(() => attempt.Place(WorkGround.Pedestrian, 1, false));
    }

    [Fact]
    public void AStartedAttemptGivesNoLaterNotice()
    {
        var attempt = new WorkWindowAttempt("cart");
        Assert.False(attempt.Start());
        attempt.Place(WorkGround.PlayerOnly, -1, flipped: true);
        Assert.Equal("placed", attempt.Outcome);
        Assert.True(attempt.Start());
        Assert.False(attempt.Start());
        Assert.Null(attempt.Fail(WorkWindowRefusal.WorkNotStarted));
        Assert.Equal("working", attempt.Outcome);
        Assert.Equal(WorkGround.PlayerOnly, attempt.Ground);
        Assert.Equal(-1, attempt.Side);
        Assert.True(attempt.Flipped);
        Assert.Throws<ArgumentOutOfRangeException>(() => new WorkWindowAttempt("x").Fail(WorkWindowRefusal.None));
    }

    [Fact]
    public void APlacedAttemptCanStillFailAtStartupOnce()
    {
        var attempt = new WorkWindowAttempt("cart");
        attempt.Place(WorkGround.Pedestrian, 1, false);
        Assert.Equal(WorkWindow.NativeNoEnergyKey, attempt.Fail(WorkWindowRefusal.NoEnergy));
        Assert.Null(attempt.Fail(WorkWindowRefusal.WorkNotStarted));
        Assert.Equal("no_energy", attempt.Outcome);
    }

    [Theory]
    [InlineData(null, true, true)]
    [InlineData(double.NaN, true, false)]
    [InlineData(double.PositiveInfinity, true, false)]
    [InlineData(0.0, true, false)]
    [InlineData(1.75, true, false)]
    [InlineData(3.25, true, false)]
    [InlineData(3.26, true, true)]
    [InlineData(12.0, false, false)]
    public void OnlyBroadRoadPlanesClearOfKnownTrafficCanBeShared(double? distance, bool broad, bool expected)
    {
        Assert.Equal(expected, StreetSurface.SharedGroundPlane(true, distance, broad, false));
    }

    [Fact]
    public void RegionalPlayerHeightsSelectTheUpperRoadPlane()
    {
        Assert.Equal(0, StreetSurface.SurfaceIndex(0.26, new[] { (0.20, true) }));
        Assert.Equal(1, StreetSurface.SurfaceIndex(0.09, new[] { (-0.72, false), (-0.19, true) }));
        Assert.Null(StreetSurface.SurfaceIndex(0.09, new[] { (-0.72, true) }));
        Assert.False(StreetSurface.SharedGroundPlane(false, null, true, false));
    }

    [Theory]
    [InlineData(0.0)]
    [InlineData(0.00009)]
    public void CoplanarRoadWinsInEitherOrder(double difference)
    {
        var road = (10.0, true);
        var pavement = (10.0 + difference, false);
        Assert.Equal(0, StreetSurface.SurfaceIndex(10, new[] { road, pavement }));
        Assert.Equal(1, StreetSurface.SurfaceIndex(10, new[] { pavement, road }));
    }

    [Fact]
    public void SurfaceMustSupportTheCandidate()
    {
        Assert.Equal(1, StreetSurface.SurfaceIndex(10, new[] { (9.9, true), (10.1, false) }));
        Assert.Equal(0, StreetSurface.SurfaceIndex(10, new[] { (9.65, true) }));
        Assert.Null(StreetSurface.SurfaceIndex(10, new[] { (9.64, true), (12.5, true) }));
        Assert.Null(StreetSurface.SurfaceIndex(10, Array.Empty<(double, bool)>()));
    }

    [Theory]
    [InlineData(4)]
    [InlineData(6)]
    public void OpposingApproachesSurroundTJunctionInEitherOrder(double north)
    {
        var segments = new List<((double, double, double), (double, double, double))>
        {
            ((0, 0, north), (0, 0, 20)),
            ((6, 0, 0), (20, 0, 0)),
            ((-6, 0, 0), (-20, 0, 0)),
        };
        Assert.True(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
        segments.Reverse();
        Assert.True(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
    }

    [Fact]
    public void TurnLinkPreservesOpposingTJunctionApproachesInEitherOrder()
    {
        var segments = new List<((double, double, double), (double, double, double))>
        {
            ((-4, 0, 0), (-20, 0, 0)),
            ((9, 0, 0), (20, 0, 0)),
            ((0, 0, 5), (0, 0, 20)),
            ((9, 0, 0), (0, 0, 5)),
        };
        Assert.True(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
        segments.Reverse();
        Assert.True(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
    }

    [Theory]
    [InlineData(3, 6, 2)]
    [InlineData(4, 6, 2)]
    [InlineData(9, 6, 2)]
    [InlineData(9, 8.5, 4.25)]
    public void QuarterTurnPreservesOpposingJunctionApproaches(int count, double radius, double x)
    {
        var segments = new List<((double, double, double), (double, double, double))>
        {
            ((-5, 0, 0), (-20, 0, 0)),
            ((radius, 0, 0), (20, 0, 0)),
            ((0, 0, radius), (0, 0, 20)),
        };
        var previous = (radius, 0d, 0d);
        for (var i = 1; i <= count; i++)
        {
            var angle = i * Math.PI / (2 * count);
            var next = i == count ? (0d, 0d, radius) : (radius - radius * Math.Sin(angle), 0d, radius - radius * Math.Cos(angle));
            segments.Add((previous, next));
            previous = next;
        }
        Assert.True(LaneGeometry.Nearest((x, 0, -2.5), segments)!.Value.Surrounded);
    }

    [Fact]
    public void CornerBeyondStraightPavementDoesNotSurroundIt()
    {
        foreach (var joints in new[] { new[] { -20, 0, 16 }, new[] { -20, -16, -12, -8, -4, 0, 4, 8, 12, 16 } })
        {
            var segments = new List<((double, double, double), (double, double, double))>
            {
                ((16, 0, 0), (16, 0, 10)),
                ((16, 0, 10), (16, 0, 30)),
            };
            for (var i = 1; i < joints.Length; i++)
                segments.Add(((joints[i - 1], 0, 0), (joints[i], 0, 0)));
            Assert.False(LaneGeometry.Nearest((8, 0, -3.5), segments)!.Value.Surrounded);
            segments.AddRange(segments.Select(s => (s.Item2, s.Item1)).ToArray());
            Assert.False(LaneGeometry.Nearest((8, 0, -3.5), segments)!.Value.Surrounded);
        }
    }

    [Fact]
    public void DistantTurnsAtBothEndsOfStraightPavementDoNotSurroundIt()
    {
        var segments = new List<((double, double, double), (double, double, double))>
        {
            ((-20, 0, 20), (-20, 0, 3.65)),
            ((-20, 0, 3.65), (-7.35, 0, 3.65)),
            ((-7.35, 0, 3.65), (7.35, 0, 3.65)),
            ((7.35, 0, 3.65), (20, 0, 3.65)),
            ((20, 0, 3.65), (20, 0, 20)),
        };
        foreach (var x in new[] { -8, -1, 0, 1, 8 })
            Assert.False(LaneGeometry.Nearest((x, 0, 0), segments)!.Value.Surrounded);
    }

    [Fact]
    public void GradualFourteenDegreeBendAlongsidePavementDoesNotSurroundIt()
    {
        var segments = new List<((double, double, double), (double, double, double))>
        {
            ((-12, 0, 5.5), (-8, 0, 4.5)),
            ((-8, 0, 4.5), (-4, 0, 4)),
            ((-4, 0, 4), (4, 0, 4)),
            ((4, 0, 4), (8, 0, 4.5)),
            ((8, 0, 4.5), (12, 0, 5.5)),
        };
        Assert.False(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
    }

    [Theory]
    [InlineData(4)]
    [InlineData(5)]
    public void SegmentedRoadAlongsidePavementDoesNotSurroundIt(double outerZ)
    {
        var segments = new List<((double, double, double), (double, double, double))>
        {
            ((-12, 0, outerZ), (-8, 0, 4)),
            ((-8, 0, 4), (8, 0, 4)),
            ((8, 0, 4), (12, 0, outerZ)),
            ((-8, 5, -4), (8, 5, -4)),
        };
        Assert.False(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
        segments.Add(((-8, 0, -6), (8, 0, -6)));
        Assert.True(LaneGeometry.Nearest((0, 0, 0), segments)!.Value.Surrounded);
    }

    [Fact]
    public void LaneDistanceIgnoresSegmentsAtAnotherLevel()
    {
        var segments = new List<((double X, double Y, double Z) A, (double X, double Y, double Z) B)>
        {
            ((0, 0, 0), (10, 0, 0)),
            ((0, 8, 5), (10, 8, 5)),
        };
        var below = LaneGeometry.Nearest((5, 7.8, 1), segments);
        Assert.NotNull(below);
        Assert.Equal(1, below!.Value.Segment);
        Assert.Equal(4.0, below.Value.Distance, 6);
        var level = LaneGeometry.Nearest((5, 0.2, 1), segments);
        Assert.Equal(0, level!.Value.Segment);
        Assert.Equal(1.0, level.Value.Distance, 6);
        Assert.Null(LaneGeometry.Nearest((5, 4, 1), segments));
        Assert.Null(LaneGeometry.Nearest((5, 0, 1), new List<((double, double, double), (double, double, double))>()));
        var ramp = new List<((double X, double Y, double Z) A, (double X, double Y, double Z) B)> { ((0, 0, 0), (10, 10, 0)) };
        Assert.Equal(0.5, LaneGeometry.Nearest((5, 5, 0.5), ramp)!.Value.Distance, 6);
        Assert.Equal(Math.Sqrt(6.5), LaneGeometry.Nearest((1, 5, 0.5), ramp)!.Value.Distance, 6);
        var point = new List<((double X, double Y, double Z) A, (double X, double Y, double Z) B)> { ((2, 0, 2), (2, 0, 2)) };
        Assert.Equal(Math.Sqrt(2), LaneGeometry.Nearest((1, 0, 1), point)!.Value.Distance, 6);
    }
}
