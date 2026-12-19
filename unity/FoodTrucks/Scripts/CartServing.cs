#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using FoodTrucks.Core.Fleet;
using FoodTrucks.Core.Saves;
using Helpers;
using Parking.UndergroundParking;
using PlayerActivity;
using UI.Load;
using UnityEngine;
using UnityEngine.AI;

namespace FoodTrucks
{
    internal sealed class CartServing
    {
        private PlayerController? player;
        private VehicleController? cart;
        private string? vehicleId;
        private int queueSide;
        private Vector3 position;
        private Quaternion rotation;
        private Vector3 cartPosition;
        private Quaternion cartRotation;
        private double workAlong;
        private WorkWindowAttempt? attempt;
        private string? summary;

        internal string? VehicleId => vehicleId;

        internal static WorkWindowAttempt? LastAttempt { get; private set; }

        public bool PlayerAt(string id) => vehicleId == id;

        internal int? ServingSide(string id) => PlayerAt(id) ? queueSide : (int?)null;

        internal bool Pending => attempt != null && !attempt.Finished;

        public void OpenedByPlayer(VehicleController controller, string kind)
        {
            if (kind == "truck")
            {
                Release("another window opened");
                TruckWindow.EnterFromOutside(controller);
            }
            else Open(controller);
        }

        public void Refuse(string id, WorkWindowRefusal why, string detail)
        {
            var trying = Begin(id);
            Fail(trying, why, $"Work the window: {id}: refused before placing ({detail}).");
        }

        public void Open(VehicleController controller)
        {
            var id = controller.vehicleInstance.id;
            var trying = Begin(id);
            var who = PlayerHelper.PlayerController;
            var agent = who?.Character?.navmeshAgent;
            var energy = SaveGameManager.Current?.Energy ?? 0f;
            var busy = Busy(who, agent);
            var before = WorkWindow.Before(StreetSales.Find(FoodTrucksSession.CurrentState, id)?.IsOpen == true, false, busy == null, energy);
            if (before != WorkWindowRefusal.None)
            {
                Fail(trying, before, $"Work the window: {id}: {WorkWindow.Code(before)} before placing ({busy ?? $"energy {energy:F1}"}); " +
                    $"{(vehicleId == null ? "no stance held" : $"stance at {vehicleId} kept")}; player at {who?.transform.position.ToString() ?? "none"}.");
                return;
            }
            Release("another window opened");
            try
            {
                var why = Place(controller, who!, agent!, trying, out var report);
                if (why != WorkWindowRefusal.None) Fail(trying, why, report);
                else summary = report;
            }
            catch (Exception ex)
            {
                Release("placement failed");
                Log.Error("Cart serving: " + ex);
                Fail(trying, WorkWindowRefusal.MoveFailed, $"Work the window: {id}: placement threw {ex.GetType().Name}.");
            }
            if (vehicleId != id) CartQueueView.Visible(id, releaseForced: true);
        }

        private WorkWindowAttempt Begin(string id)
        {
            if (attempt != null && !attempt.Finished && summary != null)
                Log.Info($"{summary}; activity: superseded by a new attempt.");
            attempt = null;
            summary = null;
            var trying = new WorkWindowAttempt(id);
            LastAttempt = trying;
            return trying;
        }

        private static string? Busy(PlayerController? who, NavMeshAgent? agent)
        {
            if (who == null || agent == null) return "no player";
            if (!agent.isActiveAndEnabled || !agent.isOnNavMesh) return $"agent {agent.agentTypeID} mask {agent.areaMask} enabled {agent.isActiveAndEnabled} on mesh {agent.isOnNavMesh}";
            if (!string.IsNullOrEmpty(SaveGameManager.Current?.ActiveVehicleId)) return "in a vehicle";
            if (TruckWindow.Phase() is { } phase) return "at a truck hatch: " + phase;
            if (BuildingManager.IsInsideBuilding || UndergroundParkingManager.IsInsideParking) return "indoors";
            if (CartSelling.Skipping) return "time skip";
            if (LoadScene.isLoading) return "loading";
            if (PlayerActivityUI.IsPanelOpen) return "another activity panel";
            return null;
        }

        private void Fail(WorkWindowAttempt trying, WorkWindowRefusal why, string report)
        {
            var key = trying.Fail(why);
            Log.Info($"{report}; outcome {WorkWindow.Code(why)}; notice {key ?? "none (already told)"}.");
            if (key != null) CartSelling.Notify(key);
        }

        private WorkWindowRefusal Place(VehicleController controller, PlayerController who, NavMeshAgent agent, WorkWindowAttempt trying, out string report)
        {
            var id = controller.vehicleInstance.id;
            var window = CartQueueView.PrepareServing(controller);
            var preferred = CartStance.Side(window?.Side ?? 1);
            var filter = new NavMeshQueryFilter { agentTypeID = agent.agentTypeID, areaMask = agent.areaMask };
            var lanes = TrafficLanes.Near(controller.transform.position, 30f);
            var start = who.transform.position;
            var tallies = new Dictionary<int, PlacementTally>();
            var choice = WorkWindow.ChooseSide(preferred, window != null, side =>
            {
                var tally = tallies[side] = new PlacementTally(playerOnly: true, allowedTest: "path");
                return ServingPoint(controller.transform, side, agent.radius, start, filter, lanes, tally,
                    out var spot, out var placement, out var behindCart, out var ground)
                    ? SideTry<(Vector3 Spot, string Placement, bool BehindCart, WorkGround Ground)>.At((spot, placement, behindCart, ground))
                    : SideTry<(Vector3 Spot, string Placement, bool BehindCart, WorkGround Ground)>.Refused(tally.Refusal);
            });
            var head = $"Work the window: {id} in {Scene()}: cart at {controller.transform.position} heading {controller.transform.eulerAngles.y:F0}, " +
                       $"player from {start} (agent {agent.agentTypeID}, mask {agent.areaMask}, radius {agent.radius:F2}), " +
                       $"queue {(window == null ? "not shown" : window.Value.Side > 0 ? "right" : "left")}, lanes {lanes.Describe()}; " +
                       string.Join("; ", choice.Tries.Select(t => $"side {(t.Side > 0 ? "right" : "left")}: {(t.Found ? "fits" : WorkWindow.Code(t.Refusal))}, {tallies[t.Side]}"));
            if (!choice.Found)
            {
                report = head + "; player left where they stand";
                return choice.Refusal;
            }
            var (spot, placement, behindCart, ground) = choice.Spot;
            var side = choice.Side;
            if (ground == WorkGround.PlayerOnly) window = CartQueueView.Statistical(controller, side) ?? (side, (Vector3?)null);
            else if (side != preferred) window = CartQueueView.FlipServing(controller, side) ?? (side, (Vector3?)null);
            var centre = CartStanceWorld.WorkAlong(controller.transform);
            var look = behindCart && CartStance.FacesAcross(CartStanceWorld.Along(controller.transform, spot), centre)
                ? spot + CartStanceWorld.Facing(controller.transform, side)
                : window?.Window ?? CartStanceWorld.Point(controller.transform, CartStance.Window(side, CartStance.WindowOut, centre));
            var facing = look - spot;
            facing.y = 0f;
            var turn = Quaternion.LookRotation(facing);
            var target = new GameObject("FoodTrucks.CartServingTarget");
            try
            {
                target.transform.SetPositionAndRotation(spot, turn);
                who.ResetNavigation();
                PlayerHelper.Teleport(target.transform);
            }
            finally { UnityEngine.Object.Destroy(target); }
            var surfaceDetail = tallies[side].SurfaceDetail;
            var chosen = $"; chose {(side > 0 ? "right" : "left")} queue side{(choice.Flipped ? " (queue flipped)" : "")}, {WorkWindow.Code(ground)} ground, spot {spot}" +
                         (surfaceDetail == null ? "" : $", {surfaceDetail}");
            if (!agent.isOnNavMesh || Vector3.Distance(who.transform.position, spot) > 0.1f)
            {
                report = head + chosen + $"; player NavMesh warp to {spot} failed (now at {who.transform.position}, on mesh {agent.isOnNavMesh}); no stance held";
                return WorkWindowRefusal.MoveFailed;
            }
            player = who;
            cart = controller;
            vehicleId = id;
            queueSide = side;
            position = spot;
            rotation = turn;
            cartPosition = controller.transform.position;
            cartRotation = controller.transform.rotation;
            workAlong = centre;
            who.Character.velocity = Vector3.zero;
            agent.velocity = Vector3.zero;
            who.PlayerChangedNavigation.AddListener(OnNavigation);
            attempt = trying;
            trying.Place(ground, side, choice.Flipped);
            CartQueueView.Recheck();
            Log.Info($"Cart serving: {id}: player placed {placement} at {spot}, queue on the {(side > 0 ? "right" : "left")}, facing the window at {look}; " +
                     $"{(ground == WorkGround.PlayerOnly ? "player-only pavement (no NPC mesh; sales statistical)" : "pedestrian ground")}, off street, complete player path (agent {filter.agentTypeID}); idle stance held until walking or closing.");
            report = head + chosen + "; warp ok";
            return WorkWindowRefusal.None;
        }

        private static string Scene()
        {
            try { return UnityEngine.SceneManagement.SceneManager.GetActiveScene().name; }
            catch (Exception) { return "unknown scene"; }
        }

        internal static bool ServingPoint(Transform cart, int side, float radius, Vector3 start,
            NavMeshQueryFilter filter, TrafficLanes lanes, PlacementTally tally,
            out Vector3 spot, out string placement, out bool behindCart, out WorkGround ground)
        {
            var path = new NavMeshPath();
            return CartGroundPlacement.Find(cart, side, radius, CartStance.Server(side, along: CartStanceWorld.WorkAlong(cart)), filter, lanes,
                p => NavMesh.CalculatePath(start, p, filter, path) && path.status == NavMeshPathStatus.PathComplete,
                tally, out spot, out placement, out behindCart, out ground);
        }

        internal void Started()
        {
            var trying = attempt;
            attempt = null;
            if (trying == null || !trying.Start()) return;
            Log.Info($"{summary}; activity: work panel running (native state Running); outcome working.");
            summary = null;
        }

        internal void StartFailed(WorkWindowRefusal why)
        {
            var trying = attempt;
            var report = summary;
            attempt = null;
            summary = null;
            if (vehicleId != null) Release(why == WorkWindowRefusal.NoEnergy ? "no energy to work" : "work could not start", releaseForced: true);
            else if (trying != null)
            {
                CartQueueView.Visible(trying.VehicleId, releaseForced: true);
                CartQueueView.Recheck();
            }
            if (trying == null)
            {
                Log.Info($"Cart serving: work at the window did not start ({WorkWindow.Code(why)}); stance cleared.");
                return;
            }
            Fail(trying, why, $"{report ?? $"Work the window: {trying.VehicleId}"}; activity: {(why == WorkWindowRefusal.NoEnergy ? "no energy" : "work panel did not start")}; stance cleared for a retry");
        }

        private void OnNavigation()
        {
            if (vehicleId != null) ServingWork.BeforeLeaving(vehicleId);
            Release("player started walking or interacting");
        }

        public void Closed(string id)
        {
            if (vehicleId == id) Release("the cart closed");
        }

        public void Release(string reason) => Release(reason, releaseForced: false);

        private void Release(string reason, bool releaseForced)
        {
            if (player != null) player.PlayerChangedNavigation.RemoveListener(OnNavigation);
            if (vehicleId != null)
            {
                Log.Info($"Cart serving: {vehicleId}: stance released ({reason}).");
                CartQueueView.Visible(vehicleId, releaseForced);
                CartQueueView.Recheck();
            }
            vehicleId = null;
            queueSide = 0;
            player = null;
            cart = null;
        }

        public void LateUpdate()
        {
            if (vehicleId == null) return;
            try
            {
                var who = player;
                var controller = cart;
                var agent = who?.Character?.navmeshAgent;
                if (who == null || who != PlayerHelper.PlayerController || controller == null || LoadScene.isLoading ||
                    StreetSales.Find(FoodTrucksSession.CurrentState, vehicleId)?.IsOpen != true || (CartSelling.Skipping && !ServingWork.IsSkipping(vehicleId)) ||
                    !string.IsNullOrEmpty(SaveGameManager.Current?.ActiveVehicleId) || BuildingManager.IsInsideBuilding ||
                    UndergroundParkingManager.IsInsideParking || agent == null || !agent.isActiveAndEnabled || !agent.isOnNavMesh ||
                    Vector3.Distance(controller.transform.position, cartPosition) > 0.1f || Quaternion.Angle(controller.transform.rotation, cartRotation) > 1f ||
                    Math.Abs(CartStanceWorld.WorkAlong(controller.transform) - workAlong) > 0.01 ||
                    Vector3.Distance(who.transform.position, position) > 0.5f)
                {
                    Release("window, player or cart moved/changed");
                    return;
                }
                if (agent.hasPath || agent.pathPending || who.hasOnGoalReachedAction || who.Character.velocity.sqrMagnitude > 0.001f)
                {
                    OnNavigation();
                    return;
                }
                if ((who.transform.position - position).sqrMagnitude > 0.0001f && !agent.Warp(position))
                {
                    Release("the serving point is no longer walkable");
                    return;
                }
                agent.velocity = Vector3.zero;
                who.transform.rotation = rotation;
            }
            catch (Exception ex)
            {
                Release("stance failed");
                Log.Error("Cart serving: " + ex);
            }
        }
    }
}
