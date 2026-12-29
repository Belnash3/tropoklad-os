"use strict";
const $ = id => document.getElementById(id);
let key = "", peer = "", seq = 0, last = "", timer, offers = [];
function node(tag, text) {
  const n = document.createElement(tag);
  n.textContent = text;
  return n;
}
function warn(e) {
  $("error").textContent = e.message;
  $("error").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => $("error").hidden = true, 6000);
}
async function api(action, data) {
  const response = await fetch("/api/" + action, {
    method:"POST", headers:{"Content-Type":"application/json", Authorization:"Bearer " + key},
    body:JSON.stringify(data), redirect:"error", signal:AbortSignal.timeout(10000)
  });
  if (response.status === 401) throw Error("Ключ не принят");
  if (response.status === 400) throw Error((await response.json()).error);
  if (!response.ok) throw Error("Ошибка сервера " + response.status);
  return response.json();
}
function selectChat(next) {
  if (peer !== next && $("body").value && !confirm("Удалить неотправленный текст?")) return;
  if (peer !== next) $("body").value = "";
  peer = next; last = "";
  $("messages").replaceChildren();
  $("title").textContent = peer ? "@" + peer : "# Общий чат";
  $("privacy").textContent = peer ? "Сообщения доступны вам, собеседнику и администратору сервера." : "Историю видят все участники этого сервера.";
  $("mine").hidden = true; $("pool").hidden = true; $("talk").hidden = false;
  refresh().catch(warn);
}
function jobCard(j) {
  const names = {waiting:"В очереди",running:"В работе",done:"Готово",failed:"Ошибка · балл возвращён",
                 cancelled:"Отменено · балл возвращён",expired:"Нет ответа · балл возвращён"};
  const card = node("article", "#" + j.id + " · @" + j.worker + " · " + (j.model || "C → ASM") + " · " + names[j.state]);
  if (j.state === "waiting") {
    const cancel = node("button","Отменить");
    cancel.onclick = () => api("cancel",{id:j.id}).then(refresh).catch(warn);
    card.append(" ",cancel);
  }
  if (j.result) card.append(node("time",j.elapsed + " с"),node("pre",j.result));
  return card;
}
function placeholder() {
  const target = offers.find(u => u.name === $("target").value);
  $("submitJob").disabled = !target;
  $("payload").placeholder = !target ? "Дождитесь исполнителя" :
    target.offer === "ai" ? "Запрос к модели участника" : "Исходный текст одного файла C17 → ассемблер";
}
async function refresh() {
  const id = ++seq;
  const state = await api("chat",{peer,read:!$("talk").hidden && !$("space").hidden && !document.hidden});
  if (id !== seq) return;
  $("who").textContent = "@" + state.me;
  $("balance").textContent = "◆ " + state.balance + " бал.";
  const signature = JSON.stringify(state);
  if (signature === last) return;
  last = signature;
  $("people").replaceChildren(...state.users.map(u => {
    const b = node("button", (u.online ? "●  " : "○  ") + u.name + (u.unread ? "  ·  " + u.unread : ""));
    b.onclick = () => selectChat(u.name);
    b.classList.toggle("active",peer === u.name);
    return b;
  }));
  renderAccount(state);
  const list = $("messages"), bottom = !list.childElementCount || list.scrollHeight-list.scrollTop-list.clientHeight < 60;
  list.replaceChildren(...state.messages.map(m => {
    const item = node("article","");
    if (m.sender === state.me) item.className = "mine";
    item.append(node("strong",m.sender),node("time", new Date(m.created*1000).toLocaleString("ru-RU")),node("pre",m.body));
    return item;
  }));
  if (bottom) list.scrollTop = list.scrollHeight;
  const old = $("target").value;
  offers = state.users.filter(u => u.offer);
  $("target").replaceChildren(new Option(offers.length ? "Выберите участника" : "Сейчас нет свободных ПК",""),
    ...offers.map(u => new Option("@" + u.name + " · " + (u.model || "C → ASM"),u.name)));
  $("target").value = old;
  placeholder();
  $("jobs").replaceChildren(...state.jobs.map(jobCard));
}
$("target").onchange = placeholder;
$("all").onclick = () => selectChat("");
$("compute").onclick = () => { $("mine").hidden = true; $("talk").hidden = true; $("pool").hidden = false; };
$("commands").textContent = "tropo-community share " + location.origin + " --model ИМЯ\n" +
  "tropo-community share " + location.origin + " --image sha256:ID";
$("leave").onclick = () => { key = ""; location.reload(); };
$("login").onsubmit = async e => {
  e.preventDefault();
  key = $("token").value.trim();
  try {
    await refresh();
    $("token").value = "";
    $("login").hidden = true; $("space").hidden = false;
    selectChat("");
    async function poll() {
      try { await refresh(); } catch (err) { warn(err); }
      setTimeout(poll, 3500);
    }
    setTimeout(poll, 3500);
  } catch (err) { warn(err); }
};
$("compose").onsubmit = async e => {
  e.preventDefault();
  const body = $("body").value, to = peer;
  try {
    await submitOnce("send",{peer:to,body});
    if (peer === to && body === $("body").value) $("body").value = "";
    await refresh();
  } catch (err) { warn(err); }
};
$("request").onsubmit = async e => {
  e.preventDefault();
  const u = offers.find(o => o.name === $("target").value);
  if (!u || !confirm("Передать текст участнику @" + u.name + " через координатор за 1 балл?")) return;
  $("submitJob").disabled = true;
  try {
    await submitOnce("submit",{worker:u.name,model:u.model,kind:u.offer,payload:$("payload").value});
    $("payload").value = "";
    await refresh();
  } catch (err) { warn(err); }
  finally { placeholder(); }
};

const pending = new Map();
async function submitOnce(op, data) {
  const hash = JSON.stringify(data);
  let item = pending.get(op);
  if (!item || item.hash !== hash) {
    item = {hash, nonce: crypto.randomUUID()};
    pending.set(op,item);
  }
  await api(op,{...data,nonce:item.nonce});
  if (pending.get(op) === item) pending.delete(op);
}
$("manage").onclick = () => {
  $("mine").hidden = false; $("pool").hidden = true; $("talk").hidden = true;
};
function renderAccount(state) {
  const friend = $("friend").value;
  $("friend").replaceChildren(new Option("Выберите участника",""),
    ...state.users.map(u => new Option("@"+u.name,u.name)));
  $("friend").value = friend;
  const g = state.grant;
  $("grantForm").hidden = !!g;
  $("granted").hidden = !g;
  if (!g) $("workerKey").value = "";
  $("keyBox").hidden = !$("workerKey").value;
  $("grantState").textContent = g ? "Разрешено для @" + g.requester + " до " +
    new Date(g.until*1000).toLocaleTimeString("ru-RU") + " · осталось " + g.remaining : "Приём выключен";
  const labels = {reserve:"Резерв",done:"За выполненное задание",cancelled:"Отмена",failed:"Ошибка",expired:"Таймаут или отзыв"};
  $("ledger").replaceChildren(...state.ledger.map(row => node("article",
    (row.delta>0 ? "+" : "") + row.delta + "  ·  " + labels[row.event] + "  ·  №" + row.job +
    "  ·  " + new Date(row.created*1000).toLocaleString("ru-RU"))));
  if (!state.ledger.length) $("ledger").textContent = "Пока нет операций. На старте начислено 5 баллов.";
}
$("grantForm").onsubmit = async e => {
  e.preventDefault();
  try {
    const g = await api("grant",{requester:$("friend").value,limit:Number($("count").value)});
    $("workerKey").value = g.token;
    last = "";
    await refresh();
  } catch (err) { warn(err); }
};
$("stop").onclick = async () => {
  try { await api("pause",{}); await refresh(); } catch(err) { warn(err); }
};
