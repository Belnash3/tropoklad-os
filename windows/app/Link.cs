using System;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using Json = System.Collections.Generic.Dictionary<string, object>;

namespace Tropo.Share;

sealed class Offline : Exception
{
    public Offline(string text = "Центр не отвечает. Проверьте связь.") : base(text) { }
}

sealed class Refused : Exception
{
    public string Code { get; }
    public Refused(string code, string text) : base(text) => Code = code;
}

sealed class Link
{
    readonly string _url, _key, _pin;

    public Link(string centre, string key)
    {
        var parts = Regex.Match(centre.Trim(), @"^(([0-9.]+):([0-9]{1,5}))(?:#([0-9a-f]{64}))?\z");
        string host = parts.Groups[2].Value;
        if (!parts.Success || !IPAddress.TryParse(host, out var ip) || ip.ToString() != host ||
            int.Parse(parts.Groups[3].Value) is < 1 or > 65535)
            throw new Refused("centre", "Скопируйте адрес центра целиком, вместе с портом и отпечатком.");
        _pin = parts.Groups[4].Value;
        if (_pin == "" && host != "127.0.0.1")
            throw new Refused("centre", "В адресе центра нет отпечатка после решётки. Без него ключ мог бы уйти чужому.");
        if (!Regex.IsMatch(key, @"^[!-~]+\z")) throw new Refused("key", "Это не похоже на ключ компьютера.");
        _url = (_pin == "" ? "http://" : "https://") + parts.Groups[1].Value + "/v1/";
        _key = key;
    }

    public Json Call(string path, object body, int seconds = 10, CancellationToken stop = default)
    {
        var request = WebRequest.CreateHttp(_url + path);
        request.Headers[HttpRequestHeader.Authorization] = "Bearer " + _key;
        bool wrong = false;
        if (_pin != "")
        {
            request.ConnectionGroupName = _pin;
            request.ServerCertificateValidationCallback = (_, cert, _, _) =>
            {
                using var sha = SHA256.Create();
                var hash = sha.ComputeHash(cert.GetRawCertData());
                wrong = BitConverter.ToString(hash).Replace("-", "").ToLowerInvariant() != _pin;
                return !wrong;
            };
        }
        try
        {
            var result = Http.Send(request, body, seconds, stop, out int status);
            if (status == 200) return result;
            string Clean(string field, string fallback) => result.TryGetValue(field, out var value) && value is string s
                ? s.Replace(_key, "…") : fallback;
            string text = Clean("text", "Центр не принял запрос.");
            if (status >= 500) throw new Offline(text);
            throw new Refused(Clean("error", "centre"), text);
        }
        catch (Exception e) when (!(e is Refused or Offline))
        {
            if (wrong) throw new Refused("pin", "Отпечаток центра другой. Ключ ему не отправлен.");
            throw new Offline();
        }
    }
}

static class Http
{
    public static Json Send(HttpWebRequest request, object? body, int seconds, CancellationToken stop, out int status)
    {
        request.Proxy = null;
        request.AllowAutoRedirect = false;
        request.KeepAlive = false;
        request.Timeout = request.ReadWriteTimeout = seconds * 1000;
        request.ContentType = "application/json";
        using var cancel = stop.Register(request.Abort);
        var json = new JavaScriptSerializer();
        if (body != null)
        {
            request.Method = "POST";
            byte[] bytes = Encoding.UTF8.GetBytes(json.Serialize(body));
            request.ContentLength = bytes.Length;
            using var stream = request.GetRequestStream();
            stream.Write(bytes, 0, bytes.Length);
        }
        HttpWebResponse response;
        try { response = (HttpWebResponse)request.GetResponse(); }
        catch (WebException e) when (e.Response is HttpWebResponse error) { response = error; }
        using (response)
        using (var reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
        {
            status = (int)response.StatusCode;
            return json.Deserialize<Json>(reader.ReadToEnd()) ?? throw new InvalidDataException();
        }
    }
}
