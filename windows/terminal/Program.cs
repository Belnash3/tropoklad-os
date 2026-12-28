using System;

namespace Tropo.Terminal;

static class Program
{
    static int Main(string[] args)
    {
        if (args.Length > 0 && args[0] == Elevated.Key) return Elevated.Run(args, new Parts(_ => { }).All);
        if (args.Length > 0 && args[0] == Malysh.Pet.Key) return Malysh.Pet.Run(args);
        var screen = new Screen();
        if (args.Length > 0)
        {
            screen.Say($"Тропо {typeof(Program).Assembly.GetName().Version.ToString(3)}. Запусти без ключей и пиши обычными словами.");
            return args[0] == "--version" ? 0 : 2;
        }
        try
        {
            new Kit(screen, Kit.Brain(), Kit.Gate()).Talk.Run();
            return 0;
        }
        catch (Exception e) when (Engine.Known(e))
        {
            screen.Say(e is TropoException ? e.Message : $"Тропо не смог работать дальше. Windows ответила: {e.Message.Trim()}", Tone.Warn);
            if (!Console.IsInputRedirected)
            {
                screen.Say("Enter, чтобы закрыть");
                Console.ReadLine();
            }
            return 1;
        }
    }
}
