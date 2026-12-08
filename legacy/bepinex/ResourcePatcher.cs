using System;
using System.Diagnostics;
using System.IO;
using BepInEx;
using BepInEx.Preloader.Core.Patching;

namespace Limbus.Mods;

[PatcherPluginInfo(ModId, ModName, ModVersion)]
public sealed class ResourcePatcher : BasePatcher
{
#if MEGUMIN
    private const string ModId = "wind.limbus.megumin.ego.resources";
    private const string ModName = "Megumin",
                         ModVersion = "0.4.1";
#else
    private const string ModId = "wind.limbus.phoebe.resources";
    private const string ModName = "Phoebe",
                         ModVersion = "0.4.0";
#endif

    public override void Initialize()
    {
        if (!OperatingSystem.IsWindows())
            return;

        var python = Config.Bind("Install", "PythonLauncher", "py.exe",
            "The Python launcher path. Use a full path to python.exe if py.exe is unavailable.");
        var cache = Config.Bind("Install", "UnityCache", "",
            "Optional absolute path to the ProjectMoon_LimbusCompany Unity cache.");
        try
        {
            using var game = Process.GetCurrentProcess();
            var script = Path.Combine(Paths.GameRootPath, "BepInEx", "patchers", ModName,
                "activate.py");
            var start = new ProcessStartInfo(python.Value)
            {
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true
            };
            if (Path.GetFileNameWithoutExtension(python.Value)
                .Equals("py", StringComparison.OrdinalIgnoreCase))
                start.ArgumentList.Add("-3");

            foreach (string argument in new[]
            {
                "-B", "-X", "utf8", script, "install", "--game", Paths.GameRootPath,
                "--preloader-pid", game.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)
            })
                start.ArgumentList.Add(argument);

            if (!string.IsNullOrWhiteSpace(cache.Value))
            {
                start.ArgumentList.Add("--cache");
                start.ArgumentList.Add(cache.Value);
            }

            using var installer = Process.Start(start)
                ?? throw new InvalidOperationException("Python could not be started.");
            var output = installer.StandardOutput.ReadToEndAsync();
            var errors = installer.StandardError.ReadToEndAsync();
            installer.WaitForExit();

            if (installer.ExitCode == 0)
                Log.LogInfo(output.GetAwaiter().GetResult().Trim());
            else
                Log.LogError(errors.GetAwaiter().GetResult().Trim());
        }
        catch (Exception error)
        {
            Log.LogError(error.ToString());
        }
    }
}

