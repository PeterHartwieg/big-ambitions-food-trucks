"""Build a test's .NET harness once and reuse the output across tests, runs and worktrees.

A harness is the C# a test generates plus the production sources it compiles. Everything that goes into the build is
copied to a private folder first and hashed there with the SDK version and build options, so an edit to any input is a
new build and an edit during the build cannot end up under the wrong key. Paths are left out of the key.

Each build writes to its own uniquely named entry and writes its manifest last. Readers accept an entry only when every
file matches the manifest, so concurrent test processes need no locks: at worst two of them build the same harness.
Entries unused for MAX_AGE are ignored, and deleted a day later. Anything else in the cache folder is left alone.

FT_TEST_HARNESS_CACHE overrides the cache folder; point it at an empty folder to rebuild everything.
"""
import atexit
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = 'harness-manifest.json'
ENTRY_NAME = re.compile(r'[0-9a-f]{32}-[0-9a-f]{32}')
DAY = 24 * 60 * 60
MAX_AGE = 14 * DAY
BUILD_OPTIONS = ('--nologo', '-v:q', '-m:1', '-nr:false', '-p:UseAppHost=false', '-p:NuGetAudit=false')
SHARED_PROPS = '<Project><PropertyGroup><PathMap>$(MSBuildThisFileDirectory)=/harness/</PathMap></PropertyGroup></Project>'


@lru_cache(maxsize=None)
def sdk_version():
    return subprocess.check_output(['dotnet', '--version'], text=True).strip()


def user_cache():
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Caches'
    return Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')


@lru_cache(maxsize=None)
def cache_folder():
    folder = Path(os.environ.get('FT_TEST_HARNESS_CACHE') or user_cache() / 'foodtrucks-test-harnesses').absolute()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
        remove_expired(folder)
    except OSError:
        folder = Path(tempfile.mkdtemp(prefix='ft-harness-cache-'))
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


def last_used(entry):
    manifest = entry / MANIFEST
    return (manifest if manifest.exists() else entry).stat().st_mtime


def remove_expired(folder):
    for entry in folder.iterdir():
        if not ENTRY_NAME.fullmatch(entry.name):
            continue
        try:
            if time.time() - last_used(entry) > MAX_AGE + DAY:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue


def file_hashes(folder):
    return {path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(folder.rglob('*')) if path.is_file() and path.name != MANIFEST}


def usable(entry):
    try:
        if time.time() - last_used(entry) > MAX_AGE:
            return False
        if json.loads((entry / MANIFEST).read_text(encoding='utf-8')) != file_hashes(entry):
            return False
        os.utime(entry / MANIFEST)
        return True
    except (OSError, ValueError):
        return False


def cached_build(work, project, configuration, references=()):
    """The output folder for the project staged in `work`; `references` are output folders its lib/ is filled from."""
    (work / 'Directory.Build.props').write_text(SHARED_PROPS, encoding='utf-8')
    (work / 'Directory.Build.targets').write_text('<Project />', encoding='utf-8')
    inputs = [sdk_version(), configuration, project, BUILD_OPTIONS, [reference.name.split('-')[0] for reference in references], file_hashes(work)]
    key = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()[:32]
    for entry in sorted(cache_folder().glob(key + '-*')):
        if usable(entry):
            return entry
    for reference in references:
        shutil.copytree(reference, work / 'lib', dirs_exist_ok=True)
    entry = cache_folder() / f'{key}-{uuid.uuid4().hex}'
    entry.mkdir()
    environment = {name: value for name, value in os.environ.items() if not name.lower().startswith('foodtrucks')}
    built = subprocess.run(['dotnet', 'build', str(work / project), '-c', configuration, '-o', str(entry), *BUILD_OPTIONS],
                           env=environment, capture_output=True, text=True)
    if built.returncode:
        shutil.rmtree(entry, ignore_errors=True)
        raise AssertionError(built.stdout + built.stderr)
    (entry / MANIFEST).write_text(json.dumps(file_hashes(entry)), encoding='utf-8')
    return entry


@lru_cache(maxsize=None)
def core_build():
    with tempfile.TemporaryDirectory(prefix='ft-harness-core-') as folder:
        work = Path(folder)
        shutil.copytree(ROOT / 'Core', work / 'repo/Core', ignore=shutil.ignore_patterns('bin', 'obj'))
        return cached_build(work, 'repo/Core/FoodTrucks.Core.csproj', 'Debug')


def build_harness(texts, sources=(), *, core=False, newtonsoft=False, implicit_usings=True, nullable=True, defines=(),
                  startup=None, configuration='Debug', encoding=None):
    """Return the built Harness.dll for generated files (`texts`, name to C#) and repository files (`sources`)."""
    with tempfile.TemporaryDirectory(prefix='ft-harness-') as folder:
        work = Path(folder)
        compiled = []
        for name, text in texts.items():
            (work / name).write_text(text, encoding=encoding)
            compiled.append(name)
        for source in sources:
            relative = 'repo/' + Path(source).relative_to(ROOT).as_posix()
            (work / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, work / relative)
            compiled.append(relative)
        properties = {'OutputType': 'Exe', 'TargetFramework': f'net{sdk_version().split(".")[0]}.0',
                      'ImplicitUsings': 'enable' if implicit_usings else 'disable', 'Nullable': 'enable' if nullable else 'disable',
                      'EnableDefaultCompileItems': 'false', 'DefineConstants': ';'.join(('$(DefineConstants)', *defines))}
        if startup:
            properties['StartupObject'] = startup
        items = [f'<Compile Include="{escape(name)}" />' for name in compiled]
        if core:
            items.append('<Reference Include="FoodTrucks.Core"><HintPath>lib/FoodTrucks.Core.dll</HintPath></Reference>')
        if newtonsoft:
            items.append('<PackageReference Include="Newtonsoft.Json" Version="13.0.2" />')
        (work / 'Harness.csproj').write_text(
            '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
            + ''.join(f'<{name}>{value}</{name}>' for name, value in properties.items())
            + '</PropertyGroup><ItemGroup>' + '\n'.join(items) + '</ItemGroup></Project>', encoding='utf-8')
        return cached_build(work, 'Harness.csproj', configuration, (core_build(),) if core else ()) / 'Harness.dll'


def run_harness(dll, *args, timeout=None):
    return subprocess.run(['dotnet', str(dll), *args], capture_output=True, text=True, timeout=timeout)
