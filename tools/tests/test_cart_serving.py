"""Exercise the real cart adapter against controlled navigation, without Unity or game assemblies."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]


class CartServingTests(unittest.TestCase):
    def test_open_for_business_leaves_the_stance_to_cart_serving(self):
        text = (ROOT / 'unity/FoodTrucks/Scripts/CartSelling.cs').read_text()
        body = text[text.index('private void Open(VehicleController controller)'):text.index('internal static string? PitchProblem(')]
        self.assertIn('cartServing.OpenedByPlayer(controller, kind);', body)
        self.assertNotIn('cartServing.Release(', body)
        self.assertNotIn('cartServing.Open(', body)

    def test_placement_fallback_hold_and_release(self):
        with tempfile.TemporaryDirectory(prefix='ft-cart-serving-') as folder:
            root = Path(folder)
            major = subprocess.check_output(['dotnet', '--version'], text=True).split('.')[0]
            source = escape(str(ROOT / 'unity/FoodTrucks/Scripts/CartServing.cs'))
            ground = escape(str(ROOT / 'unity/FoodTrucks/Scripts/CartGroundPlacement.cs'))
            stance = escape(str(ROOT / 'Core/Fleet/CartStance.cs'))
            world = escape(str(ROOT / 'unity/FoodTrucks/Scripts/CartStanceWorld.cs'))
            window = escape(str(ROOT / 'Core/Fleet/WorkWindow.cs'))
            hatch = escape(str(ROOT / 'Core/Fleet/HatchSide.cs'))
            queue = (ROOT / 'unity/FoodTrucks/Scripts/CartQueueView.cs').read_text()
            visible = queue[queue.index('internal static void Visible('):queue.index('public static IReadOnlyList<Vector3>? PlacesOf(')]
            street = queue[queue.index('internal static string? OnStreet('):queue.index('internal static bool CrossesRoad(')]
            legality = (ROOT / 'unity/FoodTrucks/Scripts/Legality.cs').read_text()
            lanes = (ROOT / 'unity/FoodTrucks/Scripts/HatchCheck.cs').read_text()
            lanes = (lanes[lanes.index('internal sealed class TrafficLanes'):lanes.index('        public float? Distance(')]
                     + lanes[lanes.index('        private List<((double'):lanes.index('        public (Vector3 Point, Vector3 Direction)? Nearest')]
                     + lanes[lanes.index('        public bool Known'):lanes.rindex('}')])
            reach = escape(str(ROOT / 'Core/Fleet/LaneReach.cs'))
            parking = legality[legality.index('public static bool InParkingArea'):legality.index('public const float WheelBoxHalfWidth')]
            surface = legality[legality.index('private static readonly RaycastHit[] surfaceHits'):legality.index('public static bool RoadBelow(')]
            (root / 'Harness.csproj').write_text(f'''<Project Sdk="Microsoft.NET.Sdk">
<PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net{major}.0</TargetFramework>
<ImplicitUsings>enable</ImplicitUsings><Nullable>enable</Nullable><NuGetAudit>false</NuGetAudit></PropertyGroup>
<ItemGroup><Compile Include="{reach}" /><Compile Include="{hatch}" /><Compile Include="{source}" Link="CartServing.cs" /><Compile Include="{ground}" Link="CartGroundPlacement.cs" /><Compile Include="{stance}" Link="CartStance.cs" /><Compile Include="{world}" Link="CartStanceWorld.cs" /><Compile Include="{window}" Link="WorkWindow.cs" /></ItemGroup></Project>''')
            (root / 'Program.cs').write_text(HARNESS.replace('VISIBLE_METHOD', visible).replace('STREET_METHODS', street).replace('SURFACE_METHODS', parking + surface).replace('LANE_METHODS', lanes))
            built = subprocess.run(['dotnet', 'build', str(root / 'Harness.csproj'), '--nologo', '-v:q',
                                    '-m:1', '-nr:false', '-p:UseSharedCompilation=false'],
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = subprocess.run(['dotnet', str(root / f'bin/Debug/net{major}.0/Harness.dll')],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn('PASS: cart serving pavement, reachable placements, fallback, idle hold and release', ran.stdout)


HARNESS = r'''
using UnityEngine;
using UnityEngine.AI;
using Helpers;
using FoodTrucks;
using FoodTrucks.Core.Fleet;

namespace UnityEngine {
    public class Object { public static int Destroyed; public static void Destroy(Object value) => Destroyed++; }
    public class GameObject : Object { public int layer; public Transform transform = new(); public GameObject(string name) {} }
    public class Transform : System.Collections.Generic.IEnumerable<Transform> {
        public string name=""; public Vector3 localPosition;
        public Dictionary<string,Transform> Children=new();
        public Transform? Find(string n)=>Children.GetValueOrDefault(n);
        public IEnumerator<Transform> GetEnumerator()=>Children.Values.GetEnumerator();
        System.Collections.IEnumerator System.Collections.IEnumerable.GetEnumerator()=>GetEnumerator();
        public Vector3 position; public Quaternion rotation; public Vector3 eulerAngles=>new(0,rotation.Yaw*180/MathF.PI,0);
        public Vector3 right => new(MathF.Cos(rotation.Yaw), 0, -MathF.Sin(rotation.Yaw));
        public Vector3 forward => new(MathF.Sin(rotation.Yaw), 0, MathF.Cos(rotation.Yaw));
        public void SetPositionAndRotation(Vector3 p, Quaternion q) { position=p; rotation=q; }
    }
    public struct Vector3 {
        public float x, y, z;
        public Vector3(float x, float y, float z) { this.x=x; this.y=y; this.z=z; }
        public static Vector3 down => new(0,-1,0); public static Vector3 zero => new(); public static Vector3 up => new(0,1,0);
        public float sqrMagnitude => x*x+y*y+z*z;
        public void Normalize() { var n=MathF.Sqrt(sqrMagnitude); if(n>0) { x/=n; y/=n; z/=n; } }
        public static Vector3 operator +(Vector3 a,Vector3 b) => new(a.x+b.x,a.y+b.y,a.z+b.z);
        public static Vector3 operator -(Vector3 a,Vector3 b) => new(a.x-b.x,a.y-b.y,a.z-b.z);
        public static Vector3 operator *(Vector3 a,float b) => new(a.x*b,a.y*b,a.z*b);
        public static float Dot(Vector3 a,Vector3 b) => a.x*b.x+a.y*b.y+a.z*b.z;
        public static float Distance(Vector3 a,Vector3 b) => MathF.Sqrt((a-b).sqrMagnitude);
        public static Vector3 Cross(Vector3 a,Vector3 b) => new(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x);
    }
    public struct Quaternion {
        public float Yaw;
        public static Quaternion LookRotation(Vector3 facing) => new() { Yaw=MathF.Atan2(facing.x,facing.z) };
        public static float Angle(Quaternion a,Quaternion b) => MathF.Abs(MathF.IEEERemainder(a.Yaw-b.Yaw,2*MathF.PI))*180/MathF.PI;
    }
    public static class Mathf { public static int FloorToInt(float x)=>(int)Math.Floor(x); public static float Max(float a,float b)=>MathF.Max(a,b); public static float Abs(float n)=>MathF.Abs(n); }
}
namespace UnityEngine.AI {
    public struct NavMeshQueryFilter { public int agentTypeID, areaMask; }
    public struct NavMeshHit { public Vector3 position; public float distance; }
    public enum NavMeshPathStatus { PathComplete, PathPartial, PathInvalid }
    public class NavMeshPath { public NavMeshPathStatus status; }
    public static class NavMesh {
        public static Func<Vector3,float,Vector3?> Ground = (p,r)=>p;
        public static Func<Vector3,float,Vector3?> PedestrianGround = (p,r)=>p;
        public static Func<Vector3,(bool,NavMeshPathStatus)> Route = p=>(true,NavMeshPathStatus.PathComplete);
        public static Func<Vector3,float?> Edge = p=>1f;
        public static bool FindClosestEdge(Vector3 p,out NavMeshHit hit,NavMeshQueryFilter filter) {
            Harness.Check(filter.agentTypeID==42 && filter.areaMask==7,"clearance is measured on the player's mesh");
            var room=Edge(p); hit=new() { position=p, distance=room??0 }; return room.HasValue;
        }
        public static Vector3 Start;
        public static HashSet<NavMeshPath> Paths=new();
        public static List<Vector3> Destinations=new();
        public static bool SamplePosition(Vector3 p,out NavMeshHit hit,float radius,NavMeshQueryFilter filter) {
            Harness.Check((filter.agentTypeID==42 && filter.areaMask==7) ||
                          (filter.agentTypeID==0 && filter.areaMask==-1),"must use actual player or NPC filter");
            var result=filter.agentTypeID==42 ? Ground(p,radius) : PedestrianGround(p,radius);
            hit=new() { position=result??default }; return result.HasValue;
        }
        public static bool CalculatePath(Vector3 start,Vector3 target,NavMeshQueryFilter filter,NavMeshPath path) {
            Harness.Check(filter.agentTypeID==42 && filter.areaMask==7,"path uses the player's mesh");
            Harness.Check(Vector3.Distance(start,Start)<.001f,"path starts at the player's current position");
            Paths.Add(path); Destinations.Add(target);
            var (found,status)=Route(target); path.status=status; return found;
        }
    }
    public class NavMeshAgent {
        public Transform transform = new(); public bool isActiveAndEnabled=true, isOnNavMesh=true, hasPath, pathPending;
        public bool updatePosition=true, updateRotation=true, isStopped;
        public int agentTypeID=42,areaMask=7,Warps; public float radius=.3f; public Vector3 velocity; public bool WarpWorks=true;
        public bool Warp(Vector3 p) { Warps++; if(WarpWorks) transform.position=p; return WarpWorks; }
    }
}
public class NavEvent {
    private event Action? changed; public void AddListener(Action a)=>changed+=a;
    public void RemoveListener(Action a)=>changed-=a; public void Invoke()=>changed?.Invoke();
}
public class ThirdPersonCharacter { public NavMeshAgent navmeshAgent=new(); public Vector3 velocity; }
public class PlayerController {
    public ThirdPersonCharacter Character=new(); public Transform transform=>Character.navmeshAgent.transform;
    public NavEvent PlayerChangedNavigation=new(); public bool hasOnGoalReachedAction; public int Resets;
    public void ResetNavigation() { Resets++; hasOnGoalReachedAction=false; Character.navmeshAgent.hasPath=false; }
}
public class VehicleInstance { public string id="cart"; }
public class VehicleController { public VehicleInstance vehicleInstance=new(); public Transform transform=new(); }
public class Game { public string? ActiveVehicleId; public float Energy=100; }
namespace UnityEngine.SceneManagement { public struct Scene { public string name; } public static class SceneManager { public static Scene GetActiveScene()=>new() { name="HarnessCity" }; } }
public static class SaveGameManager { public static Game? Current=new(); }
public static class BuildingManager { public static bool IsInsideBuilding; }
namespace Parking.UndergroundParking { public static class UndergroundParkingManager { public static bool IsInsideParking; } }
namespace UI.Load { public static class LoadScene { public static bool isLoading; } }
namespace PlayerActivity { public static class PlayerActivityUI { public static bool IsPanelOpen; } }
namespace Helpers {
    public static class PlayerHelper {
        public static PlayerController? PlayerController;
        public static void Teleport(Transform target) { PlayerController!.Character.navmeshAgent.Warp(target.position); PlayerController.transform.rotation=target.rotation; }
    }
}
namespace Extensions {
    public static class NavMeshHelper {
        public static NavMeshQueryFilter NpcNavMeshFilter=>new() { agentTypeID=0,areaMask=-1 };
    }
}
namespace FoodTrucks.Core.Saves {
    public class VehicleState { public bool IsOpen=true; }
    public static class StreetSales { public static VehicleState Vehicle=new(); public static VehicleState Find(object? state,string id)=>Vehicle; }
}
namespace FoodTrucks {
internal static class ServingWork {
        public static bool OwnedSkip;
        public static bool IsSkipping(string id) => OwnedSkip;
        public static void BeforeLeaving(string id) {}
    }
    public static class FoodTrucksSession { public static object CurrentState=new(); }
    public static class CartSelling {
        public static bool Skipping; public static List<string> Notices=new();
        public static void Notify(string key,params (string Key,string Value)[] data)=>Notices.Add(key);
    }
    public static class LayerHelper { public const int RoadsLayerIndex=5, parkingAreaLayerMask=2; }
    public enum QueryTriggerInteraction { Ignore, Collide }
    public record struct Ray(Vector3 origin, Vector3 direction);
    public record struct RaycastHit(Collider collider, Vector3 point);
    public class Collider(string label, bool road, float halfWidth=100) {
        public string name=label;
        public GameObject gameObject=new(label) { layer=road ? 5 : 0 };
        public T? GetComponentInParent<T>() where T:class => null;
        public bool Raycast(Ray ray,out RaycastHit hit,float distance) {
            hit=default;
            if(halfWidth<0) throw new InvalidOperationException();
            return MathF.Abs(ray.origin.x-Physics.Centre.x)<=halfWidth;
        }
    }
    public static class Physics {
        public static bool ParkingArea;
        public static bool CheckSphere(Vector3 p,float radius,int mask,QueryTriggerInteraction trigger) =>
            ParkingArea && mask==2 && trigger==QueryTriggerInteraction.Collide;
        public static Vector3 Centre;
        public static (Collider Surface,float Y)[] Hits=[];
        public static int RaycastNonAlloc(Vector3 origin,Vector3 direction,RaycastHit[] buffer,float distance,int mask,QueryTriggerInteraction triggers) {
            Centre=origin;
            int n=0;
            foreach(var (surface,y) in Hits)
                if(n<buffer.Length && origin.y>=y && origin.y-y<=distance) buffer[n++]=new(surface,new(origin.x,y,origin.z));
            return n;
        }
    }
    public static class Legality {
        public static Func<Vector3,bool> Parking=p=>false;
        public static bool Crossing;
        public static bool InParkingLane(Vector3 p)=>Parking(p);
        public static bool NearCrosswalk(Vector3 p,float radius)=>Crossing;
        SURFACE_METHODS
    }
    public static class TruckWindow {
        public static string? CurrentPhase; public static string? Phase()=>CurrentPhase;
        public static List<VehicleController> Entered=new(); public static void EnterFromOutside(VehicleController c)=>Entered.Add(c);
    }
    public static class WindowCrew { public static void Remove(string id)=>CartQueueView.Shown.Add(id); }
    public static class VehicleDisplays { public static void QueueChanged() {} }
    public class CartQueueView {
        public static CartQueueView instance=new();
        public Dictionary<string,int> statistical=new();
        public Dictionary<string,QueueLine> lines=new();
        public float nextCheck=1;
        public static bool EmptyFlip;
        public static (int Side, Vector3? Window)? Window;
        public static List<int> Flips=new(); public static List<int> Quiet=new(); public static List<string> Shown=new();
        public static bool ThrowAfterQuiet;
        public static (int Side, Vector3? Window)? Statistical(VehicleController controller,int side) {
            instance.statistical["cart"]=side;
            Quiet.Add(side); Window=(side,null); if(ThrowAfterQuiet) throw new InvalidOperationException("layout failed"); return Window;
        }
        VISIBLE_METHOD
        public static void Recheck() {}
        public static (int Side, Vector3? Window)? PrepareServing(VehicleController controller) {
            if(instance.lines.TryAdd("cart",new())) Window=(1,controller.transform.right*1.05f);
            return Window;
        }
        public static (int Side, Vector3? Window)? FlipServing(VehicleController controller,int side) {
            instance.lines["cart"]=new() { IsForced=true };
            Flips.Add(side); Window=(side,EmptyFlip ? null : controller.transform.position+controller.transform.right*(side*1.05f)); return Window;
        }
    }
    public class Waypoint(Vector3 point) {
        public Vector3 position=point;
        public List<int> neighbors=new(), prev=new();
    }
    public class TrafficManager {
        public static TrafficManager Instance=new();
        public static int Reads;
        public static bool HasInstance { get { Reads++; return true; } }
        public static bool IsInitialized;
        public List<Waypoint> Points=new();
        public void Add(Vector3 a,Vector3 b) {
            Points.Add(new(a){neighbors=[Points.Count+1]});
            Points.Add(new(b){prev=[Points.Count-1]});
        }
        public void Lane(Vector3 at,float distance) =>
            Add(at+new Vector3(-60,0,distance),at+new Vector3(60,0,distance));
        public int Scans;
        public bool FailScan;
        public bool FailLookup;
        public Waypoint? GetWaypoint(int i)=>FailLookup ? throw new InvalidOperationException("lookup failed") : i==-1 ? null : Points[i];
        public void GetClosestWaypoint(Vector3 centre,float radius,Func<Waypoint,bool> visit) {
            Scans++;
            if(FailScan) throw new InvalidOperationException();
            foreach(var w in Points) if(Vector3.Distance(centre,w.position)<=radius && visit(w)) break;
        }
    }
    LANE_METHODS
    public class QueueLine {
        public bool IsForced;
        public bool HasPlaces=>CartQueueView.Window?.Window!=null;
        public bool Destroyed;
        public void Destroy(string reason) => Destroyed=true;
        STREET_METHODS
    }
    public static class Log {
        public static List<string> Lines=new(); public static void Info(string s)=>Lines.Add(s);
        public static bool AllowErrors; public static List<string> Errors=new();
        public static void Error(string s) { if(!AllowErrors) throw new Exception(s); Errors.Add(s); }
    }
}
class Harness {
    public static void Check(bool good,string message) { if(!good) throw new Exception(message); }
    static void PlayerOnly() {
        foreach(var yaw in new[]{0f,1.2f,3.1415927f}) {
            var (s,p,c)=Setup(1,yaw); NavMesh.PedestrianGround=(at,r)=>null; TrafficManager.IsInitialized=true;
            s.Open(c); Near(p.transform.position,Behind(c,1),"safe player-only pavement takes the window where the NPC mesh is missing");
            Check(CartServing.LastAttempt!.Ground==FoodTrucks.Core.Fleet.WorkGround.PlayerOnly && CartSelling.Notices.Count==0,"player-only placement recorded");
            Check(CartQueueView.Quiet.SequenceEqual(new[]{1}) && CartQueueView.Flips.Count==0,"a player-only stance keeps customers statistical on its counter side, never a forced visible line");
            Check(Quaternion.Angle(p.transform.rotation,Quaternion.LookRotation(c.transform.right))<.001f,"player-only stance still faces across the counter");
            Check(s.Pending,"attempt pending until the work panel runs"); s.Started(); Check(!s.Pending,"started attempt finished");
            Check(Log.Lines.Any(x=>x.Contains("player-only pavement")) && Log.Lines.Any(x=>x.Contains("player_only ground") && x.Contains("outcome working")),"player-only placement logged");
            s.Release("done");
            Check(CartQueueView.Shown.SequenceEqual(new[]{"cart"}),"ending the stance restores normal queue layout");
        }
        {
            var (s,p,c)=Setup(1,0); NavMesh.PedestrianGround=(at,r)=>Vector3.Dot(at-c.transform.position,c.transform.right)>=-.001f ? at : null;
            TrafficManager.IsInitialized=true; NavMesh.Ground=(at,r)=>Sample(at,r,Behind(c,1),Behind(c,-1));
            NavMesh.Route=at=>Vector3.Distance(at,Behind(c,-1))<.01f ? (true,NavMeshPathStatus.PathPartial) : (true,NavMeshPathStatus.PathComplete);
            s.Open(c);
            Check(CartServing.LastAttempt!.Ground==FoodTrucks.Core.Fleet.WorkGround.PlayerOnly && CartQueueView.Quiet.SequenceEqual(new[]{1}) && CartQueueView.Flips.Count==0,
                "mixed coverage: NPC mesh on the customer side, player-only worker point; no visible line");
            s.Release("done");
        }
        foreach(var failure in new[]{"warp","exception"}) {
            var (s,p,c)=Setup(); NavMesh.PedestrianGround=(at,r)=>null; TrafficManager.IsInitialized=true;
            if(failure=="warp") p.Character.navmeshAgent.WarpWorks=false; else { CartQueueView.ThrowAfterQuiet=true; Log.AllowErrors=true; }
            try { s.Open(c); } finally { CartQueueView.ThrowAfterQuiet=false; Log.AllowErrors=false; }
            Check(failure=="warp" ? Log.Errors.Count==0 : Log.Errors.Count==1 && Log.Errors[0].Contains("layout failed"),"placement exception logged: "+failure);
            Log.Errors.Clear();
            Check(!s.PlayerAt("cart") && CartServing.LastAttempt!.Outcome=="move_failed","failed player-only placement holds no stance: "+failure);
            Check(CartQueueView.Quiet.SequenceEqual(new[]{1}) && CartQueueView.Shown.SequenceEqual(new[]{"cart"}),"a failed player-only placement restores the visible queue: "+failure);
            CartQueueView.Quiet.Clear(); CartQueueView.Shown.Clear(); CartSelling.Notices.Clear();
            p.Character.navmeshAgent.WarpWorks=true; NavMesh.PedestrianGround=(at,r)=>at; NavMesh.Start=p.transform.position;
            s.Open(c);
            Check(s.PlayerAt("cart") && CartServing.LastAttempt!.Ground==FoodTrucks.Core.Fleet.WorkGround.Pedestrian && CartQueueView.Quiet.Count==0,"the next NPC-safe placement keeps the normal visible queue: "+failure);
            s.Release("done");
        }
        foreach(var bad in new[]{"lanes","road","surface","clearance","unknown clearance","pavement edge"}) {
            var (s,p,c)=Setup(); NavMesh.PedestrianGround=(at,r)=>null; TrafficManager.IsInitialized=true;
            switch(bad) {
                case "lanes": TrafficManager.IsInitialized=false; break;
                case "road": Physics.Hits=[(new("RoadGroundPlane",true,2),0)]; break;
                case "surface": Physics.Hits=[]; break;
                case "clearance": NavMesh.Edge=at=>.29f; break;
                case "unknown clearance": NavMesh.Edge=at=>null; break;
                case "pavement edge": NavMesh.PedestrianGround=(at,r)=>r>=1.9f ? at+new Vector3(0,0,1.5f) : null; break;
            }
            Stayed(s,p,c,"player-only ground needs positive evidence: "+bad);
            var reason=bad switch { "lanes"=>"no lane data","road"=>"Roads layer","surface"=>"no ground collider","pavement edge"=>"NPC sample/alignment",_=>"clearance" };
            Check(Log.Lines.Any(x=>x.Contains(reason)),"rejection counted by reason "+reason);
        }
    }
    static void BeforePlacing() {
        foreach(var reason in new[]{"energy","panel","vehicle","hatch","closed"}) {
            var (s,p,c)=Setup(); s.Open(c); var held=p.transform.position; Check(s.PlayerAt("cart"),"first stance held");
            var other=new VehicleController { vehicleInstance=new() { id="other" } }; other.transform.position=new(20,0,0);
            CartSelling.Notices.Clear(); Log.Lines.Clear();
            string key="foodtrucks:notification_work_window_busy";
            switch(reason) {
                case "energy": SaveGameManager.Current!.Energy=0; key="notificationui_notification_insufficient_energy"; break;
                case "panel": PlayerActivity.PlayerActivityUI.IsPanelOpen=true; break;
                case "vehicle": SaveGameManager.Current!.ActiveVehicleId="truck"; break;
                case "hatch": TruckWindow.CurrentPhase="at_hatch"; break;
                case "closed": FoodTrucks.Core.Saves.StreetSales.Vehicle.IsOpen=false; key="foodtrucks:notification_work_window_stale"; break;
            }
            var warps=p.Character.navmeshAgent.Warps; var resets=p.Resets;
            s.Open(other);
            Check(s.PlayerAt("cart") && !s.PlayerAt("other"),"refused before releasing the old stance: "+reason);
            Check(p.Character.navmeshAgent.Warps==warps && p.Resets==resets,"refused before moving the player: "+reason);
            Near(p.transform.position,held,"player not moved: "+reason);
            Check(CartSelling.Notices.SequenceEqual(new[]{key}),"one notice "+key+": "+reason+" got "+string.Join(",",CartSelling.Notices));
            Check(Log.Lines.Count(x=>x.StartsWith("Work the window: other"))==1,"one summary line: "+reason);
            s.Release("done");
        }
        {
            var (s,p,c)=Setup();
            s.Refuse("cart",FoodTrucks.Core.Fleet.WorkWindowRefusal.StaleClick,"closed");
            Check(CartSelling.Notices.SequenceEqual(new[]{"foodtrucks:notification_work_window_stale"}) && CartServing.LastAttempt!.Outcome=="stale_click","stale click refused once");
        }
    }
    static void OpenForBusiness() {
        foreach(var reason in new[]{"energy","panel"}) {
            var (s,p,c)=Setup(); s.Open(c); var held=p.transform.position;
            var other=new VehicleController { vehicleInstance=new() { id="other" } }; other.transform.position=new(20,0,0);
            CartSelling.Notices.Clear();
            if(reason=="energy") SaveGameManager.Current!.Energy=0; else PlayerActivity.PlayerActivityUI.IsPanelOpen=true;
            s.OpenedByPlayer(other,"cart");
            Check(s.PlayerAt("cart") && !s.PlayerAt("other"),"opening a second cart keeps the first stance when the player is unavailable: "+reason);
            Near(p.transform.position,held,"player not moved by Open for business: "+reason);
            Check(CartSelling.Notices.Count==1,"one notice for Open for business: "+reason);
            s.Release("done");
        }
        {
            var (s,p,c)=Setup(); s.Open(c); var truck=new VehicleController { vehicleInstance=new() { id="truck" } };
            s.OpenedByPlayer(truck,"truck");
            Check(!s.PlayerAt("cart") && TruckWindow.Entered.SequenceEqual(new[]{truck}),"a truck hatch still releases the cart stance");
        }
        {
            var (s,p,c)=Setup(); var other=new VehicleController { vehicleInstance=new() { id="other" } };
            s.OpenedByPlayer(other,"cart"); Check(s.PlayerAt("other"),"a free player takes the new cart's window");
            s.Release("done");
        }
    }
    static void Startup() {
        var (s,p,c)=Setup(); s.Open(c); Check(s.PlayerAt("cart") && CartServing.LastAttempt!.Outcome=="placed","placed, waiting for the panel");
        s.StartFailed(FoodTrucks.Core.Fleet.WorkWindowRefusal.WorkNotStarted);
        Check(!s.PlayerAt("cart"),"failed startup clears the attempted stance");
        s.StartFailed(FoodTrucks.Core.Fleet.WorkWindowRefusal.WorkNotStarted);
        Check(CartSelling.Notices.SequenceEqual(new[]{"foodtrucks:notification_work_window_not_started"}),"one startup notice per attempt");
        Check(Log.Lines.Count(x=>x.StartsWith("Work the window: cart"))==1 && Log.Lines.Any(x=>x.Contains("work panel did not start")),"summary logged once with the activity result");
        NavMesh.Start=p.transform.position; s.Open(c); Check(s.PlayerAt("cart"),"a retry after a failed startup places again");
        s.Started(); s.Started();
        Check(CartServing.LastAttempt!.Outcome=="working" && CartSelling.Notices.Count==1,"started attempt gives no notice");
        Check(Log.Lines.Count(x=>x.Contains("outcome working"))==1,"started summary logged once");
        s.StartFailed(FoodTrucks.Core.Fleet.WorkWindowRefusal.NoEnergy);
        Check(!s.PlayerAt("cart") && CartSelling.Notices.Count==1,"a later stop releases without a second notice");
        s.Open(c); SaveGameManager.Current!.Energy=0; s.StartFailed(FoodTrucks.Core.Fleet.WorkWindowRefusal.NoEnergy);
        Check(CartSelling.Notices.Last()=="notificationui_notification_insufficient_energy" && !s.PlayerAt("cart"),"zero energy at startup uses the native notice and clears the stance");
    }
    static void Near(Vector3 a,Vector3 b,string why)=>Check(Vector3.Distance(a,b)<.001f,why);
    static (CartServing,PlayerController,VehicleController) Setup(int side=1,float yaw=0) {
        PlayerHelper.PlayerController=new(); SaveGameManager.Current=new();
        FoodTrucks.Core.Saves.StreetSales.Vehicle=new(); CartSelling.Skipping=false; ServingWork.OwnedSkip=false;
        BuildingManager.IsInsideBuilding=false; TruckWindow.CurrentPhase=null;
        NavMesh.Ground=(p,r)=>p; NavMesh.PedestrianGround=(p,r)=>p;
        NavMesh.Route=p=>(true,NavMeshPathStatus.PathComplete); NavMesh.Paths.Clear(); NavMesh.Destinations.Clear();
        Legality.Parking=p=>false; Legality.Crossing=false; TrafficManager.Reads=0; TrafficManager.Instance=new(); TrafficManager.IsInitialized=false; Physics.ParkingArea=false; Log.Lines.Clear();
        TrafficManager.Instance.Points.Add(new(new(500,0,500)));
        NavMesh.Edge=p=>1f; Physics.Hits=[(new("Pavement",false),0)]; CartSelling.Notices.Clear(); CartQueueView.Flips.Clear();
        CartQueueView.Quiet.Clear(); CartQueueView.Shown.Clear(); TruckWindow.Entered.Clear();
        PlayerActivity.PlayerActivityUI.IsPanelOpen=false;
        PlayerHelper.PlayerController.transform.position=new(2,0,-2); NavMesh.Start=PlayerHelper.PlayerController.transform.position;
        var cart=new VehicleController(); cart.transform.rotation=new() { Yaw=yaw };
        CartQueueView.instance=new(); CartQueueView.instance.lines["cart"]=new();
        CartQueueView.EmptyFlip=false;
        CartQueueView.Window=(side,Window(cart,side));
        return (new(),PlayerHelper.PlayerController,cart);
    }
    // The server and first customer share the counter centre, independent of the corner register.
    const float Along=0f;
    static Vector3 Window(VehicleController c,int side)=>c.transform.position+c.transform.right*(side*1.05f)+c.transform.forward*Along;
    static Vector3 Behind(VehicleController c,int side)=>c.transform.position-c.transform.right*(side*.85f)+c.transform.forward*Along;
    static Vector3? Sample(Vector3 at,float radius,params Vector3[] points)=>points
        .Where(x=>Vector3.Distance(at,x)<=radius).OrderBy(x=>(x-at).sqrMagnitude).Cast<Vector3?>().FirstOrDefault();
    static void Stayed(CartServing s,PlayerController p,VehicleController c,string why,string key="foodtrucks:notification_work_window_no_spot") {
        var position=p.transform.position; var rotation=p.transform.rotation;
        p.hasOnGoalReachedAction=true; p.Character.navmeshAgent.hasPath=true;
        s.Open(c); Near(p.transform.position,position,why);
        Check(p.Resets==0 && p.Character.navmeshAgent.Warps==0,"no navigation reset or warp: "+why);
        Check(p.hasOnGoalReachedAction && p.Character.navmeshAgent.hasPath,"keep original interaction: "+why);
        Check(Quaternion.Angle(p.transform.rotation,rotation)<.001f && !s.PlayerAt("cart"),"no stance: "+why);
        Check(Log.Lines.Any(x=>x.Contains("player left where they stand")),"unavailable spot logged: "+why);
        Check(CartSelling.Notices.SequenceEqual(new[]{key}),"exactly one notice "+key+": "+why+" got "+string.Join(",",CartSelling.Notices));
        Check(CartServing.LastAttempt!.Notice==key && !CartServing.LastAttempt.Placed,"attempt outcome recorded: "+why);
        Check(CartQueueView.Flips.Count==0,"no queue flip when nobody is placed: "+why);
        Check(Log.Lines.Count(x=>x.StartsWith("Work the window: "))==1,"one summary line per attempt: "+why);
        Check(Log.Lines.Any(x=>x.Contains("side right") && x.Contains("side left")),"both counter sides tried: "+why);
    }
    static void Main() {
        foreach(var incomplete in new[]{false,true}) foreach(var elevated in new[]{false,true}) {
            Setup();
            TrafficManager.IsInitialized=true;
            var map=TrafficManager.Instance;
            var point=elevated ? new Vector3(0,4,0) : new Vector3(0,0,29);
            if(incomplete) map.Points.Add(new(new(40,0,40)){neighbors=[-1]});
            map.Lane(point,2);
            var lanes=TrafficLanes.Near(Vector3.zero,30);
            Check(!lanes.Known && lanes.Unavailable==incomplete,"lane outside cart snapshot");
            Check(QueueLine.OnStreet(point,lanes)=="traffic lane / roadside strip","path point rechecks lane coverage");
            Check(map.Scans==1,"path refresh uses city index");
        }
        {
            Setup();
            TrafficManager.IsInitialized=true;
            var map=TrafficManager.Instance;
            map.Points.Clear();
            Physics.Hits=[(new("Broad",true),0)];
            var lanes=TrafficLanes.Near(Vector3.zero,30);
            Check(lanes.Unavailable && QueueLine.OnStreet(Vector3.zero,lanes)=="Roads layer","empty city cannot verify broad pavement");
            map.Lane(Vector3.zero,45);
            lanes=TrafficLanes.Near(Vector3.zero,30);
            Check(!lanes.Unavailable && QueueLine.OnStreet(Vector3.zero,lanes)==null && map.Scans==2,"retry after waypoints load");
        }
        {
            var (s,p,c)=Setup();
            TrafficManager.IsInitialized=true;
            var map=TrafficManager.Instance;
            map.Add(new(-90,0,1),new(90,0,1));
            map.FailLookup=true;
            Physics.Hits=[(new("Broad",true),0)];
            var lanes=TrafficLanes.Near(Vector3.zero,30);
            Check(lanes.Unavailable && lanes.Describe()=="traffic index unreadable: lookup failed","unexpected crossing lookup failure");
            Stayed(s,p,c,"unreadable crossing at origin");
            Check(map.Scans==1,"lookup failure cached per manager");
        }
        foreach(var broken in new[]{-1,99}) {
            Setup();
            TrafficManager.IsInitialized=true;
            var map=TrafficManager.Instance;
            map.Points.Add(new(new(15,0,15)){neighbors=[broken]});
            map.Lane(new(200,0,0),2);
            Check(TrafficLanes.Read(new(-5,0,0),10).Unavailable,"query overlaps incomplete cell");
            Check(TrafficLanes.Near(new(200,0,0),30).Known,"good lanes remain indexed");
            Physics.Hits=[(new("Broad",true),0)];
            var safe=TrafficLanes.Near(new(-35,0,0),30);
            Check(!safe.Unavailable && QueueLine.OnStreet(new(-6,0,0),safe)=="Roads layer","path refresh reports incomplete coverage");
            var local=TrafficLanes.Near(Vector3.zero,30);
            Check(local.Unavailable && !local.Known && QueueLine.OnStreet(Vector3.zero,local)=="Roads layer","incomplete broad plane");
            Check(QueueLine.OnStreet(new(200,0,0),local)=="traffic lane / roadside strip","path leaves incomplete snapshot");
            Check(map.Scans==1,"broken link stays local without rescanning");
        }
        {
            var (s,p,c)=Setup();
            TrafficManager.IsInitialized=true;
            var map=TrafficManager.Instance;
            map.Points.Add(new(new(15,0,15)){neighbors=[-1]});
            map.Lane(Vector3.zero,1);
            var lanes=TrafficLanes.Near(Vector3.zero,30);
            Check(!lanes.Known && lanes.Unavailable && lanes.SurfaceNearest(Vector3.zero,out _)?.Distance==1,"known exclusion in incomplete cell");
            Stayed(s,p,c,"NPC-aligned pavement beside traffic in incomplete cell");
        }
        foreach(var scenario in new[]{"long crossing","ramp","multiple lanes","junction","parking aisle","saturated","unreadable"}) {
            var (s,p,c)=Setup();
            TrafficManager.IsInitialized=true;
            var map=TrafficManager.Instance;
            Physics.Hits=[(new("Broad",true),0)];
            switch(scenario) {
                case "long crossing": map.Lane(Vector3.zero,1); break;
                case "ramp": map.Add(new(-50,-8,1),new(50,8,1)); break;
                case "multiple lanes": map.Lane(Vector3.zero,5); map.Lane(Vector3.zero,-5); break;
                case "junction":
                    map.Add(new(-50,0,0),new(-6,0,0)); map.Add(new(6,0,0),new(50,0,0));
                    map.Add(new(0,0,-50),new(0,0,-6)); map.Add(new(0,0,6),new(0,0,50)); break;
                case "parking aisle": Physics.ParkingArea=true; break;
                case "saturated": Physics.Hits=Enumerable.Repeat((new Collider("Pavement",false),0f),16).Append((new Collider("Road",true),0f)).ToArray(); break;
                case "unreadable": map.FailScan=true; break;
            }
            var nearby=TrafficLanes.Read(new(20,0,0),80).Within(Vector3.zero,30);
            if(scenario=="long crossing" || scenario=="ramp")
                Check(nearby.SurfaceNearest(Vector3.zero,out _)?.Distance==1,"crossing retained: "+scenario);
            if(scenario=="unreadable") Check(nearby.Unavailable,"broken traffic graph fails closed");
            Stayed(s,p,c,scenario);
            if(scenario=="unreadable") Check(map.Scans==1,"unexpected scan failure cached per manager");
            Check(NavMesh.Destinations.Count==0,scenario+" rejected before pathing");
        }
        foreach(var delta in new[]{-.00005f,0f,.00005f}) foreach(var reverse in new[]{true,false}) {
            var (s,p,c)=Setup();
            TrafficManager.IsInitialized=true;
            Physics.Hits=[(new("Pavement",false),0),(new("Broad",true),0),(new("Road",true,2),delta)];
            if(reverse) Array.Reverse(Physics.Hits);
            Check(Legality.Surface(Vector3.zero)==(true,"Road",false),"narrow road wins near tie: "+delta);
            Stayed(s,p,c,"coplanar road takes precedence in both orders");
        }
        foreach(var width in new[]{2f,-1f}) {
            var (s,p,c)=Setup();
            TrafficManager.IsInitialized=true;
            TrafficManager.Instance.Lane(Vector3.zero,8);
            Physics.Hits=[(new("BridgeConnectionGroundPlane",true,width),0)];
            Stayed(s,p,c,"narrow or unreadable road collider with an aligned NPC mesh");
        }
        foreach(var industry in new[]{true,false}) foreach(var npc in new[]{true,false})
        foreach(var (known,lane) in new (bool,float?)[]{(false,null),(true,null),(true,0),(true,3.25f),(true,8)}) {
            var (s,p,c)=Setup();
            var cart=industry ? new Vector3(-1439,.20f,-1068) : new Vector3(-2945.40f,-.19f,-1044.31f);
            var y=industry ? .26f : .09f;
            c.transform.position=cart;
            CartQueueView.Window=null;
            p.transform.position=NavMesh.Start=new(cart.x,y,cart.z+3);
            Physics.Hits=industry ? [(new("BridgeConnectionGroundPlane",true),.20f)]
                                  : [(new("Lower",false),-.72f),(new("RoadGroundPlane (3)",true),-.19f)];
            TrafficManager.IsInitialized=known;
            TrafficManager.Instance.Points.Add(new(Vector3.zero){neighbors=[industry ? 99 : -1]});
            if(lane is float metres) TrafficManager.Instance.Lane(cart,metres);
            else TrafficManager.Instance.Lane(cart,45);
            NavMesh.Ground=(at,r)=>Sample(at,r,new(cart.x-.85f,y,cart.z),new(cart.x+.85f,y,cart.z));
            NavMesh.PedestrianGround=(at,r)=>npc ? at : null;
            if(known && (lane==null || lane==8)) {
                s.Open(c);
                Check(s.PlayerAt("cart") && CartServing.LastAttempt!.Ground==(npc ? WorkGround.Pedestrian : WorkGround.PlayerOnly),"regional ground: "+string.Join(" ",Log.Lines));
                Check(TrafficManager.Instance.Scans==1,"regional placement uses one scan despite distant broken link");
                s.Started();
                Check(Log.Lines.Any(x=>x.Contains("broad plane True") && x.Contains(lane==null ? "lane none nearby" : "lane 8")),"accepted ground evidence logged");
                Check(CartQueueView.Quiet.Count==(npc ? 0 : 1),"only player-only service suppresses the queue");
                s.Release("done");
            } else {
                Stayed(s,p,c,"shared plane in traffic or without same-level lane evidence");
                Check(NavMesh.Destinations.Count==0,"no path to traffic");
            }
        }
        foreach(var side in new[]{1,-1}) foreach(var yaw in new[]{0f,.4f,1.5707964f,3.1415927f,4.712389f,-2.2f}) {
            var (stance,p,c)=Setup(side,yaw); var agent=p.Character.navmeshAgent;
            c.transform.position=new(3.5f,0,-7.25f); NavMesh.Start=p.transform.position;
            CartQueueView.Window=(side,Window(c,side));
            p.hasOnGoalReachedAction=true; agent.hasPath=true;
            stance.Open(c); var expected=Behind(c,side);
            Near(p.transform.position,expected,"behind the cart at the equipment midpoint at every heading");
            Check(MathF.Abs(Vector3.Dot(p.transform.position-c.transform.position,c.transform.forward)-Along)<.001f,"at the counter centre");
            Check(Log.Lines.Any(x=>x.Contains("behind the cart at the equipment centre")),"register placement logged");
            Check(TrafficManager.Reads==1,"lanes read once for placement");
            Check(stance.ServingSide("cart")==side,"ordinary stance holds its side");
            Check(NavMesh.Paths.Count==1 && NavMesh.Destinations.Count==1,"exact point has a complete player path");
            Check(p.Resets==1 && !p.hasOnGoalReachedAction && !agent.hasPath,"old interaction dropped before warp");
            Check(Quaternion.Angle(p.transform.rotation,Quaternion.LookRotation(c.transform.right*side))<.001f,"faces window");
            p.transform.position+=new Vector3(.05f,0,0); p.transform.rotation=default; stance.LateUpdate();
            Near(p.transform.position,expected,"idle nudge held");
            Check(agent.isActiveAndEnabled && agent.updatePosition && agent.updateRotation && !agent.isStopped,"native flags unchanged");
            agent.hasPath=true; p.hasOnGoalReachedAction=true; p.PlayerChangedNavigation.Invoke();
            p.transform.position=new(10,0,10); stance.LateUpdate();
            Near(p.transform.position,new(10,0,10),"click walking is free");
            Check(agent.hasPath && p.hasOnGoalReachedAction && p.Resets==1,"new path and callback preserved");
        }
        // Two fitted general spots use their actual midpoint; one/none and a dedicated fridge use counter centre.
        foreach(var side in new[]{1,-1}) foreach(var yaw in new[]{0f,.65f,1.5707964f,3.1415927f})
        foreach(var count in new[]{0,1,2}) {
            var (s,p,c)=Setup(side,yaw);
            var front=new Transform { localPosition=new(0,.963f,.6f) };
            var rear=new Transform { localPosition=new(0,.963f,-.2f) };
            c.transform.Children["EquipmentFront"]=front; c.transform.Children["EquipmentRear"]=rear;
            c.transform.Children["EquipmentCooler"]=new Transform {localPosition=new(0,.5f,-.32f)};
            c.transform.Children["EquipmentCooler"].Children["fitted"]=new Transform {name="Display_CartDrinksCooler"};
            if(count>0)front.Children["fitted"]=new Transform {name="Display_HotDogRoller"};
            if(count>1)rear.Children["fitted"]=new Transform {name="Display_BurgerStation"};
            var centre=count==2 ? .2f : 0f;
            CartQueueView.Window=(side,c.transform.position+c.transform.right*(side*1.05f)+c.transform.forward*centre);
            s.Open(c);
            Near(p.transform.position,c.transform.position-c.transform.right*(side*.85f)+c.transform.forward*centre,"fitted midpoint or counter fallback");
            Check(Quaternion.Angle(p.transform.rotation,Quaternion.LookRotation(c.transform.right*side))<.01f,"face customers at fitted midpoint");
            if(count==2) { rear.Children.Clear();s.LateUpdate();Check(!s.PlayerAt("cart"),"equipment-centre change releases stale stance"); }
            s.Release("done");
        }
        {
            var (s,p,c)=Setup(); var farther=new Vector3(-2.8f,0,1.1f); var closest=new Vector3(-1.1f,0,.235f);
            var customer=new Vector3(.1f,0,0); var upperFloor=new Vector3(-.85f,.7f,0);
            var safeEnd=new Vector3(0,0,1.07f);
            NavMesh.Ground=(at,r)=>Sample(at,r,customer,upperFloor,farther,closest,safeEnd);
            s.Open(c); Near(p.transform.position,closest,"nearest valid fallback behind takes priority over a safe end");
            Check(Log.Lines.Any(x=>x.Contains("fallback behind the cart")),"fallback logged");
            Check(NavMesh.Paths.Count==1,"reuse one path across the search"); s.Release("done");
        }
        {
            var (s,p,c)=Setup();
            NavMesh.Ground=(at,r)=>Sample(at,r,new Vector3(.85f,0,0));
            s.Open(c);
            s.Started();
            var line=CartQueueView.instance.lines["cart"];
            Check(s.PlayerAt("cart") && line.IsForced && line.HasPlaces,"successful flip has a visible forced queue");
            s.Release("done");
            Check(!s.PlayerAt("cart") && !line.Destroyed && CartQueueView.instance.lines.GetValueOrDefault("cart")==line,
                "normal release keeps the flipped queue");
        }
        foreach(var empty in new[]{true,false})
        foreach(var failure in new[]{"warp","startup","interrupted"}) {
            var (s,p,c)=Setup();
            var original=CartQueueView.PrepareServing(c);
            Check(original?.Side==1 && original?.Window!=null,"crew queue initially visible");
            CartQueueView.EmptyFlip=empty;
            NavMesh.Ground=(at,r)=>Sample(at,r,new Vector3(.85f,0,0));
            p.Character.navmeshAgent.WarpWorks=failure!="warp";
            s.Open(c);
            if(failure!="warp") {
                Check(s.Pending && CartQueueView.Window?.Side==-1 && CartQueueView.instance.lines["cart"].HasPlaces==!empty,"forced queue before startup failure");
                if(failure=="interrupted") {
                    s.Release("activity finished");
                    Check(s.Pending && !s.PlayerAt("cart"),"activity finished before startup failure");
                    if(!empty) Check(CartQueueView.instance.lines["cart"].IsForced,"normal release preserves the populated forced queue");
                }
                s.StartFailed(WorkWindowRefusal.WorkNotStarted);
            }
            Check(!s.PlayerAt("cart") && CartQueueView.Flips.SequenceEqual(new[]{-1}),"failed flip releases stance: "+failure);
            Check(!CartQueueView.instance.lines.ContainsKey("cart"),"failed flip removes the forced queue: "+failure);
            Check(CartQueueView.instance.nextCheck==0 && CartQueueView.PrepareServing(c)?.Side==original?.Side &&
                CartQueueView.instance.lines["cart"].HasPlaces,"crew queue restored after failed flip: "+failure);
        }
        foreach(var shown in new[]{true,false}) {
            var (s,p,c)=Setup(); NavMesh.Ground=(at,r)=>Sample(at,r,new Vector3(.85f,0,0));
            if(!shown) CartQueueView.Window=null;
            s.Open(c); Near(p.transform.position,new(.85f,0,0),"the player takes the other counter side");
            Check(CartQueueView.Flips.SequenceEqual(new[]{-1}),"the queue side follows the player, never under them, shown or not");
            Check(CartServing.LastAttempt!.Flipped==shown && CartServing.LastAttempt.Side==-1,"flip recorded");
            Check(Quaternion.Angle(p.transform.rotation,Quaternion.LookRotation(c.transform.right*-1))<.001f,"faces the flipped queue");
            Check(CartSelling.Notices.Count==0,"no notice when placed");
            s.Started(); CartSelling.Skipping=true; ServingWork.OwnedSkip=true; CartQueueView.Window=null;
            s.LateUpdate();
            Check(s.ServingSide("cart")==-1 && s.ServingSide("other")==null,"work skip holds only the flipped cart side");
            s.Release("done");
            Check(s.ServingSide("cart")==null,"release clears the forced side");
        }
        // A parallel kerb puts the preferred opposite side on the road. Exercise both queue sides and rotated
        // carts, with the player's mesh still covering the road and only the NPC mesh proving pedestrian ground.
        foreach(var side in new[]{1,-1}) foreach(var yaw in new[]{0f,.4f,1.57f,3.14f}) {
            var (s,p,c)=Setup(side,yaw); var outward=c.transform.right*side;
            NavMesh.PedestrianGround=(at,r)=>Vector3.Dot(at-c.transform.position,outward)>=-.001f ? at : null;
            s.Open(c);
            Near(p.transform.position,c.transform.position+outward*.85f,"kerbside cart: the player serves from the pavement, never the road or an end");
            Check(CartQueueView.Flips.SequenceEqual(new[]{-side}) && CartServing.LastAttempt!.Ground==FoodTrucks.Core.Fleet.WorkGround.Pedestrian,"queue flipped off the pavement side");
            Check(!NavMesh.Destinations.Any(at=>Vector3.Dot(at-c.transform.position,outward)<0),"road side never pathed (no lane data for player-only ground)");
            s.Release("done");
        }
        // Positive pedestrian membership does not replace any of the queue's additional road exclusions.
        foreach(var reason in new[]{"parking lane","Crosswalk trigger","Roads layer","traffic lane / roadside strip"}) {
            var (s,p,c)=Setup(); TrafficManager.IsInitialized=true;
            var gap=reason=="traffic lane / roadside strip" ? 3.25f : 8f;
            TrafficManager.Instance.Lane(Vector3.zero,gap);
            TrafficManager.Instance.Lane(Vector3.zero,-gap);
            Legality.Parking=at=>reason=="parking lane";
            Legality.Crossing=reason=="Crosswalk trigger";
            Physics.Hits=[(new("RoadGroundPlane",reason!="traffic lane / roadside strip",reason=="Roads layer" ? 2 : 100),0)];
            NavMesh.PedestrianGround=(at,r)=>null;
            Stayed(s,p,c,"street exclusion: "+reason);
            Check(NavMesh.Destinations.Count==0,"excluded road is rejected before path calculation, also as player-only ground");
            Check(Log.Lines.Any(x=>x.Contains("first street: "+reason)),"first street rejection named: "+reason);
        }
        {
            var (s,p,c)=Setup(); Legality.Parking=at=>MathF.Abs(at.z)<1.2f;
            Stayed(s,p,c,"no end fallback on either side");
        }
        {
            var (s,p,c)=Setup(); var end=new Vector3(.35f,0,1.35f);
            NavMesh.Ground=(at,r)=>Sample(at,r,end);
            Stayed(s,p,c,"no front-end fallback");
        }
        // Exact and nearest fallback points can lie behind a fence. Reject partial/invalid paths and a failed
        // CalculatePath even if it leaves PathComplete in the reused path; take a farther reachable point.
        foreach(var bad in new[]{(true,NavMeshPathStatus.PathPartial),(true,NavMeshPathStatus.PathInvalid),(false,NavMeshPathStatus.PathComplete)}) {
            foreach(var exact in new[]{true,false}) {
                var (s,p,c)=Setup(); var blocked=new Vector3(exact ? -.85f : -1.1f,0,Along); var reachable=new Vector3(-1.5f,0,.285f);
                NavMesh.Ground=(at,r)=>Sample(at,r,blocked,reachable);
                NavMesh.Route=at=>Vector3.Distance(at,blocked)<.01f ? bad : (true,NavMeshPathStatus.PathComplete);
                s.Open(c); Near(p.transform.position,reachable,"complete path required for exact and fallback points: "+bad);
                Check(NavMesh.Destinations.Any(at=>Vector3.Distance(at,blocked)<.01f),"disconnected candidate tested");
                Check(NavMesh.Paths.Count==1,"reuse path after an incomplete calculation");
            }
        }
        foreach(var rejected in new[]{"NPC","NPC snap","player","street","path"}) {
            var (s,p,c)=Setup();
            switch(rejected) {
                case "NPC": NavMesh.PedestrianGround=(at,r)=>null; break;
                case "NPC snap": NavMesh.PedestrianGround=(at,r)=>at+new Vector3(.3f,0,0); break;
                case "player": NavMesh.Ground=(at,r)=>null; break;
                case "street": Legality.Crossing=true; break;
                case "path": NavMesh.Route=at=>(true,NavMeshPathStatus.PathPartial); break;
            }
            Stayed(s,p,c,"all placements fail "+rejected,rejected=="path" ? "foodtrucks:notification_work_window_unreachable" : "foodtrucks:notification_work_window_no_spot");
        }
        {
            var (s,p,c)=Setup(); var blocked=new Vector3(-1.1f,0,0);
            NavMesh.Ground=(at,r)=>Sample(at,r,blocked); NavMesh.Route=at=>(true,NavMeshPathStatus.PathInvalid);
            Stayed(s,p,c,"only ground across a fence is disconnected","foodtrucks:notification_work_window_unreachable");
        }
        foreach(var reason in new[]{"close","walk","path","window","cart","skip","vehicle","session","player","offmesh"}) {
            var (s,p,c)=Setup(); s.Open(c);
            switch(reason) {
                case "close": s.Closed("cart"); break;
                case "walk": p.Character.velocity=new(1,0,0); break;
                case "path": p.Character.navmeshAgent.hasPath=true; break;
                case "window": FoodTrucks.Core.Saves.StreetSales.Vehicle.IsOpen=false; break;
                case "cart": c.transform.position=new(1,0,0); break;
                case "skip": CartSelling.Skipping=true; break;
                case "vehicle": SaveGameManager.Current!.ActiveVehicleId="other"; break;
                case "session": s.Release("session ended"); break;
                case "player": PlayerHelper.PlayerController=new(); break;
                case "offmesh": p.Character.navmeshAgent.isOnNavMesh=false; break;
            }
            s.LateUpdate(); p.Character.velocity=default; p.Character.navmeshAgent.hasPath=false;
            p.transform.position+=new Vector3(.1f,0,0); var here=p.transform.position; s.LateUpdate();
            Near(p.transform.position,here,"release survives later frame: "+reason);
            Check(Log.Lines.Any(x=>x.Contains("stance released")),"release reason logged: "+reason);
        }
        // A cart moved and turned after a stance (pushed elsewhere, re-placed, or a save loaded with it elsewhere): the
        // old stance ends, and opening again places from the cart's live transform, never the old place.
        foreach(var side in new[]{1,-1}) {
            var (s,p,c)=Setup(side,0); s.Open(c); Near(p.transform.position,Behind(c,side),"first placement");
            c.transform.position=new(-12,0,30); c.transform.rotation=new() { Yaw=2.0f }; s.LateUpdate();
            Check(!s.PlayerAt("cart"),"moving the cart ends the stance");
            NavMesh.Start=p.transform.position; CartQueueView.Window=(side,Window(c,side)); s.Open(c);
            Near(p.transform.position,Behind(c,side),"placed again from the moved and turned cart");
            Check(Quaternion.Angle(p.transform.rotation,Quaternion.LookRotation(c.transform.right*side))<.001f,"faces the customers after the move");
        }
        // A behind-the-cart fallback still faces straight across the cart, not at a snapped queue place.
        {
            var (s,p,c)=Setup(); var fallback=new Vector3(-1.2f,0,.3f);
            NavMesh.Ground=(at,r)=>Sample(at,r,fallback); CartQueueView.Window=(1,new Vector3(1.3f,0,-.2f));
            s.Open(c); Near(p.transform.position,fallback,"behind fallback");
            Check(Quaternion.Angle(p.transform.rotation,Quaternion.LookRotation(c.transform.right))<.001f,"behind fallback faces across the cart");
        }
        // A behind-the-cart point far along the cart (an obstacle at the register) must be rejected, avoiding
        // straight out past the cart's end.
        foreach(var side in new[]{1,-1}) {
            var (s,p,c)=Setup(side,.9f); var far=c.transform.position-c.transform.right*(side*.85f)+c.transform.forward*2.5f;
            NavMesh.Ground=(at,r)=>Sample(at,r,far);
            Stayed(s,p,c,"cannot serve far along the cart away from the counter");
        }
        {
            var (s,p,c)=Setup(); p.Character.navmeshAgent.WarpWorks=false; s.Open(c);
            p.transform.position=new(1,0,0); s.LateUpdate(); Near(p.transform.position,new(1,0,0),"failed warp never held");
            Check(Log.Lines.Any(x=>x.Contains("warp to")),"failed warp logged");
            Check(CartSelling.Notices.SequenceEqual(new[]{"foodtrucks:notification_work_window_move_failed"}),"one move-failed notice");
            Check(!s.PlayerAt("cart") && CartServing.LastAttempt!.Outcome=="move_failed","failed warp holds no stance");
        }
        PlayerOnly();
        OpenForBusiness();
        BeforePlacing();
        Startup();
        {
            var (s,p,c)=Setup(); s.Open(c);
            CartSelling.Skipping=true; ServingWork.OwnedSkip=true; s.LateUpdate();
            Check(s.PlayerAt(c.vehicleInstance.id),"owned work skip keeps the serving stance");
            ServingWork.OwnedSkip=false; s.LateUpdate();
            Check(!s.PlayerAt(c.vehicleInstance.id),"unrelated skip releases the serving stance");
        }
        Check(UnityEngine.Object.Destroyed>0,"temporary teleport targets cleaned up");
        Console.WriteLine("PASS: cart serving pavement, reachable placements, fallback, idle hold and release");
    }
}
'''
