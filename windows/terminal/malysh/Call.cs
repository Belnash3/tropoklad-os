using System;
using System.Collections.Generic;
using System.Globalization;

namespace Tropo.Terminal;

/// <summary>Просьба нейросети позвать инструмент. Выполнять её или нет, решает код.</summary>
public sealed class Call
{
    public Call(string name, IDictionary<string, object>? args = null, string id = "")
    {
        Name = name;
        Args = args ?? new Dictionary<string, object>();
        Id = id;
    }

    public string Id { get; }
    public string Name { get; }
    public IDictionary<string, object> Args { get; }

    internal string Raw(string key) => Args.TryGetValue(key, out object? value) && value != null ? Convert.ToString(value, CultureInfo.InvariantCulture)! : "";
    public string Text(string key) => Raw(key).Trim();
    public int? Number(string key) => double.TryParse(Text(key), NumberStyles.Float, CultureInfo.InvariantCulture, out double number) && Math.Abs(number) < 1e6 ? (int)Math.Round(number) : null;
    public bool? Flag(string key) => bool.TryParse(Text(key), out bool flag) ? flag : null;
}
