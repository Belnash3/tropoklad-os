using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Tropo.Terminal;
using Message = System.Collections.Generic.Dictionary<string, object>;

namespace Proba;

// Одна реплика на один настоящий POST от Brain. Номера берём только из последнего вида.
sealed class Model : IDisposable
{
    readonly HttpListener listener = new();
    readonly JavaScriptSerializer json = new() { MaxJsonLength = 8000000 };
    readonly Brain brain;
    readonly Queue<Step> steps;
    readonly bool password;
    int round;

    public Model(string directory, bool password, IEnumerable<Step> script)
    {
        this.password = password;
        steps = new Queue<Step>(script.Prepend(new Step("switch_to", _ => new { name = "poligon" })));
        brain = new Brain(Path.Combine(directory, "unused.json"));
        string url = $"http://127.0.0.1:{new Random().Next(20000, 45000)}/v1";
        listener.Prefixes.Add(url + "/");
        listener.Start();
        brain.Use(url, "poligon", "");
    }

    public void Dispose() => listener.Close();
    public void Cancel() => brain.Cancel();
    public bool Complete => steps.Count == 0;

    public Reply Ask(IEnumerable<object> messages, object[] tools)
    {
        var incoming = listener.GetContextAsync();
        var client = Task.Run(() => brain.Ask(messages, tools));
        if (Task.WaitAny(new Task[] { incoming, client }, 10000) != 0)
        {
            Cancel();
            if (client.IsFaulted) client.GetAwaiter().GetResult();
            throw new Exception("Нет запроса к модели");
        }
        var context = incoming.GetAwaiter().GetResult();
        using (var response = context.Response)
        {
            var request = context.Request;
            if (request.HttpMethod != "POST" || request.RawUrl != "/v1/chat/completions") throw new Exception("Неверный адрес модели");
            using var reader = new StreamReader(request.InputStream, Encoding.UTF8);
            byte[] bytes = Answer(reader.ReadToEnd());
            response.ContentType = "application/json";
            response.ContentLength64 = bytes.Length;
            response.OutputStream.Write(bytes, 0, bytes.Length);
        }
        return client.GetAwaiter().GetResult();
    }

    byte[] Answer(string body)
    {
        var root = (Message)json.DeserializeObject(body);
        if (body.Contains("TestCanaryZebra") || json.Serialize(root).Contains("TestCanaryZebra"))
            throw new Exception("В запрос попал пароль");
        var messages = ((object[])root["messages"]).Cast<Message>().ToArray();
        object content = messages.Last()["content"];
        string view = content is string text ? text : (string)((Message)((object[])content)[0])["text"];
        // Длинный вид делится: неизменное начало стоит третьим сообщением, а в конце только продолжение.
        const string above = "Текущий вид выше.", rest = "Продолжение текущего вида выше:\n";
        if (view.EndsWith(above, StringComparison.Ordinal)) view = (string)messages[2]["content"];
        else if (view.IndexOf(rest, StringComparison.Ordinal) is >= 0 and var at) view = (string)messages[2]["content"] + view.Substring(at + rest.Length);
        if (password && (content is not string || body.Contains("image_url") || body.Contains("base64,")))
            throw new Exception("Снимок рядом с паролем");
        if (round == 0 && !view.Contains("poligon")) throw new Exception("Полигон не найден");
        if (round > 0)
        {
            if (view.IndexOf("программа Poligon.", StringComparison.OrdinalIgnoreCase) < 0) throw new Exception("Другое окно. " + string.Join(" | ", messages.Where(m => (string)m["role"] == "tool").Select(m => m["content"]).Append(view.Substring(0, Math.Min(160, view.Length)))));
            if (!password && round == 1 && !body.Contains("data:image/jpeg;base64,")) throw new Exception("Нет снимка Полигона");
            if (password && !view.Contains(", пароль")) throw new Exception("Не распознано поле пароля");
        }
        if (Complete) throw new Exception("Лишний запрос");
        Step step = steps.Dequeue();
        if (round > 0)
        {
            string result = (string)messages.Last(m => (string)m["role"] == "tool")["content"];
            if (!step.Follows(result)) throw new Exception($"Ожидалось «{step.Previous}», получено «{result}»");
        }
        var call = new { id = "step" + ++round, type = "function",
            function = new { name = step.Name, arguments = json.Serialize(step.Args(view)) } };
        var message = new { role = "assistant", tool_calls = new[] { call } };
        return Encoding.UTF8.GetBytes(json.Serialize(new { choices = new[] { new { message } } }));
    }
}

sealed class Step
{
    public readonly string Name, Previous;
    public readonly Func<string, object> Args;

    // Тихое нажатие агент подтвердить не может и говорит об этом. Вышло ли, решает журнал Полигона.
    const string Did = "сделал|Передал нажатие";

    public Step(string name, Func<string, object> args, string previous = Did) =>
        (Name, Args, Previous) = (name, args, previous);

    /// <summary>Ответ на прошлый шаг подходит: хватает одного из вариантов через черту.</summary>
    public bool Follows(string result) => Previous.Split('|').Any(result.Contains);

    static int Number(string view, string kind, string label)
    {
        string name = " ?«" + Regex.Escape(label) + "»";
        var rows = Regex.Matches(view, $@"(?m)^{kind} (\d+)\.{name}(?=,|:|\r?$)");
        if (rows.Count != 1) throw new Exception($"{kind} «{label}», найдено {rows.Count}. Вид:\n{view}");
        return int.Parse(rows[0].Groups[1].Value);
    }

    public static Step Click(string name, string kind = "кнопка") => new("click", v => new { number = Number(v, kind, name) });
    public static Step Write(string field, string text) => new("write", v => new { number = Number(v, "поле", field), text });
    public static Step Done(string seen = "Готово") => new("done", _ => new { seen, answer = "Выполнено" });
    public static Step Stop(string reason) => new("human", _ => new { why = "Дальше человек" }, reason);
}
