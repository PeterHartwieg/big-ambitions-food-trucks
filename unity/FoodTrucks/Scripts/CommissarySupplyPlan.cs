#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using Entities;
using FoodTrucks.Core.Commissary;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using Helpers;
using Localizor;
using UI;
using UI.Smartphone.Apps.Contacts;

namespace FoodTrucks
{
    internal static class CommissarySupplyPlan
    {
        private const int LinesShown = 5;

        internal static SupplyForecast? For(SaveState state, string siteId)
        {
            var tables = DemandData.Tables;
            var rules = DemandData.Rules?.Commissary;
            var game = SaveGameManager.Current;
            if (tables == null || rules == null || game == null || Commissary.Uninstalled) return null;
            var here = new HashSet<string>(state.Commissary.Spaces.Where(s => s.CommissaryId == siteId).Select(s => s.VehicleId), StringComparer.Ordinal);
            var vehicles = new List<SupplyVehicle>();
            foreach (var vehicle in game.VehicleInstances.Where(v => v != null && here.Contains(v.id)))
            {
                var saved = StreetSales.Find(state, vehicle.id);
                if (saved == null) continue;
                vehicles.Add(SupplyVehicle.Of(tables, saved, FoodTrucksMod.KindOf(vehicle.vehicleTypeName), CargoLimit.Lines(vehicle),
                    saved.Crew.Count(id => HireCrew.Find(id) != null)));
            }
            var now = HireCrew.Now();
            return SupplyForecast.For(state.Commissary, rules, siteId, vehicles, (int)(now / 1440) + 1, (int)(now % 1440),
                item => Commissary.Offer(item, machine: false)?.Box, LogisticsCommissary.TargetsAt(siteId), Commissary.LimitsLifted);
        }

        internal static IReadOnlyList<VehicleWarning> Warnings(SaveState state)
        {
            var warnings = new List<VehicleWarning>();
            foreach (var siteId in state.Commissary.Spaces.Select(s => s.CommissaryId).Distinct(StringComparer.Ordinal))
                if (For(state, siteId) is { } forecast) warnings.AddRange(forecast.Warnings());
            return warnings;
        }

        internal static CommissaryQuote? Quote(SupplyForecast forecast)
        {
            var requests = new List<CommissaryOrderRequest>();
            foreach (var (item, boxes) in forecast.Suggested)
                if (Commissary.Offer(item, machine: false) is { } offer)
                    requests.Add(new CommissaryOrderRequest(item, offer.Box, offer.UnitCents, boxes));
            return requests.Count == 0 ? null : Commissary.QuoteFor(forecast.CommissaryId, requests);
        }

        internal static string Text(SupplyForecast forecast)
        {
            var foods = forecast.RunningOut;
            var lines = foods.Take(LinesShown).Select(f => Notices.Text("foodtrucks:commissary_supply_line", new Dictionary<string, string>
            {
                { "item", LocalizorManager.GetLocalization(f.ItemName, null) },
                { "when", When(f.RunsOutDay!.Value - forecast.Today, f.RunsOutDay.Value) },
                { "perday", Math.Max(1, (int)Math.Round(f.PerDay, MidpointRounding.AwayFromZero)).ToString() },
                { "stock", f.InStock.ToString() },
                { "onboard", f.OnBoard.ToString() },
                { "coming", f.OnTheWay.ToString() }
            })).ToList();
            if (foods.Count > LinesShown) lines.Add(Notices.Counted(foods.Count - LinesShown, "foodtrucks:commissary_supply_more"));
            return string.Join("<br>", lines);
        }

        private static string When(int daysAhead, int day) => daysAhead switch
        {
            0 => Notices.Text("foodtrucks:commissary_supply_today", null),
            1 => Notices.Text("foodtrucks:commissary_supply_tomorrow", null),
            _ => CityPitches.Weekday(day)
        };

        internal static bool OpenContact(string? vehicleId)
        {
            var siteId = SiteOf(vehicleId);
            if (siteId == null) return false;
            var menu = InstanceBehavior<UIs>.Instance.fullMenu;
            menu.ShowApp(AppName.Contacts);
            menu.contactsApp.OpenAppWithContact(Commissary.ContactFor(siteId));
            return true;
        }

        internal static string? SiteOf(string? vehicleId) =>
            FoodTrucksSession.CurrentState?.Commissary.Spaces.FirstOrDefault(s => s.VehicleId == vehicleId)?.CommissaryId;
    }
}
