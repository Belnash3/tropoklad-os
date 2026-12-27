using System;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace Tropo.Terminal;

public enum Tone { Plain, Good, Warn, Dim }

public interface IScreen
{
    void Say(string text, Tone tone = Tone.Plain);
    /// <summary>Строка, которая обновляется на месте, пока идёт долгое дело.</summary>
    void Busy(string text);
    /// <summary>Показывает вопрос и ждёт слова «да». Любой другой ответ значит «нет».</summary>
    bool Agree(string question);
    /// <summary>Ввод человека. Окно закрыли: null.</summary>
    string? Line(string prompt);
    string Secret(string prompt);
}

/// <summary>Окно терминала.</summary>
public sealed class Screen : IScreen
{
    readonly bool _live = !Console.IsInputRedirected && !Console.IsOutputRedirected;
    volatile bool _stopped;
    int _busy;
    string? _next;

    public Screen()
    {
        Console.Title = "Тропо";
        // С UTF-8 .NET Framework теряет русские буквы, набранные в консоли.
        if (Console.IsInputRedirected) Console.InputEncoding = new UTF8Encoding(false);
        else Console.InputEncoding = Encoding.Unicode;
        Console.OutputEncoding = Console.IsOutputRedirected ? new UTF8Encoding(false) : Encoding.Unicode;
        Console.CancelKeyPress += (_, e) => { e.Cancel = true; _stopped = true; };
        if (!_live) return;
        // Щелчок мышью в окне замораживает программу, и кажется, что она зависла. Выключаем.
        IntPtr input = GetStdHandle(-10);
        if (GetConsoleMode(input, out int mode)) SetConsoleMode(input, mode & ~0x40 | 0x80);
    }

    public void Say(string text, Tone tone = Tone.Plain)
    {
        Clear();
        if (tone != Tone.Plain) Console.ForegroundColor = tone switch { Tone.Good => ConsoleColor.Green, Tone.Warn => ConsoleColor.Yellow, _ => ConsoleColor.DarkGray };
        foreach (string line in text.Split('\n')) Console.WriteLine(Wrap(line));
        Console.ResetColor();
    }

    public void Busy(string text)
    {
        if (!_live) return;
        text = text.Length > Width ? text.Substring(0, Width) : text;
        Console.Write("\r" + text.PadRight(_busy));
        _busy = text.Length;
    }

    void Clear()
    {
        if (_busy > 0) Console.Write("\r" + new string(' ', _busy) + "\r");
        _busy = 0;
    }

    public bool Agree(string question)
    {
        Say(question);
        // Напечатанное заранее не считаем ответом: человек ещё не видел вопроса.
        if (_live) while (Console.KeyAvailable) Console.ReadKey(true);
        string answer = Line("Делаем? да или нет: ") ?? "";
        if (Words.Yes(answer)) return true;
        Intent intent = Words.Read(answer).Intent;
        if (intent == Intent.Empty || answer.Trim().ToLowerInvariant() is "нет" or "ytn" or "no" or "н" or "n") return false;
        // Вместо ответа написали новую просьбу: это «нет», а просьбу выполним следом. Свой вопрос она задаст сама.
        if (intent is not (Intent.Unknown or Intent.Leave)) _next = answer;
        Say("Согласие это только слово «да», поэтому считаю ответ за «нет».", Tone.Dim);
        return false;
    }

    public string? Line(string prompt)
    {
        Clear();
        if (_next != null && prompt == Talk.Prompt)
        {
            string next = _next;
            _next = null;
            Console.WriteLine(prompt + next);
            return next;
        }
        while (true)
        {
            _stopped = false;
            Console.Write(prompt);
            string? line = Console.ReadLine();
            if (line != null) return line.Trim().TrimStart('\uFEFF');
            Thread.Sleep(100);   // Ctrl+C приходит отдельным потоком чуть позже пустой строки
            if (!_stopped) return null;
            Console.WriteLine();
        }
    }

    public string Secret(string prompt)
    {
        if (!_live) return Line(prompt) ?? "";
        Clear();
        Console.Write(prompt);
        var text = new StringBuilder();
        while (true)
        {
            ConsoleKeyInfo key = Console.ReadKey(true);
            if (key.Key == ConsoleKey.Enter) break;
            if (key.Key == ConsoleKey.Backspace && text.Length > 0)
            {
                text.Length--;
                Console.Write("\b \b");
            }
            else if (key.KeyChar >= ' ')
            {
                text.Append(key.KeyChar);
                Console.Write('*');
            }
        }
        Console.WriteLine();
        return text.ToString();
    }

    static int Width
    {
        get
        {
            try { return Math.Max(20, Math.Min(100, Console.WindowWidth - 1)); }
            catch (System.IO.IOException) { return 100; }
        }
    }

    static string Wrap(string line)
    {
        int width = Width;
        string indent = Regex.Match(line, "^ *").Value;
        var result = new StringBuilder(indent);
        int used = indent.Length;
        foreach (string word in line.Substring(indent.Length).Split(' '))
        {
            if (used > indent.Length && used + 1 + word.Length > width)
            {
                result.Append(Environment.NewLine).Append(indent);
                used = indent.Length;
            }
            else if (used > indent.Length)
            {
                result.Append(' ');
                used++;
            }
            result.Append(word);
            used += word.Length;
        }
        return result.ToString();
    }

    [DllImport("kernel32.dll")]
    static extern IntPtr GetStdHandle(int which);
    [DllImport("kernel32.dll")]
    static extern bool GetConsoleMode(IntPtr handle, out int mode);
    [DllImport("kernel32.dll")]
    static extern bool SetConsoleMode(IntPtr handle, int mode);
}
