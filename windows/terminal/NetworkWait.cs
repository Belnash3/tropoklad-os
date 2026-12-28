using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace Tropo.Terminal;

static class NetworkWait
{
    internal const string ProxyLogin = "Для выхода в интернет нужно войти на прокси-сервер. Если это рабочий компьютер, обратись к администратору.";

    [ThreadStatic] internal static Func<bool>? Cancelled;

    public static void Check()
    {
        if (Cancelled?.Invoke() == true) throw new StopException("Остановился.");
    }

    // Тайм-аут одного чтения не ограничивает весь ответ. В рабочем потоке только HTTP, без записи настроек.
    public static T Receive<T>(HttpWebRequest request, Func<T> work)
        => Run(work, request.Timeout, request.Abort);

    internal static T Run<T>(Func<T> work, int timeout, Action? abort = null, Func<bool>? stopped = null)
    {
        void Poll()
        {
            Check();
            if (stopped?.Invoke() == true) throw new StopException("Остановился.");
        }
        Poll();
        var clock = Stopwatch.StartNew();
        long finished = long.MaxValue;
        Task<T> task = Task.Run(() =>
        {
            try { return work(); }
            finally { Interlocked.Exchange(ref finished, clock.ElapsedMilliseconds); }
        });
        try
        {
            while (!task.IsCompleted)
            {
                Poll();
                if (timeout >= 0 && clock.ElapsedMilliseconds >= timeout && Interlocked.Read(ref finished) >= timeout)
                    throw new StopException("Не дождался ответа. Повтори просьбу.");
                Thread.Sleep(50);
            }
            Poll();
            // Важно, когда пришёл ответ. Поток, который его ждёт, мог проснуться позже.
            if (timeout >= 0 && Interlocked.Read(ref finished) >= timeout)
                throw new StopException("Ответ пришёл слишком поздно. Повтори просьбу.");
        }
        catch (StopException)
        {
            task.ContinueWith(t => { _ = t.Exception; }, TaskContinuationOptions.OnlyOnFaulted);
            if (abort != null) Task.Run(abort);
            throw;
        }
        return task.GetAwaiter().GetResult();
    }

    public static string Read(Stream stream, long length, int limit)
    {
        const string large = "Ответ нейросети слишком большой. Попробуй более короткий запрос.";
        if (length > 4L * limit) throw new TropoException(large);
        using var data = new MemoryStream();
        var buffer = new byte[8192];
        int read;
        while ((read = stream.Read(buffer, 0, buffer.Length)) != 0)
        {
            if (data.Length + read > 4L * limit) throw new TropoException(large);
            data.Write(buffer, 0, read);
        }
        if (length >= 0 && length != data.Length) throw new TropoException("Ответ оборвался. Повтори просьбу.");
        data.Position = 0;
        using var reader = new StreamReader(data, new UTF8Encoding(false, true));
        try
        {
            string text = reader.ReadToEnd();
            if (text.Length > limit) throw new TropoException(large);
            return text;
        }
        catch (DecoderFallbackException) { throw new TropoException("Ответ повреждён. Повтори просьбу."); }
    }
}
