"use strict";
const $ = (id) => document.getElementById(id);
let me = null;
let page = "home";
let jobTimer = null;
const PAGES = [["home", "Home"], ["you", "You"], ["assistant", "Assistant"], ["privacy", "Privacy"], ["features", "Features"], ["system", "System"]];
const COLOURS = [["#2fbf9b", "Green"], ["#4f8ff7", "Blue"], ["#9a6bf2", "Violet"], ["#e5629f", "Pink"], ["#ec7a4b", "Orange"], ["#d9b13b", "Gold"]];

function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && key !== "list") node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const response = await fetch("/api/" + path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("on"), 5000);
}
// Runs a handler and shows what went wrong instead of failing silently.
const safely = (work) => async (event) => {
  event?.preventDefault?.();
  try { await work(event); } catch (error) { toast(error.message); }
};

function wear() {
  document.documentElement.dataset.mode = me.mode;
  document.documentElement.style.setProperty("--accent", me.accent);
  // The query is only there so that a new look is never served from the page's image cache.
  document.documentElement.style.setProperty("--wall", `url("/wallpaper?${me.accent.slice(1)}-${me.mode}")`);
}
async function change(action, body) { me = await api(action, body); wear(); }
const gb = (mb) => (mb / 1024).toFixed(1);

/* Home */
async function home() {
  const clock = h("span", {}, time());
  const battery = h("span");
  const vpn = h("span");
  const work = h("div", { className: "answer", hidden: true, "aria-live": "polite" });
  const question = h("input", { type: "text", placeholder: "Ask, or tell it what to get done", "aria-label": "Ask your assistant" });
  const ask = safely(async () => {
    const text = question.value.trim();
    if (!text) return;
    const { started } = await api("ask", { goal: text });
    if (!started) return toast("It is still busy with your last request. Stop that one first.");
    question.value = "";
    follow(work, drawTasks);
  });
  const day = h("p", { className: "day" }, me.day_line);
  const tasks = h("ul", { className: "rows" });
  const newTask = h("input", { type: "text", placeholder: "Add something to do", "aria-label": "New task", maxLength: 500 });
  const drawTasks = () => {
    day.textContent = me.day_line;
    tasks.replaceChildren(...me.tasks.map((t) => h("li", {},
      h("input", { type: "checkbox", checked: t.done, id: "t" + t.id, onchange: safely(async (e) => { await change("task-set", { id: t.id, done: e.target.checked }); drawTasks(); }) }),
      h("label", { className: "grow" + (t.done ? " done" : ""), htmlFor: "t" + t.id }, t.text),
      h("button", { className: "plain", "aria-label": "Remove " + t.text, onclick: safely(async () => { await change("task-remove", { id: t.id }); drawTasks(); }) }, "Remove"))));
  };
  drawTasks();
  const note = h("textarea", { value: me.note, placeholder: "Anything on your mind. It saves as you type.", "aria-label": "Your note", rows: 6 });
  let noteTimer;
  note.addEventListener("input", () => {
    clearTimeout(noteTimer);
    noteTimer = setTimeout(safely(() => change("profile", { note: note.value })), 500);
  });
  const pins = h("section");
  const recent = h("section");

  $("main").replaceChildren(
    h("div", { className: "hero" },
      h("div", { className: "now" }, clock, battery, vpn),
      h("h1", {}, me.greeting), day,
      h("form", { onsubmit: ask }, question)),
    work,
    h("div", { className: "home" },
      h("section", {}, h("h2", {}, "Today"), tasks,
        h("form", { className: "inline", onsubmit: safely(async () => {
          if (!newTask.value.trim()) return;
          await change("task-add", { text: newTask.value });
          newTask.value = "";
          drawTasks();
        }) }, newTask, h("button", {}, "Add"))),
      h("section", {}, h("h2", {}, "Your note"), note), pins, recent));

  follow(work, drawTasks);
  drawPins(pins);
  const tick = setInterval(() => { if (!clock.isConnected) return clearInterval(tick); clock.textContent = time(); }, 5000);
  api("recent").then((files) => recent.replaceChildren(h("h2", {}, "Pick up where you left off"),
    files.length ? h("ul", { className: "rows" }, files.map((f) => h("li", {},
      h("button", { className: "link grow", title: f.path, onclick: safely(() => api("open", { path: f.path })) }, f.name, h("small", {}, f.folder)))))
      : h("p", { className: "soft" }, "Files you open will show up here.")));
  api("system").then((s) => { if (s.battery) battery.textContent = `Battery ${s.battery.percent}%`; });
  api("vpn").then((v) => { const on = v.connections.find((c) => c.connected); if (on) vpn.textContent = `VPN on: ${on.name}`; });
}
/* The assistant's work, step by step. A question on screen is redrawn only when it changes,
   so a click can never land on a different question than the one that was read. */
const MARKS = { running: "Doing", asking: "Waiting for you", done: "Done", failed: "Didn't work", declined: "Not allowed" };
let followTimer;
async function follow(box, after) {
  clearTimeout(followTimer);
  if (!box.isConnected) return;
  const s = await api("agent").catch(() => null);
  if (!s) return void (followTimer = setTimeout(() => follow(box, after), 2000));
  if (!s.goal) return;
  const drawn = JSON.stringify(s);
  if (box.dataset.drawn !== drawn) {
    box.dataset.drawn = drawn;
    box.hidden = false;
    const decide = (yes) => safely(async () => { await api("decide", { id: s.pending.id, yes }); follow(box, after); });
    box.replaceChildren(h("p", {}, s.goal),
      s.steps.length ? h("ul", { className: "steps" }, s.steps.map((step) => h("li", { className: step.state },
        h("span", {}, MARKS[step.state]), h("span", { className: "grow" }, step.what.split("\n")[0])))) : "",
      s.pending ? h("div", { className: "asking", role: "alertdialog", "aria-label": "The assistant needs your approval" },
        h("p", {}, "May I do this?"), h("pre", {}, s.pending.what),
        h("div", { className: "inline" }, h("button", { onclick: decide(true) }, "Allow once"), h("button", { onclick: decide(false) }, "Don't allow"))) : "",
      s.running ? h("div", { className: "inline" }, h("p", { className: "soft grow" }, s.pending ? "" : "Working…"),
        h("button", { className: "plain", onclick: safely(() => api("stop", {})) }, "Stop")) : h("p", { className: "reply" }, s.answer));
  }
  if (s.running) followTimer = setTimeout(() => follow(box, after), 700);
  else { me = await api("me"); wear(); after?.(); }
}
const time = () => new Date().toLocaleString([], { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

async function drawPins(box) {
  const all = await api("apps");
  const byId = new Map(all.map((a) => [a.id, a]));
  const mine = me.pins.map((id) => byId.get(id)).filter(Boolean);
  const list = h("div", { className: "pins" }, mine.map((a) =>
    h("button", { onclick: safely(() => api("launch", { id: a.id })) }, a.name)));
  const picker = h("div", { className: "picker", hidden: true }, h("ul", { className: "rows" }, all.map((a) => h("li", {},
    h("input", { type: "checkbox", id: "p" + a.id, checked: me.pins.includes(a.id), onchange: safely(async (e) => {
      const pins = e.target.checked ? [...me.pins, a.id] : me.pins.filter((id) => id !== a.id);
      await change("profile", { pins });
      list.replaceChildren(...me.pins.map((id) => byId.get(id)).filter(Boolean).map((p) =>
        h("button", { onclick: safely(() => api("launch", { id: p.id })) }, p.name)));
    }) }), h("label", { className: "grow", htmlFor: "p" + a.id }, a.name)))));
  box.replaceChildren(h("h2", {}, "Your apps"), h("div", { className: "stack" }, list,
    h("button", { className: "plain", onclick: (e) => { picker.hidden = !picker.hidden; e.target.textContent = picker.hidden ? "Choose apps" : "Done"; } }, "Choose apps"), picker));
}

/* You, and first-time setup */
function lookFields(preview) {
  const box = h("div", { className: "stack" });
  const draw = () => {
    const pick = (accent) => safely(async () => { await change("profile", { accent }); draw(); preview?.(); });
    const custom = h("input", { type: "color", value: me.accent, "aria-label": "Another colour", onchange: (e) => pick(e.target.value)() });
    box.replaceChildren(
      h("div", { className: "swatches" }, COLOURS.map(([value, name]) => {
        const button = h("button", { type: "button", "aria-label": name, "aria-pressed": String(me.accent === value), onclick: pick(value) });
        button.style.background = value;
        return button;
      }), custom),
      h("div", { className: "inline" }, [["dark", "Dark"], ["light", "Light"]].map(([mode, name]) =>
        h("button", { type: "button", className: me.mode === mode ? "main" : "", "aria-pressed": String(me.mode === mode),
          onclick: safely(async () => { await change("profile", { mode }); draw(); preview?.(); }) }, name))));
  };
  draw();
  return box;
}
function aboutFields() {
  const field = (name, input) => h("label", { className: "field" }, h("span", {}, name), input);
  const inputs = {
    name: h("input", { type: "text", value: me.name, maxLength: 60, autocomplete: "off" }),
    about: h("textarea", { value: me.about, maxLength: 400, placeholder: "What you do, what you're working on, how you like to be helped" }),
    interests: h("input", { type: "text", value: me.interests.join(", "), placeholder: "Music, football, design" }),
    day_starts: h("input", { type: "time", value: me.day_starts, required: true }),
    day_ends: h("input", { type: "time", value: me.day_ends, required: true }),
  };
  return {
    nodes: [field("Your name", inputs.name), field("About you", inputs.about), field("What you're into", inputs.interests),
      h("div", { className: "two" }, field("Your day starts", inputs.day_starts), field("Your day ends", inputs.day_ends))],
    read: () => ({ name: inputs.name.value, about: inputs.about.value, interests: inputs.interests.value.split(","),
      day_starts: inputs.day_starts.value, day_ends: inputs.day_ends.value }),
  };
}
const applyLook = safely(async () => {
  const { problems } = await api("look", {});
  toast(problems.length ? problems.join(". ") : "Your look is on.");
});

function setup() {
  document.body.classList.add("setup");
  const about = aboutFields();
  $("main").replaceChildren(h("div", { className: "setup-form" },
    h("h1", {}, "Let's make this yours"),
    h("p", { className: "soft" }, "AURA shapes itself around you. This is kept on this computer, and you can change or erase it any time."),
    h("form", { onsubmit: safely(async () => {
      await change("profile", { ...about.read(), setup_done: true });
      document.body.classList.remove("setup");
      applyLook();
      go("home");
    }) }, about.nodes, h("div", { className: "field" }, h("p", {}, "Your colour"), lookFields()), h("button", { className: "main" }, "Start using AURA"))));
}

async function you() {
  const about = aboutFields();
  const memories = h("ul", { className: "rows" });
  const fresh = h("input", { type: "text", placeholder: "I'm vegetarian", "aria-label": "Something to remember", maxLength: 500 });
  const draw = () => memories.replaceChildren(...(me.memories.length ? me.memories.map((m) => h("li", {}, h("span", { className: "grow" }, m.text),
    h("button", { className: "plain", "aria-label": "Forget " + m.text, onclick: safely(async () => { await change("forget", { id: m.id }); draw(); }) }, "Forget")))
    : [h("li", { className: "soft" }, "Nothing yet.")]));
  draw();
  show("You", "Everything AURA knows about you. It lives in one file in your home folder that only you can read.",
    h("section", {}, h("form", { className: "stack", onsubmit: safely(async () => { await change("profile", about.read()); toast("Saved."); }) },
      about.nodes, h("button", { className: "main" }, "Save"))),
    h("section", { className: "stack" }, h("h2", {}, "Your look"), lookFields(), h("button", { onclick: applyLook }, "Apply to the whole desktop")),
    h("section", {}, h("h2", {}, "What your assistant remembers"), memories,
      h("form", { className: "inline", onsubmit: safely(async () => { if (!fresh.value.trim()) return; await change("remember", { text: fresh.value }); fresh.value = ""; draw(); }) },
        fresh, h("button", {}, "Remember"))));
}

/* Assistant */
async function assistantPage() {
  const log = await api("log");
  const radios = (name, options, picked) => h("div", { className: "stack" }, options.map(([value, title, text]) => h("label", { className: "choice" },
    h("input", { type: "radio", name, value, checked: me[name] === value, onchange: safely(() => picked(value)) }), h("span", {}, title, h("small", {}, text)))));
  const again = () => go("assistant", true);
  const routines = h("ul", { className: "rows" });
  const routine = h("input", { type: "text", placeholder: "Tell me the news about my interests", "aria-label": "What to do every day", maxLength: 500 });
  const at = h("input", { type: "time", value: me.day_starts, required: true, "aria-label": "Time" });
  const draw = () => routines.replaceChildren(...(me.routines.length ? me.routines.map((r) => h("li", {}, h("span", { className: "grow" }, r.text, h("small", {}, `Every day at ${r.at}`)),
    h("button", { className: "plain", "aria-label": "Stop doing " + r.text, onclick: safely(async () => { await change("routine-remove", { id: r.id }); draw(); }) }, "Remove")))
    : [h("li", { className: "soft" }, "Nothing yet.")]));
  draw();
  const key = h("input", { type: "password", autocomplete: "off", placeholder: "API key", "aria-label": "Anthropic API key" });
  const cloud = me.brain === "claude"
    ? [h("p", {}, "Claude is doing the thinking."), h("button", { onclick: safely(async () => { await change("claude-disconnect", {}); again(); }) }, "Disconnect and use this computer only")]
    : [h("p", { className: "soft" }, "The model on this computer is private but basic. Claude is far more capable. While it is connected, your profile and the files and pages the assistant reads are sent to Anthropic, which keeps them for 30 days, and each request is billed to your own Anthropic account."),
      h("form", { className: "inline", onsubmit: safely(async () => { await change("claude-connect", { key: key.value }); key.value = ""; again(); }) }, key, h("button", {}, "Connect Claude")),
      h("p", { className: "soft" }, "Signed in with “ant auth login” on this computer? Leave the key empty.")];
  show("Assistant", "It can use your apps, files and settings, and look things up on the web, until what you asked for is done.",
    h("section", {}, h("h2", {}, "How free it is"), radios("freedom", [
      ["act", "Work on its own", "It opens apps, makes new files, tidies and searches without asking."],
      ["ask", "Ask before each change", "It only looks things up by itself."]], (freedom) => change("profile", { freedom })),
      h("p", { className: "soft" }, "Either way it always asks before it deletes or replaces something, runs a command, changes the system or opens an address it can't account for. It has no tool for sending messages or spending money.")),
    h("section", {}, h("h2", {}, "Every day"), routines, h("form", { className: "inline", onsubmit: safely(async () => {
      if (!routine.value.trim()) return;
      await change("routine-add", { text: routine.value, at: at.value });
      routine.value = "";
      draw();
    }) }, routine, at, h("button", {}, "Add")), h("p", { className: "soft" }, "It works through these by itself and leaves anything risky for you.")),
    h("section", { className: "stack" }, h("h2", {}, "Who does the thinking"), cloud),
    h("section", {}, h("h2", {}, "What it has done"), log.length ? h("ul", { className: "rows log" }, log.map((e) => h("li", {},
      h("details", { className: "grow" }, h("summary", {}, e.what.split("\n")[0]), h("pre", {}, `${e.goal}\n\n${e.what}\n\n${e.result}`)),
      h("small", {}, `${MARKS[e.outcome] || e.outcome}, ${new Date(e.at).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`))))
      : h("p", { className: "soft" }, "Nothing yet. Every step it takes will be listed here.")));
}

/* Privacy */
async function privacy() {
  const list = h("div");
  const file = h("input", { type: "file", accept: ".conf", hidden: true, onchange: safely(async (e) => {
    const chosen = e.target.files[0];
    if (!chosen) return;
    const text = await chosen.text();
    e.target.value = "";
    await begin(api("vpn-import", { name: chosen.name.replace(/\.conf$/i, ""), text }), draw);
  }) });
  const act = (name, what) => safely(async () => {
    if (what === "on" || what === "off") { await api("vpn", { name, do: what }); return draw(); }
    await begin(api("vpn", { name, do: what }), draw);
  });
  async function draw() {
    const state = await api("vpn");
    list.replaceChildren(state.connections.length ? h("ul", { className: "rows" }, state.connections.map((c) => {
      const locked = state.kill_switch === c.name;
      return h("li", {}, h("span", { className: "grow" }, c.name,
        h("small", { className: c.connected ? "good" : "" }, (c.connected ? "Connected" : "Off") + (locked ? ". Kill switch on: nothing leaves this computer outside it." : ""))),
        h("button", { onclick: act(c.name, c.connected ? "off" : "on") }, c.connected ? "Disconnect" : "Connect"),
        h("button", { onclick: act(c.name, locked ? "unlock" : "lock") }, locked ? "Turn off kill switch" : "Turn on kill switch"),
        h("button", { className: "plain", onclick: () => confirm(`Delete the VPN “${c.name}”?`) && act(c.name, "remove")() }, "Delete"));
    })) : h("p", { className: "soft" }, "No VPN yet. Download a WireGuard file from your VPN provider, or from your own server, and add it here."));
  }
  show("Privacy", "What protects you, and what you control.",
    h("section", { className: "stack" }, h("h2", {}, "VPN"), list, h("button", { onclick: () => file.click() }, "Add a WireGuard file"), file),
    h("section", {}, h("h2", {}, "Already on"), h("ul", { className: "rows" },
      [["Private browser", "LibreWolf blocks ads and trackers, sends no telemetry and forgets cookies when closed."],
        ["Firewall", "Incoming connections are blocked, except those a feature you switched on needs, such as phone link."],
        ["Encrypted lookups", "Website names are looked up over an encrypted connection when the network supports it."],
        ["Wi-Fi identity", "Each Wi-Fi network sees a different hardware address, so you can't be followed between them."],
        ["No accounts, no telemetry", "AURA has no sign-in and reports nothing."]].map(([name, text]) =>
        h("li", {}, h("span", { className: "grow" }, name, h("small", {}, text)))))),
    h("div", { id: "job" }));
  await draw();
  watch();
}

/* Features */
async function featuresPage() {
  const items = await api("features");
  show("Features", "Switch on what suits you. Each change rebuilds the system, needs your password, and can be undone.",
    h("section", {}, h("ul", { className: "rows" }, items.map((f) => h("li", {},
      h("label", { className: "grow", htmlFor: "f" + f.id }, f.title, h("small", {}, f.description)),
      h("input", { type: "checkbox", id: "f" + f.id, checked: f.on, onchange: safely(async (e) => {
        const wanted = e.target.checked;
        e.target.checked = !wanted; // it only flips once the change has really worked
        await begin(api("feature", { id: f.id, on: wanted }), () => { if (page === "features") go("features", true); });
      }) }))))),
    h("div", { id: "job" }));
  watch();
}

/* System */
async function system() {
  const [s, checks] = await Promise.all([api("system"), api("doctor")]);
  const fact = (name, value) => value === null || value === undefined ? [] : [h("dt", {}, name), h("dd", {}, value)];
  const run = (name) => safely(() => begin(api("system", { name }), () => { if (page === "system") go("system", true); }));
  const back = s.generations.length > 1;
  show("System", s.os || "",
    h("section", {}, h("h2", {}, "Updates"), h("div", { className: "stack" },
      s.reboot_needed ? h("p", {}, "An update is waiting for a restart.") : null,
      h("div", { className: "inline" }, h("button", { className: "main", onclick: run("update") }, "Update now"),
        h("button", { disabled: !back, onclick: () => confirm("Go back to the previous system version? Your files are not affected.") && run("rollback")() }, "Go back one version"),
        h("button", { onclick: () => confirm("Delete system versions older than 14 days? You won't be able to go back to them.") && run("clean")() }, "Free up space"))),
      h("div", { id: "job" })),
    h("section", {}, h("h2", {}, "Checkup"), h("ul", { className: "rows" }, checks.map((c) => h("li", {},
      h("span", { className: "grow" }, c.name, h("small", {}, c.detail)),
      h("span", { className: { ok: "good", warn: "warn" }[c.state] || "soft" }, { ok: "Good", warn: "Needs attention" }[c.state] || "Can't tell"))))),
    h("section", {}, h("h2", {}, "This computer"), h("dl", { className: "facts" },
      fact("Processor", s.cpu.model), fact("CPU load", s.cpu.usage_percent === null ? null : s.cpu.usage_percent + "%"),
      fact("CPU temperature", s.cpu.temperature_c === null ? null : s.cpu.temperature_c + " °C"),
      fact("Memory", s.memory && `${gb(s.memory.used_mb)} of ${gb(s.memory.total_mb)} GB used`),
      fact("Disk", s.disk && `${s.disk.free_gb} of ${s.disk.total_gb} GB free`),
      fact("Battery", s.battery && `${s.battery.percent}%, ${s.battery.status}`), fact("Kernel", s.kernel))));
  watch();
}

/* System changes run one at a time, with their output on screen. */
async function begin(request, after) {
  const { started } = await request;
  if (!started) return toast("Another change is still running.");
  watch(after);
}
async function watch(after) {
  clearTimeout(jobTimer);
  const box = $("job");
  const job = await api("job");
  if (box && job.name && (job.running || after || job.code)) {
    const log = h("pre", {}, job.log.join("\n") || "Waiting for your password…");
    box.replaceChildren(h("p", { className: job.code ? "warn" : "" }, job.running ? "Working…" : job.code ? "That didn't finish. Nothing you had was removed." : "Done."), log);
    log.scrollTop = log.scrollHeight;
  }
  if (job.running) jobTimer = setTimeout(() => watch(after).catch((e) => toast(e.message)), 1000);
  else if (after && !job.code) after();
}

function show(title, intro, ...content) {
  $("main").replaceChildren(h("div", { className: "page" }, h("h1", {}, title), h("p", { className: "soft" }, intro), content));
}
const VIEWS = { home, you, assistant: assistantPage, privacy, features: featuresPage, system };
async function go(name, stay) {
  page = name;
  $("nav").replaceChildren(...PAGES.map(([id, label]) => h("button", id === name
    ? { "aria-current": "page", onclick: () => go(id) } : { onclick: () => go(id) }, label)));
  if (!stay) $("main").scrollTop = 0;
  try { await VIEWS[name](); } catch (error) { toast(error.message); }
}

(async () => {
  try {
    me = await api("me");
    wear();
    if (me.setup_done) await go("home"); else setup();
  } catch (error) { toast(error.message); }
})();
