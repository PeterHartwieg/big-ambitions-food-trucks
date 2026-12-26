# Food Trucks (Big Ambitions mod)

## Docs
- `docs/design.md`: active decisions and game constraints (read before feature or rule changes).
- `CHECKS.md`: in-game acceptance checklist.
- `docs/test-bridge.md`: test bridge, Windows rigs, leases/restore, and `agentmac` fallback (`../hart-self-driving/tools/agent-tests/MAC.md`).
- `docs/vendor-api.md`: public `VendorApi` v1 contract.
- `art/README.md` (3D pipeline and measured game constraints) and `tools/balance/README.md` (balance model).

## Commands
- Core tests + short soak: `dotnet test tests/FoodTrucks.Core.Tests.csproj` (`--filter Category=Soak` for soak only).
- Long soak (200 seeds x 365 days): `FT_SOAK_LONG=1 dotnet test tests/FoodTrucks.Core.Tests.csproj --filter Category=SoakLong` (add `FT_SOAK_SEED=<int>` for one seed).
- Tools tests (includes comment-ban and md-ban): `python3 -m unittest discover -s tools/tests`
- Build (Unity 2022.3.62f2 + official SDK): `tools/build-mod.sh` (add `--generate` to regenerate assets).
- Package & verify: `python3 tools/package-release.py --output build/FoodTrucks-<version>-rc.zip`, then `dotnet run --project tools/release/VerifyRelease.csproj -c Release -- build/FoodTrucks unity/FoodTrucks/ModManifest.asset`.

## Constraints
- Never commit game DLLs, decompiled game code, Harmony binaries, or save files.
- `Core/` stays pure `netstandard2.1` (no Unity or game types; `Newtonsoft.Json` allowed); keep game calls in thin `unity/FoodTrucks/` adapters.
- Each Harmony patch logs one `Active` or `Not active` line at startup with its method name.
- Version every save schema, migrate forward, and never overwrite state written by a newer mod version.
- Neutral names in shipped files (no YouTube series or personal saves). `art/workshop/brand/` is excluded from the MIT license.
- Mark `README.md` and `CHECKS.md` items `checked` only after an actual in-game run (with date, rig, and build); code reading is not a check.
- Workshop item `3822355169` (title `HART. Street Food`, mod ID/folder `FoodTrucks`), thumbnail under 1 MB, player-facing notes in `workshop/CHANGENOTE-<version>.md`.
- Enforced by `tools/tests`: no code comments outside directives and `docs/comment-excuses.md` (`tools/comment_ban.py`); no new `.md`/`.mdx` files except `workshop/CHANGENOTE-<version>.md` or PRs labeled `docs-approved` (`tools/md_ban.py`).
