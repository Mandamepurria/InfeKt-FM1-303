// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 J0KERPACK
// The Program Change test dialog (opened from the Patches tab) under jsdom, with a simulated MIDI output: the exact bytes of a Program Change
// alone, Bank Select (CC 0, CC 32) with it, the step buttons and their limits (1, 128), the quick buttons, the sequence helper
// (its count, its interval, the Bank Select once, Stop), the log, the two languages.
//   node test_pc.mjs PAGE.html     (PAGE: make_page.py's output; jsdom from the working directory's node_modules)
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { webcrypto } from "node:crypto";
const { JSDOM, VirtualConsole } = createRequire(process.cwd() + "/")("jsdom");

const [html] = process.argv.slice(2);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let bad = 0;
const check = (what, ok) => { console.log((ok ? "ok   " : "FAIL ") + what); if (!ok) bad++; };
const hex = (a) => a.map((m) => m.map((b) => b.toString(16).toUpperCase().padStart(2, "0")).join(" ")).join(" | ");

const access = { inputs: new Map(), outputs: new Map(), onstatechange: null, sysexEnabled: true };
const sent = { a: [], b: [] };
function addOut(id, name, to) {
  access.outputs.set(id, { id, name, state: "connected", connection: "closed", open: async () => {}, close: async () => {},
                           send: (m) => { to.push(Array.from(m)); } });
}
addOut("oa", "Interface A", sent.a); addOut("ob", "Interface B", sent.b);

const vc = new VirtualConsole();
vc.on("jsdomError", (e) => { if (!/Not implemented/.test(e.message)) console.log("jsdom:", e.message); });
const dom = new JSDOM(readFileSync(html, "utf8"), { runScripts: "dangerously", pretendToBeVisual: true, url: "http://localhost/infekt-fm1.html#patches",
  virtualConsole: vc,
  beforeParse(w) {
    w.navigator.requestMIDIAccess = async () => access;
    Object.defineProperty(w, "crypto", { value: webcrypto });
    w.TextEncoder = TextEncoder;
    w.HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
    w.HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); this.dispatchEvent(new w.Event("close")); };
    w.Element.prototype.scrollIntoView = function () {};
    w.URL.createObjectURL = () => "blob:x"; w.URL.revokeObjectURL = () => {};
  } });
const w = dom.window, d = w.document, $ = (id) => d.getElementById(id);
const click = (id) => $(id).dispatchEvent(new w.Event("click", { bubbles: true }));
const setv = (id, v, ev = "change") => { $(id).value = String(v); $(id).dispatchEvent(new w.Event(ev, { bubbles: true })); };
const take = () => { const r = sent.a.splice(0); return hex(r); };
const settle = () => sleep(20);

await sleep(100);
check("the dialog is opened from the Patches tab", $("panel-patches").contains($("pc-open")) && !$("panel-patches").hidden && !$("pc-box").open);
click("pc-open"); await settle();
check("the dialog is open", $("pc-box").open);
check("without a search: no output yet, the buttons off", $("pc-send").disabled && $("pc-port").disabled);
click("pc-scan"); await settle();
check("search: both outputs listed", [...$("pc-port").options].map((o) => o.text).join() === "Interface A,Interface B");
check("the buttons on", !$("pc-send").disabled && $("pc-stop").disabled);
check("defaults: channel 1, patch 1, no Bank Select", $("pc-ch").value === "1" && $("pc-n").value === "1" && $("pc-bank").value === "");

// a Program Change alone (patch 1 -> program 0), then patch 5
click("pc-send"); await settle();
check("Program Change only, patch 1: C0 00", take() === "C0 00");
setv("pc-n", 5); click("pc-send"); await settle();
check("Program Change only, patch 5: C0 04", take() === "C0 04");

// Bank C, patch 5, channel 3
setv("pc-ch", 3); setv("pc-bank", 2); click("pc-send"); await settle();
check("Bank C + patch 5 on channel 3: B2 00 00 | B2 20 02 | C2 04", take() === "B2 00 00 | B2 20 02 | C2 04");
check("the log shows it", $("pc-log").textContent.split("\n").pop() === "B2 00 00  B2 20 02  C2 04");
for (const [k, bank] of [[0, "A"], [5, "F"]]) { setv("pc-bank", k); click("pc-send"); await settle();
  check("Bank " + bank + ": CC 32 = " + k, take() === `B2 00 00 | B2 20 0${k} | C2 04`); }
setv("pc-ch", 16); setv("pc-bank", ""); setv("pc-n", 128); click("pc-send"); await settle();
check("channel 16, patch 128: CF 7F", take() === "CF 7F");
setv("pc-ch", 99); check("a channel out of range is clipped to 16", $("pc-ch").value === "16");
setv("pc-ch", 0); check("channel 0 is clipped to 1", $("pc-ch").value === "1");

// - / + at once, and the limits
setv("pc-ch", 1); setv("pc-n", 1);
click("pc-dec"); await settle();
check("- at the limit 1 stays 1: C0 00", take() === "C0 00" && $("pc-n").value === "1");
click("pc-inc"); await settle();
check("+ steps to 2 and sends: C0 01", take() === "C0 01" && $("pc-n").value === "2");
click("pc-inc"); click("pc-inc"); await settle();
check("two + : C0 02, C0 03", take() === "C0 02 | C0 03" && $("pc-n").value === "4");
click("pc-dec"); await settle();
check("- steps back: C0 02", take() === "C0 02" && $("pc-n").value === "3");
setv("pc-n", 127); click("pc-inc"); await settle();
check("+ to 128: C0 7F", take() === "C0 7F" && $("pc-n").value === "128");
click("pc-inc"); await settle();
check("+ at the limit 128 stays 128: C0 7F", take() === "C0 7F" && $("pc-n").value === "128");
setv("pc-n", 500); check("a patch number out of range is clipped to 128", $("pc-n").value === "128");
setv("pc-n", 0); check("patch 0 is clipped to 1", $("pc-n").value === "1");
setv("pc-bank", 1); setv("pc-n", 7); click("pc-inc"); await settle();
check("+ sends the Bank Select too: B0 00 00 | B0 20 01 | C0 07", take() === "B0 00 00 | B0 20 01 | C0 07");
setv("pc-bank", "");

// the quick buttons
const q = [...$("pc-quick").children];
check("quick buttons 1 2 3 4 8 16 32 64 128", q.map((b) => b.textContent).join() === "1,2,3,4,8,16,32,64,128");
q[5].click(); await settle();
check("quick 16: C0 0F, field 16", take() === "C0 0F" && $("pc-n").value === "16");

// the log keeps the last 10
for (let i = 0; i < 12; i++) { click("pc-inc"); await settle(); }
sent.a.length = 0;
check("the log holds 10 lines", $("pc-log").textContent.split("\n").length === 10);

// another output
$("pc-port").value = "ob"; $("pc-port").dispatchEvent(new w.Event("change", { bubbles: true }));
setv("pc-n", 9); click("pc-send"); await settle();
check("the other output gets it: C0 08, the first none", hex(sent.b) === "C0 08" && sent.a.length === 0);
sent.b.length = 0;
$("pc-port").value = "oa";

// the sequence helper: 5 changes, 50 ms apart, from patch 126 with Bank B: 126, 127, 128, 1, 2
setv("pc-bank", 1); setv("pc-n", 126); setv("pc-cnt", 5); setv("pc-int", 50);
click("pc-run"); await settle();
check("a sequence running: Stop on, Send off", !$("pc-stop").disabled && $("pc-send").disabled && $("pc-run").disabled);
await sleep(600);
check("5 changes, the Bank Select once, wrapping 128 -> 1: B0 00 00 | B0 20 01 | C0 7D | C0 7E | C0 7F | C0 00 | C0 01",
      take() === "B0 00 00 | B0 20 01 | C0 7D | C0 7E | C0 7F | C0 00 | C0 01");
check("done: Stop off, Send on, status says done", $("pc-stop").disabled && !$("pc-send").disabled && /5/.test($("pc-status").textContent));
setv("pc-bank", "");

// the interval is kept: 4 changes 200 ms apart take about 600 ms
setv("pc-n", 1); setv("pc-cnt", 4); setv("pc-int", 200);
const t0 = Date.now(); click("pc-run");
await sleep(350);
const mid = sent.a.length;
await sleep(500);
const tot = sent.a.length; sent.a.length = 0;
check("200 ms apart: 2 after 350 ms, 4 in the end (" + mid + ", " + tot + ")", mid === 2 && tot === 4);

// Stop
setv("pc-n", 1); setv("pc-cnt", 50); setv("pc-int", 50);
click("pc-run"); await sleep(180); click("pc-stop"); await settle();
const n1 = sent.a.length; await sleep(300);
check("Stop ends the sequence: " + n1 + " sent, nothing after", n1 >= 2 && n1 < 50 && sent.a.length === n1);
check("after Stop: Stop off, Send on, status says stopped", $("pc-stop").disabled && !$("pc-send").disabled && /\d+ \/?/.test($("pc-status").textContent));
sent.a.length = 0;

// closing the dialog stops a running sequence
setv("pc-n", 1); setv("pc-cnt", 50); setv("pc-int", 50);
click("pc-run"); await sleep(120); click("pc-close"); await settle();
const n2 = sent.a.length; await sleep(250);
check("Close stops the sequence: nothing after (" + n2 + ")", !$("pc-box").open && n2 >= 1 && sent.a.length === n2);
sent.a.length = 0; click("pc-open"); await settle();

// an output that went away: the list falls back, a failed send is said
const gone = access.outputs.get("oa"); gone.send = () => { throw new Error("gone"); };
click("pc-send"); await settle();
check("a failing output: said, not thrown", $("pc-status").classList.contains("err"));

// the language
w.eval('applyLang'); 
const de = $("pc-h").textContent;
w.eval('lang = "en"; applyLang();');
check("English text: Program Change test; German: " + de, $("pc-h").textContent === "Program Change test" && de === "Program-Change-Test" && /Bank Select/.test($("pc-bank").options[0].text) );

console.log(bad ? `FAIL: ${bad}` : "all ok");
process.exit(bad ? 1 : 0);
