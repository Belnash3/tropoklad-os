using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Threading;
using Json = System.Collections.Generic.Dictionary<string, object>;

namespace Tropo.Share;

sealed class Dead : Exception
{
    public Dead(string text = "Нейросеть не отвечает. Запустите Ollama и включите раздачу снова.") : base(text) { }
}

sealed class Brain
{
    readonly string _url;
    readonly HashSet<string> _loaded = new();
    readonly string[] _models;
    public string[] Models => (string[])_models.Clone();

    public Brain(int port = 11434)
    {
        _url = $"http://127.0.0.1:{port}/api/";
        var prices = new Dictionary<string, int>();
        using var reader = new StreamReader(typeof(Brain).Assembly.GetManifestResourceStream("models.toml"));
        while (reader.ReadLine() is string line)
        {
            var pair = line.Split('#')[0].Trim().Split('=');
            if (pair.Length == 2 && pair[0].StartsWith("\""))
                prices.Add(pair[0].Trim().Trim('"'), int.Parse(pair[1]));
        }
        var tags = (IEnumerable)Call("tags", null, 10)["models"];
        _models = prices.Keys.Intersect(tags.Cast<Json>().Select(m => (string)m["name"])).ToArray();
        if (_models.Length == 0)
            throw new Dead("Нет моделей из списка сети. Скачайте одну, например командой ollama pull " + prices.OrderBy(p => p.Value).First().Key);
    }

    public string Work(string model, string prompt, CancellationToken drop)
    {
        if (!_models.Contains(model)) throw new InvalidOperationException("Нет такой модели.");
        lock (_loaded)
        {
            drop.ThrowIfCancellationRequested();
            _loaded.Add(model);
        }
        int length = prompt.Count(c => !char.IsLowSurrogate(c));
        var result = Call("chat", new {
            model, messages = new[] { new { role = "user", content = prompt } },
            stream = false, think = false, keep_alive = "1m", truncate = false, shift = false,
            options = new { num_ctx = length < 12000 ? 8192 : 24576, num_predict = 2048 }
        }, 900, drop);
        return (string)((Json)result["message"])["content"];
    }

    public void Free()
    {
        string[] models;
        lock (_loaded) { models = _loaded.ToArray(); _loaded.Clear(); }
        foreach (string model in models)
            try { Call("generate", new { model, keep_alive = 0 }, 5); }
            catch (Exception) { } // Ollama уже выключена.
    }

    Json Call(string path, object? body, int seconds, CancellationToken drop = default)
    {
        try
        {
            var result = Http.Send(WebRequest.CreateHttp(_url + path), body, seconds, drop, out int status);
            if (status != 200) throw new InvalidOperationException($"Нейросеть отказала (код {status}).");
            return result;
        }
        catch (Exception e) when (e is WebException or IOException)
        {
            drop.ThrowIfCancellationRequested();
            // Слишком долгий ответ это беда одного задания. Нейросеть жива, выключаться рано.
            if (e is WebException { Status: WebExceptionStatus.Timeout }) throw new InvalidOperationException("Нейросеть не успела.");
            throw new Dead();
        }
    }
}
