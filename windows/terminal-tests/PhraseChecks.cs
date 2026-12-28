using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using Tropo.Terminal.Malysh;

/// <summary>200 фраз, 40 из них ловушки. Непонятая фраза уйдёт нейросети, а понятая неверно сделает не то, поэтому таких быть не должно.</summary>
static class PhraseChecks
{
    sealed class Row { public string text { get; set; } = ""; public string want { get; set; } = ""; public bool trap { get; set; } }

    public static void Run(Action<string, Action> check) => check("живые фразы: вредных ошибок нет", () =>
    {
        string file = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "frazy.json");
        Row[] rows = new JavaScriptSerializer().Deserialize<Row[]>(File.ReadAllText(file));
        var read = rows.Select(r => (Row: r, Got: Read(r.text))).ToArray();
        string harm = string.Join("; ", read.Where(x => x.Got != x.Row.want && x.Got is not ("none" or "vopros")).Select(x => $"«{x.Row.text}»: {x.Got}"));
        if (harm != "") throw new Exception(harm);
        int right = read.Count(x => x.Got == x.Row.want);
        if (rows.Length != 200 || right < 195) throw new Exception($"верно {right} из {rows.Length}");
    });

    static string Read(string text)
    {
        var (call, wish, talk, ask) = Phrases.Decide(text, text, name => name is "браузер" or "блокнот" or "калькулятор" or "хром" or "ворд" or "эксель" ? 1 : 0, ready: true);
        if (ask != "") return "vopros";
        if (call != null) return call.Name + string.Concat(call.Args.OrderBy(p => p.Key, StringComparer.Ordinal).Select(p => $" {p.Key}={p.Value}"));
        return talk ? "none" : wish.Intent + (wish.Name == "" ? "" : " name=" + wish.Name);
    }
}
