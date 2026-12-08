# Phoebe v0.4.0 BepInEx 6 Beta review source

## Files and behavior

The C# project builds the 7,680-byte `Limbus.Phoebe.Preloader.dll` shipped in the uploaded beta ZIP. The preloader starts the local Python launcher with explicit arguments at game startup. The supplied scripts validate the expected game resource, back it up, and apply a visual delta to the Unity cache. `Restore.cmd` calls the restore path using the saved backup. The ZIP distributes a binary game asset delta as `phoebe.delta`; the delta is not required to compile the DLL. The game, BepInEx assemblies and compiled mod DLL are excluded from this source bundle.

## Build the reviewed DLL

The beta was built on Windows with the .NET SDK 10.0.300, the .NET 6.0.33 x64 runtime, and BepInEx build #793 (commit dbc82f0). For this beta, the compiler used the two shared reference assemblies from the official Windows x64 Mono distribution, `BepInEx.Core.dll` and `BepInEx.Preloader.Core.dll`. The target game's loader is BepInEx 6 Unity IL2CPP Windows x64. Game launch with that loader was not verified for this beta.

Download the official build from https://builds.bepinex.dev/projects/bepinex_be, extract it, then run this PowerShell command from this source directory with the corresponding local paths.

```powershell
dotnet build .\LimbusPreloader.csproj -c Release -o .\out -p:NuGetAudit=false -p:Mod=Phoebe "-p:BepInExCore=C:\path\to\BepInEx\core" "-p:FrameworkRuntime=C:\Program Files\dotnet\shared\Microsoft.NETCore.App\6.0.33"
```

The output is `out/Limbus.Phoebe.Preloader.dll`.

Uploaded mod ZIP SHA-256: `6b65e1a48517fa79b9648806116f0cf118269f8cdfba86f6236e0212013f4c7e`.
