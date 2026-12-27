using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using Tropo.Terminal;

/// <summary>Шлюз понарошку. Подпись, номер, время и задачу сверяет по-настоящему, как настоящий.</summary>
sealed class FakeGate
{
    public readonly List<string> Did = new();
    public readonly Dictionary<string, long> Known = new();
    public readonly Queue<GateAnswer> Next = new();
    public Dictionary<string, object> Reply = new() { ["dejstvie"] = "sound", ["nazvanie"] = "" };
    public DateTimeOffset Now = DateTimeOffset.UtcNow, Mine = DateTimeOffset.UtcNow;
    public string Phrase = "", Name = "";
    public int Bits = 8;
    readonly HashSet<string> _solved = new();

    static string Json(object data) => new JavaScriptSerializer().Serialize(data);
    public static GateAnswer Error(int code, string word, int wait = 0, Dictionary<string, object>? more = null)
    {
        var error = new Dictionary<string, object> { ["message"] = "слова шлюза", ["code"] = word };
        foreach (var pair in more ?? new()) error[pair.Key] = pair.Value;
        return new GateAnswer { Code = code, Body = Json(new Dictionary<string, object> { ["error"] = error }), Wait = wait };
    }

    public Gate Open(string file) => new(file, send: Take, now: () => Now = Now.AddSeconds(1));
    /// <summary>Человек уже разрешил.</summary>
    public Gate Ready(string file)
    {
        Gate gate = Open(file);
        if (gate.Agreed == null) gate.Allow(true);
        return gate;
    }

    GateAnswer Take(string method, string path, IDictionary<string, string> h, byte[] body)
    {
        Did.Add(path + "#" + h["X-Tropo-Schet"]);
        if (Next.Count > 0)
        {
            GateAnswer next = Next.Dequeue();
            if (next.Code != 0 && next.Date == null) next.Date = Mine;
            return next;
        }
        if (Gate.Hex(Gate.Sha(body)) != h["X-Tropo-Telo"]) return Error(401, "telo");
        var data = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(Encoding.UTF8.GetString(body));
        string komp = h["X-Tropo-Komp"];
        if (path == "/v1/gost")
        {
            string pem = (string)data["pem"];
            byte[] der = Convert.FromBase64String(string.Concat(pem.Split('\n').Where(l => !l.StartsWith("-"))));
            if (pem.Split('\n').Any(l => l.Length > 64) || Gate.Hex(Gate.Sha(der)) != komp) return Error(400, "pem");
            Check(der, method, path, h);
            Name = (string)data["imya"];
            if (!data.TryGetValue("rabota", out object work)) return Error(428, "zadacha", more: new() { ["bit"] = Bits });
            byte[] hash = Gate.Sha(Encoding.UTF8.GetBytes($"{komp}:{h["X-Tropo-Vremya"]}:{work}"));
            if (hash[0] != 0 || !_solved.Add(komp + h["X-Tropo-Vremya"])) return Error(428, "zadacha", more: new() { ["bit"] = Bits });
            Known[komp] = 0;
            _keys[komp] = der;
            return new GateAnswer { Code = 200, Body = "{\"sostoyanie\":\"гость\"}" };
        }
        if (!Known.TryGetValue(komp, out long last)) return Error(401, "asleep");
        Check(_keys[komp], method, path, h);
        long count = long.Parse(h["X-Tropo-Schet"]);
        if (count <= last) return Error(409, "schet", more: new() { ["schet"] = last });
        Known[komp] = count;
        Phrase = (string)data["fraza"];
        return new GateAnswer { Code = 200, Body = Json(Reply) };
    }

    readonly Dictionary<string, byte[]> _keys = new();

    static void Check(byte[] der, string method, string path, IDictionary<string, string> h)
    {
        byte[] blob = new byte[] { 0x45, 0x43, 0x53, 0x31, 32, 0, 0, 0 }.Concat(der.Skip(der.Length - 64)).ToArray();   // «ECS1»
        using CngKey key = CngKey.Import(blob, CngKeyBlobFormat.EccPublicBlob);
        using var ec = new ECDsaCng(key) { HashAlgorithm = CngAlgorithm.Sha256 };
        byte[] sign = Convert.FromBase64String(h["X-Tropo-Podpis"]);
        // Обратно из DER: два числа, каждое дополняем нулями до 32 байт.
        byte[] Part(int at) => Enumerable.Repeat((byte)0, 32).Concat(sign.Skip(at + 2).Take(sign[at + 1])).Reverse().Take(32).Reverse().ToArray();
        byte[] raw = Part(2).Concat(Part(4 + sign[3])).ToArray();
        string text = Gate.Lines(method, path, h["X-Tropo-Komp"], long.Parse(h["X-Tropo-Vremya"]), long.Parse(h["X-Tropo-Schet"]), h["X-Tropo-Telo"]);
        if (!ec.VerifyData(Encoding.UTF8.GetBytes(text), raw)) throw new Exception("подпись не сошлась");
    }
}

static class GateTests
{
    static void Same<T>(T want, T got) { if (!Equals(want, got)) throw new Exception($"ждали «{want}», вышло «{got}»"); }
    static void Has(string part, string text) { if (!text.Contains(part)) throw new Exception($"нет «{part}» в «{text}»"); }
    static byte[] Bytes(string hex) => Enumerable.Range(0, hex.Length / 2).Select(i => Convert.ToByte(hex.Substring(i * 2, 2), 16)).ToArray();

    /// <summary>Настоящий шлюз, руками: TerminalTests.exe --shlyuz адрес папка "фраза". Ключ остаётся в папке, чтобы не плодить новые.</summary>
    public static int Live(string[] args)
    {
        var gate = new Gate(Path.Combine(args[2], "gate.json"), new Uri(args[1]));
        gate.Allow(true);
        foreach (string phrase in args.Skip(3))
        {
            try
            {
                Wish wish = gate.Choose(phrase);
                Console.WriteLine($"{phrase} => {wish.Intent} {wish.Name}");
            }
            catch (TropoException e) { Console.WriteLine($"{phrase} => {e.Message}"); }
        }
        return 0;
    }

    public static void Run(Action<string, Action> check, string folder, Func<Gate, string[], (Talk Talk, FakeScreen Screen, Brain Brain)> meet)
    {
        const string komp = "9f63884e965cc7ba360991199265bb45273ef3dc7df935d11feb06e2c588a7c7";

        check("шлюз: контрольный пример сходится", () =>
        {
            byte[] der = Gate.Der(Bytes("3111e6a926f02aef4575414c7c67cc2e6e34120bfbf027bb2d1321d360d617dd9886b523ffa3e726a59aa55ccc21f3814dafc7ae25cb526001ec478440f5a8cc"));
            Same(komp, Gate.Hex(Gate.Sha(der)));
            Same("e147f311e72fd7d990d4fceb3a0a5bc1dcc14f3968b31143dbc3f364b10e4558", Gate.Hex(Gate.Sha(Encoding.UTF8.GetBytes("{\"fraza\": \"колонки молчат\"}"))));
            Same("18c3e95f14e306171966bdc48de1593eaf6e39aa7743f79d29bc154883c7f7cf", Gate.Hardware("11111111-2222-3333-4444-555555555555", "S-1-5-21-1111111111-2222222222-3333333333-1001"));
            Same(202084L, Gate.Solve(komp, 1798400000, 20));
            Same("MEUCIQDnbcyHrOe8uV/sv4NZaigKiog23LVWK97xVQ+o0Z2U/gIgXDEPgKT2J7o4Xkp9VYBo9PquZosNuSShL2gqerSKONI=", Convert.ToBase64String(Gate.Signature(Bytes(
                "e76dcc87ace7bcb95fecbf83596a280a8a8836dcb5562bdef1550fa8d19d94fe5c310f80a4f627ba385e4a7d558068f4faae668b0db924a12f682a7ab48a38d2"))));
            Same("300602010002017f", Gate.Hex(Gate.Signature(new byte[] { 0, 0, 0, 0x7f })));
            Same("tropo1\nPOST\n/v1/vybor\nk\n5\n3\nt", Gate.Lines("POST", "/v1/vybor", "k", 5, 3, "t"));
        });
        check("шлюз: действия только из списка", () =>
        {
            Wish To(string action, string name = "") => Gate.Parse(new() { ["dejstvie"] = action, ["nazvanie"] = name });
            Same(Intent.Show, To("show_sound").Intent);
            Same("vlc", To("install", "VLC").Name);
            Same(Intent.Unknown, To("install").Intent);
            foreach (string bad in new[] { "format_disk", "", "Sound" }) Same(Intent.Unknown, To(bad).Intent);
            Same(Intent.Unknown, Gate.Parse(new()).Intent);
        });
        check("шлюз: о себе отвечает сам", () =>
        {
            foreach (string text in new[] { "ты кто?", "какая ты модель", "куда уходят мои слова?" }) Same(Intent.About, Words.Read(text).Intent);
        });

        // Ключи и подпись здесь от самой Windows. На Linux эти проверки пропускаем.
        if (Environment.OSVersion.Platform != PlatformID.Win32NT) return;
        string file = Path.Combine(folder, "gate.json");

        check("шлюз: записался, решил задачу, спросил, помнит ключ", () =>
        {
            var g = new FakeGate();
            Same(Intent.Sound, g.Ready(file).Choose("колонки молчат, пароль: qwerty").Intent);
            Same("/v1/gost#1 /v1/gost#2 /v1/vybor#3", string.Join(" ", g.Did));
            Has("[скрыто]", g.Phrase);
            Same("Windows", g.Name);   // настоящее имя компьютера не отправляем
            g.Ready(file).Choose("тишина");   // после перезапуска тот же ключ и следующий номер
            Same("/v1/vybor#4", g.Did.Last());
            Same(1, g.Known.Count);
            string saved = File.ReadAllText(file);
            if (saved.Contains("BEGIN") || saved.Contains("ECS2") || saved.Contains(Convert.ToBase64String(Encoding.ASCII.GetBytes("ECS2")).TrimEnd('='))) throw new Exception("секрет лежит открыто");
        });
        check("шлюз: часы ушли, номер отстал, ключ умер", () =>
        {
            var g = new FakeGate();
            Gate gate = g.Ready(file);
            gate.Choose("раз");
            g.Did.Clear();
            g.Next.Enqueue(new GateAnswer { Code = 401, Body = FakeGate.Error(401, "clock").Body, Date = g.Now.AddHours(3) });
            Same(Intent.Sound, gate.Choose("два").Intent);
            g.Next.Enqueue(FakeGate.Error(409, "schet", more: new() { ["schet"] = 50 }));
            Same(Intent.Sound, gate.Choose("три").Intent);
            Same("/v1/vybor#51", g.Did.Last());
            g.Known.Clear();
            g.Did.Clear();
            Same(Intent.Sound, gate.Choose("четыре").Intent);
            Same("/v1/vybor#52 /v1/gost#1 /v1/gost#2 /v1/vybor#3", string.Join(" ", g.Did));
            // Второй раз за запуск ключ не меняем: каждый новый стоит места в очереди.
            g.Known.Clear();
            g.Did.Clear();
            Same("Нейросеть сейчас не отвечает, работаю без неё.", Fail(() => gate.Choose("пять")));
            Same(1, g.Did.Count);
        });
        check("шлюз: лишних повторов нет", () =>
        {
            var g = new FakeGate();
            Gate gate = g.Ready(file);
            gate.Choose("раз");
            foreach (GateAnswer bad in new[] { new GateAnswer(), new GateAnswer { Code = 503, Body = "<html>" }, new GateAnswer { Code = 200, Body = "не json" }, FakeGate.Error(500, "x") })
            {
                g.Did.Clear();
                g.Next.Enqueue(bad);
                Has("не отвечает", Fail(() => gate.Choose("два")));
                Same(1, g.Did.Count);
            }
            g.Did.Clear();
            for (int i = 0; i < 3; i++) g.Next.Enqueue(FakeGate.Error(409, "replay", more: new() { ["schet"] = 90 }));
            Has("не отвечает", Fail(() => gate.Choose("два")));
            Same(2, g.Did.Count);
            // Номер, который не влезает или нечестный: не падаем и свой счёт не портим.
            g.Next.Clear();
            foreach (object wild in new object[] { 99999999999999999999m, long.MaxValue, -5, 1e40, "9" })
            {
                g.Next.Enqueue(FakeGate.Error(409, "schet", more: new() { ["schet"] = wild }));
                Same(Intent.Sound, gate.Choose("три").Intent);
            }
        });
        check("шлюз: миска кончилась, ждём и после перезапуска", () =>
        {
            var g = new FakeGate();
            g.Ready(file).Choose("раз");
            g.Did.Clear();
            g.Next.Enqueue(FakeGate.Error(429, "daily_quota", 5000));
            Same("слова шлюза", Fail(() => g.Ready(file).Choose("два")));
            Same("слова шлюза", Fail(() => g.Ready(file).Choose("три")));
            Same(1, g.Did.Count);
            g.Now = g.Now.AddSeconds(5100);
            Same(Intent.Sound, g.Ready(file).Choose("четыре").Intent);
            Gate gate = g.Ready(file);
            g.Next.Enqueue(FakeGate.Error(429, "rate_limit", 30));
            Has("Подожди 30 с", Fail(() => gate.Choose("пять")));
            int asked = g.Did.Count;
            Has("Подожди", Fail(() => gate.Choose("шесть")));
            Same(asked, g.Did.Count);
        });
        check("шлюз: файл с ключом занял антивирус", () =>
        {
            var g = new FakeGate();
            g.Ready(file).Choose("раз");
            int guests = g.Did.Count(d => d.StartsWith("/v1/gost"));
            // Занял на миг: дождались, ключ тот же.
            var held = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.None);
            var free = System.Threading.Tasks.Task.Run(() => { System.Threading.Thread.Sleep(400); held.Dispose(); });
            Same(Intent.Sound, g.Ready(file).Choose("два").Intent);
            free.Wait();
            Same(guests, g.Did.Count(d => d.StartsWith("/v1/gost")));
            // Занял надолго: молчим, а отказ человека остаётся отказом.
            g.Open(file).Allow(false);
            string before = File.ReadAllText(file);
            Gate deaf;
            using (new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.None))
            {
                deaf = g.Open(file);
                Same(false, deaf.Open);
                int asked = g.Did.Count;
                Same(Intent.Unknown, deaf.Choose("три").Intent);
                Same(asked, g.Did.Count);
            }
            Same(before, File.ReadAllText(file));
            deaf.Allow(true);
            Same(Intent.Sound, deaf.Choose("четыре").Intent);   // файл отпустили: работаем дальше
            deaf.Allow(false);
            Same(false, g.Open(file).Agreed);
        });
        check("шлюз: не пустил, молчим до перезапуска", () =>
        {
            var g = new FakeGate();
            Gate gate = g.Ready(file);
            g.Next.Enqueue(FakeGate.Error(403, "любой"));
            Same(Intent.Unknown, gate.Choose("раз").Intent);
            Same(Intent.Unknown, gate.Choose("два").Intent);
            Same(false, gate.Open);
            Same(1, g.Did.Count);
            Same(true, g.Open(file).Open);
        });
        check("шлюз: спрашивает разрешение один раз", () =>
        {
            var g = new FakeGate();
            var m = meet(g.Open(file), new[] { "да" });
            m.Talk.Hear("нет звука");   // понял сам: ни вопроса, ни шлюза
            Same(0, g.Did.Count);
            Same(0, m.Screen.Asked);
            m.Talk.Hear("штука рядом с монитором умолкла");
            m.Talk.Hear("штука рядом с монитором опять умолкла");
            Same(1, m.Screen.Asked);
            Same(2, g.Did.Count(d => d.StartsWith("/v1/vybor")));
            m.Talk.Hear("ты кто?");
            Has("через наш сервер", m.Screen.All);
            m.Talk.Hear("забудь ключ");
            m.Talk.Hear("штука умолкла");
            Same(2, g.Did.Count(d => d.StartsWith("/v1/vybor")));
        });
        check("шлюз: «забудь ключ» выключает и свою нейросеть, и ту, что без ключа", () =>
        {
            var g = new FakeGate();
            var m = meet(g.Open(file), new[] { "да" });
            m.Talk.Hear("штука умолкла");
            int asked = g.Did.Count;
            m.Brain.Use("http://127.0.0.1:9/v1", "m", "");   // потом подключил свою
            m.Talk.Hear("ты кто?");
            Has("заметки о тебе", m.Screen.All);
            m.Talk.Hear("забудь ключ");
            Has("Выключил обе", m.Screen.All);
            Same(false, m.Brain.Ready);
            m.Talk.Hear("штука опять умолкла");
            Same(asked, g.Did.Count);
            Same(1, m.Screen.Asked);
            Same(false, g.Open(file).Agreed);
        });
        check("шлюз: подключил свою нейросеть, разрешение на наш сервер снято", () =>
        {
            var g = new FakeGate();
            g.Open(file).Allow(true);
            using var service = new FakeService(new[] { "{\"choices\":[{\"message\":{\"content\":\"{\\\"action\\\":\\\"sound\\\",\\\"name\\\":\\\"\\\"}\"}}]}" });
            var m = meet(g.Open(file), new[] { service.Address, "m", "", "да" });
            m.Talk.Hear("ключ");
            Has("Готово, нейросеть подключена", m.Screen.All);
            Same(false, g.Open(file).Agreed);
            // Файл с ключом на миг занят или пропал: на наш сервер молча не идём.
            m.Brain.Forget();
            m.Talk.Hear("штука умолкла");
            Same(0, g.Did.Count);
        });
        check("шлюз: передумал в другом окне, вопрос не уходит", () =>
        {
            var g = new FakeGate();
            Gate terminal = g.Ready(file);
            g.Open(file).Allow(false);
            Same(Intent.Unknown, terminal.Choose("раз").Intent);
            Same(0, g.Did.Count);
        });
        check("шлюз: отказ помнит, «ключ» возвращает", () =>
        {
            var g = new FakeGate();
            var m = meet(g.Open(file), new[] { "нет" });
            m.Talk.Hear("штука умолкла");
            m.Talk.Hear("штука умолкла");
            Same(1, m.Screen.Asked);
            m = meet(g.Open(file), new[] { "да" });
            m.Talk.Hear("штука умолкла");
            Same(0, m.Screen.Asked);
            Same(0, g.Did.Count);
            m.Talk.Hear("ключ");
            m.Talk.Hear("штука умолкла");
            Same(1, m.Screen.Asked);
            Same(3, g.Did.Count);
        });
        check("шлюз: испорченный файл и чужой ключ не ломают", () =>
        {
            var g = new FakeGate();
            File.WriteAllText(file, "чушь");
            Same(null, g.Open(file).Agreed);
            File.WriteAllText(file, "{\"Agreed\":true,\"Key\":\"AAAA\",\"Guest\":true,\"Count\":7}");
            Same(Intent.Sound, g.Ready(file).Choose("раз").Intent);
            Same("/v1/gost#1", g.Did[0]);
        });

        static string Fail(Action work)
        {
            try { work(); }
            catch (TropoException e) { return e.Message; }
            throw new Exception("ошибки не вышло");
        }
    }
}
