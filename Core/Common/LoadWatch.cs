using System;

namespace FoodTrucks.Core.Common
{
    public enum LoadVerdict
    {
        Loading,
        Slow,
        Stuck,
        OverLimit,
    }

    public sealed class LoadWatch
    {
        public const double SlowAfterSeconds = 300;
        public const double StuckAfterSeconds = 300;
        public const double HardLimitSeconds = 1800;
        public const double LongestQuietFrameSeconds = 5;

        private readonly double started;
        private double seen;
        private string progress;

        public LoadWatch(double now, string progress)
        {
            started = now;
            seen = now;
            this.progress = progress;
        }

        public double QuietSeconds { get; private set; }
        public LoadVerdict Verdict { get; private set; } = LoadVerdict.Loading;

        public LoadVerdict Observe(double now, string current)
        {
            if (current != progress)
            {
                progress = current;
                QuietSeconds = 0;
            }
            else QuietSeconds += Math.Min(Math.Max(0, now - seen), LongestQuietFrameSeconds);
            seen = now;
            var elapsed = now - started;
            Verdict = elapsed > HardLimitSeconds ? LoadVerdict.OverLimit
                : QuietSeconds > StuckAfterSeconds ? LoadVerdict.Stuck
                : elapsed > SlowAfterSeconds ? LoadVerdict.Slow
                : LoadVerdict.Loading;
            return Verdict;
        }

        public bool StepStuck(double now, double stepStarted, double limit) => now - stepStarted > limit && QuietSeconds > limit;
    }
}
