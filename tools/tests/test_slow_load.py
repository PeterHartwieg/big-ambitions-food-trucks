"""Run the bridge's own load follower on a simulated clock."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'unity/FoodTrucks/Scripts/TestBridgeCommands.cs'
FIRST = '        internal static string? LoadTarget { get; private set; }'
LAST = '        internal const string NewGameCharacter'

STUBS = '''#nullable enable
using System;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using FoodTrucks.Core.Common;
using Newtonsoft.Json.Linq;
using UI.Load;
using UnityEngine.SceneManagement;
namespace UnityEngine { static class Time { public static float realtimeSinceStartup; } }
namespace UnityEngine.SceneManagement {
 struct Scene { public string name; public bool isLoaded; }
 static class SceneManager { public static int sceneCount = 1; public static Scene GetSceneAt(int i) => new Scene { name = "MainScene" }; }
}
namespace UI.Elements { class Slider { public float value; } class ProgressBar { public Slider slider = new Slider(); } }
namespace Localizor.LanguageChangeEvent { class TextLocalizationComponent { public string? Key; } }
namespace UI.Load {
 class LoadingScreen {
  public UI.Elements.ProgressBar progressBar = new UI.Elements.ProgressBar();
  public Localizor.LanguageChangeEvent.TextLocalizationComponent loadingText = new Localizor.LanguageChangeEvent.TextLocalizationComponent();
 }
}
static class InstanceBehavior<T> where T : class { public static T? Instance; public static bool IsInitialized => Instance != null; }
static class AccessTools { public static FieldInfo? Field(Type type, string name) => type.GetField(name); }
class Save { public string SaveGameName = ""; public int Day; }
static class SaveGameManager { public static Save? Current; }
static class GameManager { public static bool isCitySceneBeingUnloaded; }
static class TransitionToSave { public static bool saveGameLoadErrored; }
static class FoodTrucksSession { public static int Attaches; }
static class Log { public static List<string> Lines = new List<string>(); public static void Info(string s) => Lines.Add(s); public static void Error(string s) => Lines.Add(s); }
class Pump { public void StartCoroutine(IEnumerator e) { } }
static class TestBridgePump { public static Pump? Instance; }
static class Bridge {
 private const float NewGameSeconds = 600f;
 private static bool newGame, doomedLoad;
 private static string? newGameStep;
 private static string scene = "loading";
 private static string Scene() => scene;
 private static string Where() => scene;
 private static IEnumerator NewGameSave(string name) { yield break; }
'''

PROGRAM = '''
 static void Check(bool ok, string what) { if (!ok) throw new Exception(what + ": " + LoadJson() + " at " + UnityEngine.Time.realtimeSinceStartup); }
 static void Start() {
  scene = "loading"; UnityEngine.Time.realtimeSinceStartup = 0; SaveGameManager.Current = null; Log.Lines.Clear();
  InstanceBehavior<LoadingScreen>.Instance = new LoadingScreen();
  BeginLoad("FT slow");
 }
 static void Run(int until, bool progressing) {
  while (UnityEngine.Time.realtimeSinceStartup < until) {
   UnityEngine.Time.realtimeSinceStartup += 1;
   if (progressing) InstanceBehavior<LoadingScreen>.Instance!.progressBar.slider.value += 0.002f;
   FollowLoad();
  }
 }
 static void Main() {
  Start(); Run(299, true);
  Check(LoadStatus == "pending" && !(bool)LoadJson()!["slow"]!, "early load is plain pending");
  Run(360, true);
  Check(LoadStatus == "pending" && (bool)LoadJson()!["slow"]!, "progressing load is slow, not failed");
  Check(Log.Lines.FindAll(l => l.Contains("is slow")).Count == 1, "slow is logged once");
  scene = "city"; SaveGameManager.Current = new Save { SaveGameName = "FT slow" }; FoodTrucksSession.Attaches++;
  FollowLoad();
  Check(LoadStatus == "done" && !(bool)LoadJson()!["slow"]!, "six minute load is done");

  Start(); Run(302, false);
  Check(LoadStatus == "failed" && !(bool)LoadJson()!["slow"]!, "stuck load fails");

  Start(); Run(350, true); TransitionToSave.saveGameLoadErrored = true; FollowLoad();
  Check(LoadStatus == "failed", "game load error fails a slow load");

  Start(); newGame = true; loadWatch = null; newGameDeadline = 600; Run(600, true);
  Check(LoadStatus == "pending" && !(bool)LoadJson()!["slow"]!, "new game keeps its own limit");
  Run(601, true);
  Check(LoadStatus == "failed", "new game fails at its own limit");
  Console.WriteLine("PASS slow load");
 }
}
'''


class SlowLoadTests(unittest.TestCase):
    def test_slow_load_finishes_and_stuck_load_fails(self):
        source = SOURCE.read_text(encoding='utf-8')
        follower = source[source.index(FIRST):source.index(LAST)]
        with tempfile.TemporaryDirectory(prefix='ft-slow-load-') as temp:
            folder = Path(temp)
            (folder / 'Load.csproj').write_text(f'''<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>
<OutputType>Exe</OutputType><TargetFramework>net10.0</TargetFramework><Nullable>enable</Nullable>
<NuGetAudit>false</NuGetAudit></PropertyGroup><ItemGroup><Compile Include="{ROOT / 'Core/Common/LoadWatch.cs'}" />
<PackageReference Include="Newtonsoft.Json" Version="13.0.2" /></ItemGroup></Project>''', encoding='utf-8')
            (folder / 'Program.cs').write_text(STUBS + follower + PROGRAM, encoding='utf-8')
            result = subprocess.run(['dotnet', 'run', '--project', str(folder / 'Load.csproj'), '-c', 'Release'], text=True, capture_output=True)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            self.assertIn('PASS slow load', result.stdout)


if __name__ == '__main__':
    unittest.main()
