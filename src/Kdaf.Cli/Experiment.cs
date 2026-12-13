using System.Diagnostics;

namespace Kdaf.Cli;

public static class Experiment
{
    public static int Run(string manifest, string output, params string[] options)
    {
        var process = new ProcessStartInfo("python3") { UseShellExecute = false };
        process.ArgumentList.Add(Path.Combine(AppContext.BaseDirectory, "experiment", "runner.py"));
        process.ArgumentList.Add(Path.GetFullPath(manifest));
        process.ArgumentList.Add(Path.GetFullPath(output));
        foreach (var option in options) process.ArgumentList.Add(option);
        using var child = Process.Start(process)!;
        child.WaitForExit();
        return child.ExitCode;
    }
}
