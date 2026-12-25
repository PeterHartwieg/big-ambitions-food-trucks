using FoodTrucks.Core.Common;
using Xunit;

namespace FoodTrucks.Core.Tests.Common;

public class LoadWatchTests
{
    [Fact]
    public void A_six_minute_load_that_keeps_progressing_is_slow_and_never_failed()
    {
        var watch = new LoadWatch(100, "stage 0");
        for (var second = 1; second <= 360; second++)
        {
            var verdict = watch.Observe(100 + second, $"stage {second / 30}");
            Assert.Equal(second <= 300 ? LoadVerdict.Loading : LoadVerdict.Slow, verdict);
        }
    }

    [Fact]
    public void A_load_that_never_progresses_is_stuck_right_after_the_old_limit()
    {
        var watch = new LoadWatch(0, "loading");
        for (var second = 1; second <= 300; second++) Assert.Equal(LoadVerdict.Loading, watch.Observe(second, "loading"));
        Assert.Equal(LoadVerdict.Stuck, watch.Observe(301, "loading"));
    }

    [Fact]
    public void A_load_that_stops_progressing_later_is_slow_and_then_stuck()
    {
        var watch = new LoadWatch(0, "first");
        for (var second = 1; second < 250; second++) watch.Observe(second, "first");
        for (var second = 250; second <= 550; second++)
            Assert.Equal(second <= 300 ? LoadVerdict.Loading : LoadVerdict.Slow, watch.Observe(second, "second"));
        Assert.Equal(LoadVerdict.Stuck, watch.Observe(551, "second"));
    }

    [Fact]
    public void A_load_that_changes_forever_ends_at_the_hard_limit()
    {
        var watch = new LoadWatch(0, "0");
        for (var second = 1; second <= 1800; second++)
            Assert.NotEqual(LoadVerdict.OverLimit, watch.Observe(second, (second % 2).ToString()));
        Assert.Equal(LoadVerdict.OverLimit, watch.Observe(1801, "0"));
    }

    [Fact]
    public void One_frozen_frame_is_not_mistaken_for_a_stuck_load()
    {
        var watch = new LoadWatch(0, "activating");
        watch.Observe(1, "activating");
        Assert.Equal(LoadVerdict.Slow, watch.Observe(400, "activating"));
        Assert.Equal(6, watch.QuietSeconds);
        Assert.Equal(LoadVerdict.Slow, watch.Observe(401, "activated"));
        Assert.Equal(0, watch.QuietSeconds);
    }

    [Fact]
    public void Slow_frames_without_progress_still_end_as_stuck()
    {
        var watch = new LoadWatch(0, "loading");
        var second = 0;
        while (second < 1000 && watch.Verdict != LoadVerdict.Stuck) watch.Observe(second += 10, "loading");
        Assert.Equal(610, second);
    }

    [Fact]
    public void A_menu_step_fails_only_when_both_the_step_and_the_progress_are_old()
    {
        var watch = new LoadWatch(0, "unloading");
        for (var second = 1; second <= 121; second++) watch.Observe(second, "unloading");
        Assert.True(watch.StepStuck(121, 0, 120));
        Assert.False(watch.StepStuck(121, 60, 120));
        watch.Observe(122, "menu loaded");
        Assert.False(watch.StepStuck(122, 0, 120));
    }
}
