using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Tropo.Share;

static class Network
{
    sealed class Store : IKeyStore
    {
        public byte[] Protect(byte[] key, byte[] address) => key.Reverse().ToArray();
        public byte[] Unprotect(byte[] data, byte[] address) => data.Reverse().ToArray();
    }

    static void Require(bool ok)
    {
        if (!ok) throw new Exception("Условие не выполнено");
    }

    public static void Tests(Action<string, Action> check, string file)
    {
        check("без подключения узел не включается", () =>
        {
            var node = new Node(new Settings(file));
            Require(node.Note.Contains("Подключение"));
            try { node.Start(50); }
            catch (Refused e) when (e.Code == "centre") { return; }
            throw new Exception();
        });
        check("ключ переживает перезапуск и не виден в файле", () =>
        {
            var settings = new Settings(file, new Store());
            settings.Connect("127.0.0.1:8737", "test-secret");
            settings.Save();
            Require(!File.ReadAllText(file).Contains("test-secret"));
            var next = new Settings(file, new Store());
            Require(next.Key == "test-secret" && next.Centre == settings.Centre && !new Sharing(new Node(next), next).On);
            File.AppendAllText(file, "protected_key=???");
            Require(!new Settings(file, new Store()).Ready);
        });
        check("без отпечатка только 127.0.0.1", () =>
        {
            foreach (string address in new[] { "127.0.0.2:1", "192.168.1.2:80", "localhost:1", "127.0.0.1:1#abc" })
            {
                try { _ = new Link(address, "test"); }
                catch (Refused e) when (e.Code == "centre") { continue; }
                throw new Exception(address);
            }
        });
        check("Ollama отвечает только скачанной моделью из списка сети", () =>
        {
            var server = new TcpListener(IPAddress.Loopback, 0);
            server.Start();
            int port = ((IPEndPoint)server.LocalEndpoint).Port;
            try
            {
                var reply = Task.Run(() => Reply(server, 200, new { models = new[] { new { name = "other" }, new { name = "qwen3.5:4b" } } }));
                var brain = new Brain(port);
                reply.GetAwaiter().GetResult();
                Require(brain.Models.Single() == "qwen3.5:4b");
                try { brain.Work("other", "?", default); }
                catch (InvalidOperationException) { return; }
                throw new Exception();
            }
            finally { server.Stop(); }
        });
        check("500 можно повторить, 401 окончателен, ключ скрыт", () =>
        {
            var server = new TcpListener(IPAddress.Loopback, 0);
            server.Start();
            try
            {
                var link = new Link(server.LocalEndpoint.ToString(), "test-secret");
                foreach (int code in new[] { 500, 401 })
                {
                    var reply = Task.Run(() => Reply(server, code, new { error = "key", text = "test-secret" }));
                    try { link.Call("node/enter", new { }); throw new Exception(); }
                    catch (Offline e) when (code == 500) { Require(!e.Message.Contains("test-secret")); }
                    catch (Refused e) when (code == 401) { Require(e.Code == "key" && !e.Message.Contains("test-secret")); }
                    reply.GetAwaiter().GetResult();
                }
            }
            finally { server.Stop(); }
        });
    }

    static void Reply(TcpListener server, int code, object body)
    {
        using var client = server.AcceptTcpClient();
        using var stream = client.GetStream();
        using var reader = new StreamReader(stream);
        int length = 0;
        while (reader.ReadLine() is string line && line != "")
            if (line.StartsWith("Content-Length:")) length = int.Parse(line.Split(':')[1]);
        reader.ReadBlock(new char[length], 0, length);
        string json = new JavaScriptSerializer().Serialize(body);
        var bytes = Encoding.ASCII.GetBytes($"HTTP/1.1 {code} Result\r\nContent-Length: {json.Length}\r\n\r\n{json}");
        stream.Write(bytes, 0, bytes.Length);
    }

    // Управление узлом из proverka_s_centrom.py. Ключ приходит через stdin.
    public static int Drive(string[] args, string file)
    {
        var settings = new Settings(file, new Store());
        settings.Connect(args[0], Console.ReadLine()!);
        File.Delete(file);
        Directory.Delete(Path.GetDirectoryName(Path.GetDirectoryName(file))!, true);
        var node = new Node(settings, int.Parse(args[1]));
        node.Stopped += () => Console.WriteLine("stopped " + node.Note);
        try { node.Start(100); }
        catch (Refused e) { Console.WriteLine(e.Code + " " + e.Message); return 0; }
        catch (Dead e) { Console.WriteLine("dead " + e.Message); return 0; }
        Console.WriteLine("ready");
        while (Console.ReadLine() is string command)
        {
            if (command == "stop")
            {
                var clock = Stopwatch.StartNew();
                node.Stop();
                Console.WriteLine("off " + clock.ElapsedMilliseconds);
            }
            else if (command == "note") Console.WriteLine(node.Note);
            else if (command == "share") node.SetShare(50);
        }
        node.Stop();
        return 0;
    }
}
