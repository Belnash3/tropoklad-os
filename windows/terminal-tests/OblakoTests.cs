using System;
using System.Collections.Generic;
using System.Text;
using System.Web.Script.Serialization;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;
using Map = System.Collections.Generic.Dictionary<string, object>;

static class OblakoTests
{
    const string Address = "https://api.openai.com/v1";
    const string ChatOk = """{"choices":[{"message":{"role":"assistant","content":"да"}}]}""";
    const string Ok = """{"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":"да"}]}]}""";
    const string Short = """{"status":"incomplete","incomplete_details":{"reason":"max_output_tokens"},"output":[]}""";
    const string Hint = """{"error":{"status_code":400,"message":"Use /v1/responses for this model."}}""";
    const string Refused = """
        {"status":"completed","output":[
          {"type":"function_call","call_id":"bad","name":"click","arguments":"{}"},
          {"type":"message","content":[{"type":"refusal","refusal":"нельзя"}]}]}
        """;
    const string WithCall = """[{"type":"function_call","call_id":"bad","name":"click","arguments":"{}"}]""";
    static readonly object[] Tools = { Work.Tool("click", "Нажать", ("id", "integer", "номер", false)) };
    static readonly object[] Talk = { Chat.Message("system", "правила"), Chat.Message("user", "привет") };

    static void Need(bool ok)
    {
        if (!ok) throw new Exception("Не совпало");
    }

    static void Throws<T>(Action action) where T : Exception
    {
        try { action(); }
        catch (T e) { Need(!e.Message.Contains("secret-key")); return; }
        throw new Exception("Ждали " + typeof(T).Name);
    }

    sealed class Service
    {
        public readonly Brain Brain;
        public readonly List<Map> Sent = new();
        public Service(string address, params object[] answers)
        {
            Brain = new Brain("", send: body =>
            {
                string json = Encoding.UTF8.GetString(Brain.Body(body));
                Need(!json.Contains("secret-key") && !json.Contains("new-key"));
                Sent.Add((Map)new JavaScriptSerializer { MaxJsonLength = int.MaxValue }.DeserializeObject(json));
                object answer = answers[Sent.Count - 1];
                if (answer is Exception error) throw error;
                return (string)answer;
            });
            Brain.Use(address, "model", "secret-key");
        }
    }

    static UnfitException No() => new("Не подошло");

    static Service OpenAI(string model, params object[] answers)
    {
        var service = new Service(Address, answers);
        service.Brain.Use(Address, model, "secret-key");
        return service;
    }

    public static void Run(Action<string, Action> check)
    {
        check("Известные модели OpenAI сразу получают подходящий запрос", () =>
        {
            foreach (string model in new[] { "gpt-6-luna", "gpt-6-sol", "gpt-6.3-astra", "gpt-6.1-sol" })
            {
                bool responses = model is "gpt-6.3-astra" or "gpt-6.1-sol";
                string ok = responses ? Ok : ChatOk;
                var s = OpenAI(model, ok.Replace("да", "{\\\"action\\\":\\\"sound\\\"}"), ok, ok);
                Need(s.Brain.Choose("звук").Intent == Intent.Sound);
                Need(s.Brain.Ask(Talk, Tools).Said == "да");
                Need(s.Brain.Ask(Talk).Said == "да");
                Need(s.Sent.Count == 3);
                for (int i = 0; i < s.Sent.Count; i++)
                {
                    Map body = s.Sent[i];
                    Need((string)body["model"] == model && body["store"] is false);
                    Need(body.ContainsKey("tools") == (i == 1));
                    Need(body.ContainsKey("input") == responses);
                    Need(body.ContainsKey("messages") == !responses);
                    if (responses) Need(!body.ContainsKey("reasoning_effort"));
                    else Need(body["reasoning_effort"] is "none");
                }
            }
        });
        check("Два обычных отказа без подсказки не переводят на Responses", () =>
        {
            var s = new Service(Address, No(), No(), ChatOk);
            Throws<UnfitException>(() => s.Brain.Ask(Talk, Tools));
            Need(s.Sent.Count == 2);
            Need(!s.Sent[0].ContainsKey("reasoning_effort"));
            Need(s.Sent[1]["reasoning_effort"] is "none");
            Need(s.Brain.Ask(Talk).Said == "да");
            Need(s.Sent.Count == 3 && !s.Sent[2].ContainsKey("tools"));
            foreach (Map body in s.Sent)
                Need(body.ContainsKey("messages") && !body.ContainsKey("input") && body["store"] is false);
        });
        check("Малыш нажимает кнопку и дописывает новый вид после результата", () =>
        {
            var room = new FakeRoom { Exe = FakeRoom.Note, Things = { FakeRoom.T("Button", "Найти") } };
            room.Answers.Enqueue(true);
            room.After = _ => room.Title = "Поиск";
            var s = new Service(Address, Hint, """
                {"output":[{"type":"reasoning","summary":[],"encrypted_content":"abc"},
                {"type":"function_call","call_id":"one","name":"click","arguments":"{\"number\":1}"}]}
                """, """{"output":[{"type":"function_call","call_id":"two","name":"human","arguments":"{}"}]}""");
            new Work(room, s.Brain.Ask, _ => { }).Run("нажми Найти");
            Need(room.Did.Contains("нажал:140,115"));
            Need(s.Sent.Count == 3 && s.Sent[0].ContainsKey("messages") && s.Sent[1].ContainsKey("input"));
            var input = (object[])s.Sent[2]["input"];
            Need(input.Length == 7 && ((Map)input[3])["encrypted_content"] is "abc");
            Need(((Map)input[4])["type"] is "function_call" && ((Map)input[4])["call_id"] is "one");
            Need(((Map)input[5])["type"] is "function_call_output" && ((Map)input[5])["call_id"] is "one");
            string View(int index)
            {
                object content = ((Map)input[index])["content"];
                if (content is string text) return text;
                var part = (Map)((object[])content)[0];
                Need(part["type"] is "input_text");
                return (string)part["text"];
            }
            Need(View(2).Contains("Окно") && View(6).Contains("Поиск"));
        });
        check("Отказ Responses не запоминаем, смена адреса сбрасывает выбор", () =>
        {
            var s = new Service(Address, Hint, No(), Hint, Refused, Hint, Ok, Ok, ChatOk);
            // Сервис не принял сам запрос Responses.
            Throws<UnfitException>(() => s.Brain.Ask(Talk, Tools));
            Need(s.Sent.Count == 2 && s.Sent[0].ContainsKey("messages") && s.Sent[1].ContainsKey("input"));
            // Запрос приняли, но модель отказалась, хотя в ответе был и вызов.
            Reply refused = s.Brain.Ask(Talk, Tools);
            Need(refused.Message.ContainsKey("refusal") && refused.Said == "нельзя" && refused.Calls.Count == 0);
            Need(s.Sent.Count == 4 && s.Sent[2].ContainsKey("messages") && s.Sent[3].ContainsKey("input"));
            // Только после полноценного ответа запоминаем способ разговора.
            Need(s.Brain.Ask(Talk, Tools).Said == "да");
            Need(s.Sent.Count == 6 && s.Sent[4].ContainsKey("messages") && s.Sent[5].ContainsKey("input"));
            Need(s.Brain.Ask(Talk, Tools).Said == "да");
            Need(s.Sent.Count == 7 && s.Sent[6].ContainsKey("input"));
            s.Brain.Use("https://example.org/v1", "model", "");
            Need(s.Brain.Ask(Talk, Tools).Said == "да");
            Need(s.Sent.Count == 8 && s.Sent[7].ContainsKey("messages") && !s.Sent[7].ContainsKey("store"));
        });
        check("Переход посреди разговора и рассуждения без вызова", () =>
        {
            var s = new Service(Address, Hint, """
                {"output":[{"type":"reasoning","encrypted_content":"секрет","summary":[]},
                {"type":"message","content":[{"type":"output_text","text":"минуту"}]}]}
                """, Ok, Hint, Ok, Hint, Ok);
            var old = Brain.Answer("""{"choices":[{"message":{"role":"assistant","content":null,"tool_calls":[{"id":"one","type":"function","function":{"name":"click","arguments":"{}"}}]}}]}""");
            var talk = new List<object> { old.Message, new Map { ["role"] = "tool", ["tool_call_id"] = "one", ["content"] = "готово" } };
            Reply first = s.Brain.Ask(talk, Tools);
            Need(first.Said == "минуту" && first.Calls.Count == 0);
            talk.Add(first.Message);
            Need(s.Brain.Ask(talk, Tools).Said == "да");
            Need(s.Sent.Count == 3 && s.Sent[0].ContainsKey("messages") && s.Sent[1].ContainsKey("input"));
            var input = (object[])s.Sent[2]["input"];
            Need(input.Length == 4 && ((Map)input[0])["type"] is "function_call" && ((Map)input[0])["call_id"] is "one");
            Need(((Map)input[1])["type"] is "function_call_output" && ((Map)input[1])["call_id"] is "one");
            Need(((Map)input[1])["output"] is "готово" && ((Map)input[2])["encrypted_content"] is "секрет");
            Need(((Map)input[3])["role"] is "assistant" && ((Map)input[3])["content"] is "минуту");

            // Текст разговора остаётся. Размышления не уходят ни другой модели, ни другому сервису.
            foreach (var connection in new[] { (Address, "another"), ("https://example.org/v1", "model") })
            {
                int before = s.Sent.Count;
                s.Brain.Use(connection.Item1, connection.Item2, "");
                Need(s.Brain.Ask(talk, Tools).Said == "да");
                Need(s.Sent.Count == before + 2);
                Need(s.Sent[before].ContainsKey("messages") && s.Sent[before + 1].ContainsKey("input"));
                for (int i = before; i < s.Sent.Count; i++)
                {
                    string json = Encoding.UTF8.GetString(Brain.Body(s.Sent[i]));
                    Need(json.Contains("минуту") && json.Contains("готово"));
                    Need(!json.Contains("секрет") && !json.Contains("\"encrypted_content\""));
                }
            }
        });
        check("Фильтр и ошибка сервиса не приводят к вызовам или переспросу", () =>
        {
            string filtered = Short.Replace("max_output_tokens", "content_filter").Replace("[]", WithCall);
            string failed = """{"status":"failed","error":{"message":"secret-key"},"output":[]}""".Replace("[]", WithCall);
            var s = OpenAI("gpt-6.3-astra", Ok, filtered, failed);
            Need(s.Brain.Ask(Talk, Tools).Said == "да");
            Need(s.Sent.Count == 1 && s.Sent[0].ContainsKey("input"));
            Throws<TropoException>(() => s.Brain.Ask(Talk, Tools));
            Need(s.Sent.Count == 2);
            Throws<TropoException>(() => s.Brain.Ask(Talk, Tools));
            Need(s.Sent.Count == 3);
            foreach (Map body in s.Sent)
                Need(body.ContainsKey("input") && !body.ContainsKey("reasoning"));
        });
        check("Два отказа, снимок, два вызова и следующий ход", () =>
        {
            // Первую форму Chat сервис не принял. Во второй попытке явно указал на Responses.
            var service = new Service(Address, No(), Hint, """
                {"status":"completed","usage":{"total_tokens":71},"output":[
                  {"type":"reasoning","id":"rs","summary":[],"encrypted_content":"шифр"},
                  {"type":"message","role":"assistant","phase":"commentary","content":[{"type":"output_text","text":"Раз"},{"type":"output_text","text":" два"}]},
                  {"type":"function_call","id":"fc_1","call_id":"a","name":"click","arguments":"{\"id\":3}"},
                  {"type":"function_call","call_id":"b","name":"click","arguments":"{}"}]}
                """, Ok);
            var talk = new List<object>(Talk) { new Map { ["role"] = "user", ["content"] = new object[] {
                new Map { ["type"] = "text", ["text"] = "вид" },
                new Map { ["type"] = "image_url", ["image_url"] = new Map { ["url"] = "data:image/jpeg;base64,AA==" } },
            } } };
            Reply reply = service.Brain.Ask(talk, Tools);
            var sent = service.Sent;
            Need(sent.Count == 3 && sent[0].ContainsKey("messages") && !sent[0].ContainsKey("reasoning_effort"));
            Need(sent[1].ContainsKey("messages") && sent[1]["reasoning_effort"] is "none");
            Need(sent[2].ContainsKey("input"));
            foreach (Map body in sent) Need(body["store"] is false);
            Map request = sent[2];
            Need(!request.ContainsKey("messages") && !request.ContainsKey("reasoning_effort") && request["model"] is "model");
            var tool = (Map)((object[])request["tools"])[0];
            Need(tool["name"] is "click" && tool["strict"] is false && tool.ContainsKey("parameters") && !tool.ContainsKey("function"));
            var parts = (object[])((Map)((object[])request["input"])[2])["content"];
            Need(((Map)parts[0])["type"] is "input_text" && ((Map)parts[1])["type"] is "input_image" && ((Map)parts[1])["image_url"] is "data:image/jpeg;base64,AA==");
            Need(reply.Spent == 71 && reply.Said == "Раз два" && reply.Calls.Count == 2);
            Need(reply.Calls[0].Id == "a" && reply.Calls[0].Number("id") == 3 && reply.Calls[1].Id == "b");
            talk.Add(reply.Message);
            foreach (Call call in reply.Calls) talk.Add(new Map { ["role"] = "tool", ["tool_call_id"] = call.Id, ["content"] = "нажал" });
            service.Brain.Use(Address, "model", "new-key");
            Need(service.Brain.Ask(talk, Tools).Said == "да");
            var input = (object[])sent[3]["input"];
            Need(sent.Count == 4 && sent[3]["store"] is false);
            Need(input.Length == 9 && ((Map)input[3])["encrypted_content"] is "шифр" && ((Map)input[4])["phase"] is "commentary");
            Need(((Map)input[4])["content"] is "Раз два");
            Need(((Map)input[5])["call_id"] is "a" && ((Map)input[6])["call_id"] is "b");
            Need(((Map)input[7])["type"] is "function_call_output" && ((Map)input[7])["call_id"] is "a" && ((Map)input[7])["output"] is "нажал");
            Need(((Map)input[8])["type"] is "function_call_output" && ((Map)input[8])["call_id"] is "b" && ((Map)input[8])["output"] is "нажал");
        });
        check("Выбор действия, разговор без инструментов и смена модели", () =>
        {
            var s = new Service(Address, Hint, Ok, Ok.Replace("да", "{\\\"action\\\":\\\"sound\\\"}"), Ok, ChatOk);
            Need(s.Brain.Ask(Talk, Tools).Said == "да");
            Need(s.Sent.Count == 2 && s.Sent[0].ContainsKey("messages") && s.Sent[1].ContainsKey("input"));
            Need(s.Brain.Choose("звук").Intent == Intent.Sound);
            Need(s.Sent.Count == 3 && s.Sent[2].ContainsKey("input") && !s.Sent[2].ContainsKey("tools"));
            Need(s.Brain.Ask(Talk).Said == "да");
            Need(s.Sent.Count == 4 && s.Sent[3].ContainsKey("input") && !s.Sent[3].ContainsKey("tools"));
            s.Brain.Use(Address, "another", "");
            Need(s.Brain.Ask(Talk, Tools).Said == "да");
            Need(s.Sent.Count == 5 && s.Sent[4].ContainsKey("messages") && s.Sent[4]["model"] is "another");
        });
        check("Чужой адрес и местная модель остаются на Chat", () =>
        {
            foreach (string address in new[] { "https://api.openai.com.example.org/v1", "http://localhost:1234/v1" })
            {
                var s = new Service(address, No(), No());
                Throws<UnfitException>(() => s.Brain.Ask(Talk, Tools));
                Need(s.Sent.Count == 2 && s.Sent[0].ContainsKey("reasoning_effort") == s.Brain.Local);
                foreach (Map body in s.Sent) Need(body.ContainsKey("messages") && !body.ContainsKey("store"));
            }
        });
        check("Без инструментов нет проб, с none остаёмся на Chat", () =>
        {
            var s = new Service(Address, No(), No(), ChatOk, ChatOk);
            Throws<UnfitException>(() => s.Brain.Ask(Talk));
            s.Brain.Ask(Talk, Tools);
            s.Brain.Ask(Talk, Tools);
            Need(s.Sent.Count == 4 && s.Sent[3]["reasoning_effort"] is "none");
        });
        check("Предел длины даёт один переспрос", () =>
        {
            string cut = Short.Replace("[]", WithCall);
            var s = new Service(Address, Hint, cut, Ok, cut, cut);
            Reply reply = s.Brain.Ask(Talk, Tools);
            Need(reply.Said == "да" && reply.Calls.Count == 0);
            Need(s.Sent.Count == 3 && s.Sent[0].ContainsKey("messages"));
            Need(s.Sent[1].ContainsKey("input") && !s.Sent[1].ContainsKey("reasoning"));
            Need(((Map)s.Sent[2]["reasoning"])["effort"] is "low");
            Need(s.Sent[2].ContainsKey("tools") && !s.Sent[2].ContainsKey("messages"));
            Throws<UnfinishedException>(() => s.Brain.Ask(Talk));
            Need(s.Sent.Count == 5);
            Need(s.Sent[3].ContainsKey("input") && !s.Sent[3].ContainsKey("reasoning"));
            Need(((Map)s.Sent[4]["reasoning"])["effort"] is "low");
            Need(!s.Sent[3].ContainsKey("tools") && !s.Sent[4].ContainsKey("tools"));
            foreach (int index in new[] { 1, 3 })
            {
                Map first = s.Sent[index], retry = s.Sent[index + 1];
                Need(first["store"] is false && retry["store"] is false);
                Need(first["model"] is "model" && retry["model"] is "model");
                var json = new JavaScriptSerializer();
                Need(json.Serialize(first["input"]) == json.Serialize(retry["input"]));
                if (first.ContainsKey("tools"))
                    Need(json.Serialize(first["tools"]) == json.Serialize(retry["tools"]));
            }
        });
        check("Стоп и ошибки не запускают новые попытки", () =>
        {
            var s = new Service(Address, Hint, new StopException("Стоп"), new TropoException("Таймаут"));
            Throws<StopException>(() => s.Brain.Ask(Talk, Tools));
            Need(s.Sent.Count == 2 && s.Sent[0].ContainsKey("messages") && s.Sent[1].ContainsKey("input"));
            Throws<TropoException>(() => s.Brain.Ask(Talk, Tools));
            Need(s.Sent.Count == 3 && s.Sent[2].ContainsKey("messages"));
        });
        check("Стоп во время ответа отменяет переход и переспрос", () =>
        {
            foreach (string answer in new[] { Hint, Short })
            {
                int sent = 0;
                Brain brain = null!;
                brain = new Brain("", send: body =>
                {
                    sent++;
                    Need(body.ContainsKey(answer == Hint ? "messages" : "input"));
                    brain.Cancel();
                    return answer;
                });
                brain.Use(Address, answer == Hint ? "model" : "gpt-6.1-sol", "secret-key");
                Throws<StopException>(() => brain.Ask(Talk, Tools));
                Need(sent == 1);
            }
        });
        check("Ошибки 401, 403 и 429 запрещают даже явно предложенный переход", () =>
        {
            foreach (string code in new[] { "401", "403", "429" })
            {
                string numbered = Hint.Replace("400", code);
                string failed = "{\"status\":\"failed\",\"error\":{\"code\":" + code
                    + ",\"message\":\"Use /v1/responses for this model.\"}}";
                foreach (string error in new[] { numbered, failed })
                {
                    var s = new Service(Address, error);
                    Throws<TropoException>(() => s.Brain.Ask(Talk, Tools));
                    Need(s.Sent.Count == 1 && s.Sent[0].ContainsKey("messages"));
                }
            }
        });
        check("Неизвестная причина обрыва не даёт права переспросить", () =>
        {
            foreach (string answer in new[]
            {
                Short.Replace("max_output_tokens", "other"),
                """{"status":"incomplete","output":[]}""",
                """{"status":"completed","output":[{"type":"message","status":"incomplete","content":[]}]}""",
            })
            {
                var s = OpenAI("gpt-6.1-sol", answer);
                Throws<UnfinishedException>(() => s.Brain.Ask(Talk, Tools));
                Need(s.Sent.Count == 1 && s.Sent[0].ContainsKey("input"));
            }
        });
        check("Отказ и поломанные ответы", () =>
        {
            foreach (string answer in new[]
            {
                """{"output":[{"type":"message","content":[{"type":"refusal","refusal":"нельзя"}]}]}""",
                Refused,
                """{"choices":[{"message":{"role":"assistant","refusal":"нельзя","tool_calls":[{"id":"bad","type":"function","function":{"name":"click","arguments":"{}"}}]}}]}""",
            })
            {
                Reply reply = Brain.Answer(answer);
                Need(reply.Said == "нельзя" && reply.Calls.Count == 0);
                Need(reply.Message.ContainsKey("refusal") && !reply.Message.ContainsKey("tool_calls"));
            }
            foreach (string broken in new[]
            {
                "{", "{}", "{\"output\":null}", "{\"output\":[null,1]}", "{\"output\":[{\"type\":\"function_call\"}]}",
                """{"output":[{"type":"function_call","call_id":"one","name":"click","arguments":"{}"},null]}""",
                """{"output":[{"type":"function_call","call_id":"one","name":"click","arguments":"{}"},{"type":"function_call","call_id":"two","name":"click","arguments":"{"}]}""",
                """{"output":[{"type":"function_call","call_id":"one","name":"click","arguments":"{}"},{"type":"function_call","call_id":"one","name":"click","arguments":"{}"}]}""",
            })
                Need(Brain.Answer(broken).Calls.Count == 0);
        });
        check("Большой снимок целиком проходит в Responses и при переспросе", () =>
        {
            string picture = "data:image/jpeg;base64," + new string('A', 64 * 1024);
            var talk = new List<object>(Talk)
            {
                new Map
                {
                    ["role"] = "user",
                    ["content"] = new object[]
                    {
                        new Map { ["type"] = "text", ["text"] = "вид" },
                        new Map { ["type"] = "image_url", ["image_url"] = new Map { ["url"] = picture } },
                    },
                },
            };
            var s = new Service(Address, Hint, Short, Ok);
            Need(s.Brain.Ask(talk, Tools).Said == "да");
            Need(s.Sent.Count == 3 && s.Sent[0].ContainsKey("messages"));
            var chat = (object[])s.Sent[0]["messages"];
            var original = (object[])((Map)chat[2])["content"];
            Need((string)((Map)((Map)original[1])["image_url"])["url"] == picture);
            for (int i = 1; i <= 2; i++)
            {
                var input = (object[])s.Sent[i]["input"];
                var parts = (object[])((Map)input[2])["content"];
                Need(parts.Length == 2 && ((Map)parts[0])["text"] is "вид");
                Need(((Map)parts[1])["type"] is "input_image" && (string)((Map)parts[1])["image_url"] == picture);
            }
        });
    }
}
