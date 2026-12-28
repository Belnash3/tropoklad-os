using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace Tropo.Terminal;

static class SettingsFile
{
    public static string LocalFolder(string name)
    {
        string root = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (root.Length == 0) throw new TropoException("Windows не нашла папку данных пользователя. Проверь доступ к профилю.");
        return Path.Combine(root, name);
    }

    public static string? Read(string file)
    {
        if (file == "") return null; // пробное подключение
        try
        {
            using var stream = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete);
            // Прежний сериализатор ограничивал число символов, а не байтов UTF-8.
            if (stream.Length > 3L * new JavaScriptSerializer().MaxJsonLength + 3) throw new FormatException();
            using var reader = new StreamReader(stream, new UTF8Encoding(false, true));
            string text = reader.ReadToEnd();
            if (!text.TrimEnd().EndsWith("}", StringComparison.Ordinal)) throw new FormatException();
            return text;
        }
        catch (FileNotFoundException) { return null; }
        catch (DirectoryNotFoundException) { return null; }
    }

    public static void Save(string file, object value)
    {
        string fresh = file + "." + Guid.NewGuid().ToString("N") + ".new";
        byte[] data = new UTF8Encoding(false, true).GetBytes(new JavaScriptSerializer().Serialize(value));
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(file))!);
        try
        {
            using (var stream = new FileStream(fresh, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                stream.Write(data, 0, data.Length);
                stream.Flush(true);
            }
            Patient(() =>
            {
                if (File.Exists(file)) File.Replace(fresh, file, null);
                else File.Move(fresh, file);
            });
        }
        finally
        {
            try { File.Delete(fresh); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }

    public static void Patient(Action touch)
    {
        for (var clock = Stopwatch.StartNew(); ; Thread.Sleep(50))
        {
            NetworkWait.Check();
            try { touch(); return; }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException && clock.ElapsedMilliseconds < 2000) { }
        }
    }
}
