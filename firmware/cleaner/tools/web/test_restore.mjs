// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 J0KERPACK
// The patch manager's "Restore all banks" in Chromium (Playwright) with a simulated FM-1 that speaks the bank
// handshake as the firmware does (cleaner/fm1/app.c, patchx.c; as test_organizer.mjs's, plus a cable pulled after n
// singles and a firmware of version 2 with three banks). Checks: how a backup of several banks went back before (the
// upload refuses it, the manager's local banks lose the bank bytes: printed as "info"), backup all -> slots wiped and
// changed on the FM-1 -> restore all -> a backup again equal to the first byte for byte, a slot not in the file kept;
// a backup as the 1.19.8 page writes it (frames built here by hand) and as .mid; a file of two banks; files that are
// not a backup (bank byte 1, the edit buffer's, a slot twice, no singles) refused with nothing sent; queued changes
// refuse it; the cable pulled midway (a summary of what was written, nothing left queued) and the restore run again;
// a firmware with banks A-C (D-F skipped and named). Screenshots (German and English) into SHOTS (if given).
//   node test_restore.mjs PAGE.html [SHOTS_DIR]
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { mkdirSync } from "node:fs";
const { chromium } = createRequire(process.cwd() + "/")("playwright");

const [html, shots] = process.argv.slice(2);
let bad = 0;
const check = (what, ok) => { console.log((ok ? "ok   " : "FAIL ") + what); if (!ok) bad++; };
const info = (what) => console.log("info " + what);
if (shots) mkdirSync(shots, { recursive: true });

// ---- the simulated FM-1, inside the page ----
const FAKE = () => {
  const patch = (k, nm) => {
    const p = new Uint8Array(256).map((_, i) => (i * 13 + k * 31) % 128);
    [...(nm || "DEV " + String(k).padStart(3, "0")).padEnd(10, " ")].slice(0, 10).forEach((c, i) => (p[240 + i] = c.charCodeAt(0)));
    return p;
  };
  window.__patch = patch;
  class FakeFM1 {
    constructor(ver) {
      this.ver = ver; this.sent = []; this.dumps = 0; this.names = 0; this.uploads = []; this.cur = null;
      this.mute = false; this.muteAfter = -1; this.singles = 0;
      this.input = { name: "InfeKt-FM1", state: "connected", connection: "closed", onmidimessage: null, open: async () => {}, close: async () => {} };
      this.output = { name: "InfeKt-FM1", state: "connected", connection: "closed", open: async () => {}, close: async () => {}, send: (m) => this.rx(Array.from(m)) };
      this.access = { inputs: new Map([["i", this.input]]), outputs: new Map([["o", this.output]]), onstatechange: null, sysexEnabled: true };
      this.banks = Array.from({ length: 6 }, () => new Map());
      // made-up patches: bank A slots 0-39 and 127, B 0-9 and 64 (one with an extension), C 5, D 0-2, E 100, F 0-127
      for (let k = 0; k < 40; k++) this.banks[0].set(k, { data: patch(k), x: null });
      this.banks[0].set(127, { data: patch(127, "A LAST"), x: null });
      for (let k = 0; k < 10; k++) this.banks[1].set(k, { data: patch(200 + k, "B " + k), x: null });
      this.banks[1].set(64, { data: patch(264, "SHIMMERY"), x: Uint8Array.from([64, 2, 90, 70, 0, 0, 1, 20, 2, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 7]) });
      this.banks[2].set(5, { data: patch(305, "C SIX"), x: null });
      for (let k = 0; k < 3; k++) this.banks[3].set(k, { data: patch(400 + k, "D " + k), x: null });
      this.banks[4].set(100, { data: patch(500, "E 101"), x: null });
      for (let k = 0; k < 128; k++) this.banks[5].set(k, { data: patch(600 + k, "F " + k), x: null });
      this.edit = { data: patch(77, "EDITBUF"), x: null };
      this.armed = -1;
    }
    tx(b) { if (!this.mute) setTimeout(() => this.input.onmidimessage && this.input.onmidimessage({ data: Uint8Array.from(b) }), 1); }
    rx(m) {
      const FW = window.FWX, BK = window.BK;
      if (this.mute) return;               // (the cable pulled: nothing arrives, nothing answers)
      this.sent.push(m);
      if (m.join() === FW.HS_QUERY.join()) {
        const t = [..."FM-1_13011829"].map((c) => c.charCodeAt(0));
        this.tx([0xF0, ...FW.pack7([0, 0x59, 0x11, 0, 0, 0, ...t, ...new Array(28 - t.length).fill(0)]), 0xF7]);
      } else if (m[0] === 0xF0 && m[1] === 0x7D && m[2] === 0x42 && m[3] === 0x55) {
        const c = m[4], bu = (...a) => this.tx([0xF0, 0x7D, 0x42, 0x55, ...a, 0xF7]);
        if (c === 1) bu(0x41, this.ver);
        else if (c === 2) { this.armed = m[5]; this.cur = { bank: m[5], n: m[6] << 7 | m[7], ops: [] }; bu(0x42, m[5], 0); }
        else if (c === 3 || c === 4) { bu(0x43, this.armed < 0 ? 0x7F : this.armed, 0, this.cur ? this.cur.ops.length : 0, 0); if (this.cur) this.uploads.push(this.cur); this.cur = null; this.armed = -1; }
        else if (c === 5) {
          const b = m[5], s = m[6], p = b === 0x7F ? this.edit : this.banks[b] ? this.banks[b].get(s) : undefined;
          this.dumps++;
          if (p) {
            this.tx(BK.buildSingle(p.data, b === 0x7F ? 0x40 : s, b === 0x7F ? 0 : BK.bankByte(b)));
            if (p.x) this.tx(BK.buildExt(p.x, b === 0x7F ? 0x40 : s, b === 0x7F ? 0 : BK.bankByte(b)));
          }
          bu(0x53, b, s, p ? 0 : this.banks[b] ? 1 : 2, p && p.x ? 1 : 0);
        } else if (c === 6 && this.ver >= 4) {
          const s = m[5];
          if (this.armed < 0) bu(0x52, s, 4, 0);
          else { this.banks[this.armed].delete(s); this.cur.ops.push(["clear", s]); bu(0x52, s, 0, this.armed + 1); }
        } else if (c === 7 && this.ver >= 4) {
          const b = m[5];
          this.names++;
          if (!this.banks[b]) { bu(0x54, b, 0, 2); return; }
          for (let part = 0; part < 4; part++) {
            const e = [];
            for (let k = 0; k < 32; k++) {
              const p = this.banks[b].get(part * 32 + k);
              e.push(p ? 1 : 0, ...(p ? Array.from(p.data.subarray(240, 250)) : new Array(10).fill(0)));
            }
            bu(0x54, b, part, 0, ...e);
          }
        }
      } else if (m[0] === 0xF0 && m.length === 267 && m[1] === 0) {
        const data = Uint8Array.from(m.slice(9, 265));
        if (this.armed >= 0) {
          this.banks[this.armed].set(m[8], { data, x: null }); this.cur.ops.push(["single", m[8]]);
          if (++this.singles === this.muteAfter) { this.mute = true; return; }   // (this one stored, its answer lost)
        } else this.edit = { data, x: null };
        this.tx([0xF0, 0x7D, 0x42, 0x55, 0x50, m[8], 0, this.armed >= 0 ? this.armed + 1 : 0, 0xF7]);
      } else if (m[0] === 0xF0 && m[1] === 0x7D && m[2] === 0x49 && m[3] === 0x58) {
        const e = window.BK.parseExt(Uint8Array.from(m)), pp = m[6];
        let st = e && e.ok ? 0 : 1;
        if (!st && this.armed >= 0) { const p = this.banks[this.armed].get(pp); if (p) { p.x = e.x; this.cur.ops.push(["ext", pp]); } else st = 4; }
        this.tx([0xF0, 0x7D, 0x42, 0x55, 0x51, pp, st, this.armed >= 0 ? this.armed + 1 : 0, 0xF7]);
      }
    }
  }
  window.__mkFake = (ver) => { window.__fake = new FakeFM1(ver); return true; };
  navigator.requestMIDIAccess = async () => window.__fake.access;
  window.confirm = () => true;
};

// ---- files built here, independently of the page's code: singles and extension frames as the 1.19.8 page's backup
//      writes them (F0 00 20 33 01 00 10 bb pp <256> cs F7, bb = 3 + bank; F0 7D 49 58 01 bb pp n x.. cs F7) ----
function single(data, prog, bank) {
  const f = new Uint8Array(267);
  f.set([0xF0, 0, 0x20, 0x33, 0x01, 0, 0x10, bank, prog]);
  f.set(data, 9);
  let s = 0;
  for (let i = 5; i < 265; i++) s += f[i];
  f[265] = s & 0x7F; f[266] = 0xF7;
  return f;
}
function extf(x, prog, bank) {
  const f = [0xF0, 0x7D, 0x49, 0x58, 1, bank, prog, x.length, ...x];
  let s = 0;
  for (let i = 4; i < f.length; i++) s += f[i];
  return Uint8Array.from([...f, s & 0x7F, 0xF7]);
}
const own = (k, nm) => {
  const d = new Uint8Array(256).map((_, i) => (i * 7 + k * 17) % 128);
  [...nm.padEnd(10, " ")].slice(0, 10).forEach((c, i) => (d[240 + i] = c.charCodeAt(0)));
  return d;
};
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
const file = (name, bytes) => ({ name, mimeType: "application/octet-stream", buffer: Buffer.from(bytes) });
// a 1.19.8-style backup: bank A slots 0, 1, 50 (slot 1 with an extension of 21 values), bank C slots 3, 4
const X198 = [10, 3, 80, 60, 1, 0, 0, 40, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 9];
const old198 = cat(single(own(1, "OLD A001"), 0, 3), single(own(2, "OLD A002"), 1, 3), extf(X198, 1, 3), single(own(3, "OLD A051"), 50, 3),
                   single(own(4, "OLD C004"), 3, 5), single(own(5, "OLD C005"), 4, 5));

async function run(ver, lang = "de") {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1360, height: 1000 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  const errs = [];
  page.on("pageerror", (e) => errs.push(e.message + (process.env.DBG ? e.stack : "")));
  page.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
  await page.addInitScript(FAKE);
  await page.addInitScript(`window.__mkFake(${ver})`);
  await page.addInitScript(`try { localStorage.setItem("infekt.lang", "${lang}"); } catch (_) {}`);
  await page.goto(pathToFileURL(html).href + "#patches");
  await page.evaluate(() => { window.FWX = FW; window.BK = BK; });
  await page.click("#d-connect");
  await until(page, () => window.infekt.DEV.state === "ok" && window.infekt.bk.link);
  return { browser, page, errs };
}
const ev = (page, f, a) => page.evaluate(f, a);
const until = async (page, f, a, ms = 8000) => { try { await page.waitForFunction(f, a, { timeout: ms }); return true; } catch (_) { return false; } };
const idle = (page, ms = 20000) => until(page, () => !window.infekt.org.busy, null, ms);
const status = (page) => page.textContent("#org-status");
async function openOrg(page) {
  await page.click("#org-open");
  await until(page, () => window.infekt.org.DB.banks.some((b) => b.read) && !window.infekt.org.busy, null, 20000);
}
async function backupAll(page) {         // "Back up all banks": the saved file's bytes
  const n = await ev(page, () => window.infekt.bk.saved.length);
  await page.click("#org-dbakall");
  await until(page, (k) => window.infekt.bk.saved.length > k, n, 20000);
  return ev(page, () => { const f = window.infekt.bk.saved.at(-1); return { name: f.name, bytes: Array.from(f.bytes) }; });
}
async function pick(page, f) {           // the button, its file chooser, the file
  const [fc] = await Promise.all([page.waitForEvent("filechooser", { timeout: 5000 }), page.click("#org-drestore")]);
  await fc.setFiles(f);
}
const dlgOpen = (page) => until(page, () => document.getElementById("org-confirm").open, null, 20000);
const dlgText = (page) => page.evaluate(() => ({ h: document.getElementById("org-confirmh").textContent, lead: document.getElementById("org-confirmn").textContent,
  lines: [...document.querySelectorAll("#org-confirmlist li")].map((x) => x.textContent), note: document.getElementById("org-confirmnote").textContent,
  go: document.getElementById("org-confirmyes").textContent, cancel: !document.getElementById("org-confirmno").hidden }));
const devState = (page) => ev(page, () => window.__fake.banks.map((m) => [...m.entries()].sort((a, b) => a[0] - b[0])
  .map(([s, p]) => s + ":" + Array.from(p.data).join(",") + ":" + (p.x ? Array.from(p.x).join(",") : ""))));
async function restoreRun(page, f) {     // pick, confirm, wait for the summary: {conf, sum}
  await pick(page, f);
  if (!(await dlgOpen(page))) return { conf: null, sum: null };
  const conf = await dlgText(page);
  await page.click("#org-confirmyes");
  await until(page, () => !document.getElementById("org-confirm").open, null, 3000);
  const done = await until(page, () => document.getElementById("org-confirm").open && !window.infekt.org.busy, null, 60000);
  const sum = done ? await dlgText(page) : null;
  return { conf, sum };
}

// ======================= version 4: six banks =======================
{
  const { browser, page, errs } = await run(4);
  // ---- before: the backup in the upload (keep the slot numbers): refused, two singles on one slot
  const bak0 = await ev(page, () => { const F = window.__fake, BK = window.BK, fr = [];
    F.banks.forEach((m, b) => [...m.keys()].sort((x, y) => x - y).forEach((s) => fr.push(BK.buildSingle(m.get(s).data, s, BK.bankByte(b)))));
    return Array.from(BK.syxOf(fr)); });
  await page.setInputFiles("#b-file", [file("InfeKt_Backup_ABCDEF.syx", Uint8Array.from(bak0))]);
  await page.check("input[name=b-slots][value=keep]");
  await page.click("#b-upload");
  await page.waitForTimeout(300);
  const upSt = await page.textContent("#b-status").catch(() => "");
  info(`before: the upload with "keep the numbers" on a backup of six banks: ${JSON.stringify(upSt.trim())}; uploads ${await ev(page, () => window.__fake.uploads.length)}`);
  await page.click("#b-clear");
  // ---- before: the manager opens a backup whose banks use different slots as ONE local bank (the bank bytes lost)
  await openOrg(page);
  const split = cat(single(own(10, "X A001"), 0, 3), single(own(11, "X B011"), 10, 4));
  await page.setInputFiles("#org-lfile", [file("two.syx", split)]);
  await until(page, () => window.infekt.org.LB.banks.length >= 1);
  info(`before: a backup of A001 and B011 opened in the manager: ${await ev(page, () => window.infekt.org.LB.banks.length)} local bank(s) (` +
       `${await ev(page, () => window.infekt.org.LB.banks.map((b) => b.name + ": " + b.slots.map((x, i) => (x ? i + 1 : 0)).filter(Boolean).join("+")).join("; "))}), ` +
       "copying a local bank with gaps to the FM-1 packs its patches into consecutive slots (transfer: the filled slots only)");

  // ---- backup all, then change the FM-1: slots wiped, one changed, one added where the backup had none
  const B1 = await backupAll(page);
  const p1 = await ev(page, (b) => { const p = window.BK.parseFile(Uint8Array.from(b)); return { n: p.singles.length, ext: p.ext }; }, B1.bytes);
  check(`backup of all banks: ${B1.name}, ${p1.n} patches, ${p1.ext} extension`, B1.name === "InfeKt_Backup_ABCDEF.syx" && p1.n === 41 + 11 + 1 + 3 + 1 + 128 && p1.ext === 1);
  const before = await devState(page);
  await ev(page, () => {
    const F = window.__fake;
    for (const s of [0, 5, 39, 127]) F.banks[0].delete(s);
    F.banks[1].delete(64);                 // (the one with the extension)
    F.banks[1].set(3, { data: window.__patch(999, "CHANGED"), x: null });
    for (let s = 0; s < 128; s += 2) F.banks[5].delete(s);
    F.banks[2].set(90, { data: window.__patch(990, "NEW C091"), x: null });   // (not in the backup: stays)
  });
  if (shots) {
    await page.evaluate(() => document.getElementById("org-drestore").scrollIntoView({ block: "center" }));
    await page.screenshot({ path: shots + "/restore-button-de.png" });
  }
  check("the button beside \"Alle Bänke sichern\"", (await page.textContent("#org-drestore")) === "Alle Bänke wiederherstellen" &&
        await ev(page, () => document.getElementById("org-dbakall").nextElementSibling.id === "org-drestore"));
  const up0 = await ev(page, () => window.__fake.uploads.length);
  // ---- restore: the confirmation, cancelled first
  await pick(page, file(B1.name, Uint8Array.from(B1.bytes)));
  await dlgOpen(page);
  let c = await dlgText(page);
  check(`the confirmation: ${c.lead}`, c.h === "Bänke aus der Sicherung wiederherstellen?" && /185 Patches/.test(c.lead) && /Bank A, B, C, D, E, F/.test(c.lead) &&
        /nichts wird geleert/.test(c.lead) && c.lines[0] === "Bank A: 41 Patches (A001 … A128)" && c.lines.length === 6 && c.cancel && c.go === "Wiederherstellen");
  if (shots) await page.screenshot({ path: shots + "/restore-confirm-de.png" });
  await page.click("#org-confirmno");
  check("cancelled: nothing written, nothing queued", await ev(page, (k) => window.__fake.uploads.length === k && window.infekt.org.DB.banks.every((b) => !b.pending.size), up0) &&
        /Nicht wiederhergestellt/.test(await status(page)));
  // ---- and run
  const r1 = await restoreRun(page, file(B1.name, Uint8Array.from(B1.bytes)));
  check(`the summary: ${r1.sum && r1.sum.lead}`, r1.sum && r1.sum.h === "Wiederherstellung fertig" && /185 Patches/.test(r1.sum.lead) && !r1.sum.cancel &&
        r1.sum.lines.includes("Bank F: 128 geschrieben."));
  if (shots) await page.screenshot({ path: shots + "/restore-done-de.png" });
  await page.click("#org-confirmyes");
  check("nothing queued afterwards, the names read back, the status line", await ev(page, () => window.infekt.org.DB.banks.every((b) => !b.pending.size)) &&
        await ev(page, () => window.__fake.names >= 12) && /Wiederhergestellt: 185/.test(await status(page)));
  const ups = await ev(page, (k) => window.__fake.uploads.slice(k).map((u) => ({ bank: u.bank, n: u.n, ops: u.ops.map((o) => o[0]) })), up0);
  check(`one upload per bank, singles (and the extension) only, no slot cleared: ${ups.map((u) => u.bank + ":" + u.n).join(" ")}`,
        ups.length === 6 && ups.map((u) => u.bank).join() === "0,1,2,3,4,5" && ups.every((u) => !u.ops.includes("clear")) &&
        ups[1].ops.filter((o) => o === "ext").length === 1);
  const after = await devState(page);
  check("the FM-1 as backed up, the slot not in the file (C091) kept", after.every((b, k) => k === 2 || b.join("|") === before[k].join("|")) &&
        after[2].length === before[2].length + 1 && after[2].some((x) => x.startsWith("90:")));
  await ev(page, () => window.__fake.banks[2].delete(90));
  const B2 = await backupAll(page);
  check("a backup after the restore equals the first byte for byte", B2.bytes.length === B1.bytes.length && B2.bytes.every((v, i) => v === B1.bytes[i]));

  // ---- a backup as the 1.19.8 page writes it (built here), as .syx and as .mid
  const r2 = await restoreRun(page, file("InfeKt_Backup_ABCDEF.syx", old198));
  check(`1.19.8 backup (.syx): banks A and C (${r2.conf && r2.conf.lines.join(" / ")})`, r2.sum && r2.sum.h === "Wiederherstellung fertig" &&
        r2.conf.lines.join("|") === "Bank A: 3 Patches (A001 … A051)|Bank C: 2 Patches (C004 … C005)");
  await page.click("#org-confirmyes");
  const okOld = (page) => ev(page, (X) => {
    const F = window.__fake, nm = (b, s) => F.banks[b].get(s) && window.BK.nameOf(F.banks[b].get(s).data);
    return nm(0, 0) === "OLD A001" && nm(0, 1) === "OLD A002" && nm(0, 50) === "OLD A051" && nm(2, 3) === "OLD C004" && nm(2, 4) === "OLD C005" &&
           F.banks[0].get(1).x && X.every((v, i) => F.banks[0].get(1).x[i] === v) && nm(0, 2) === "DEV 002" && F.banks[1].size === 11;
  }, X198);
  check("1.19.8 backup: its patches at their slots, the extension with them, the other slots and banks as they were", await okOld(page));
  const mid = await ev(page, (b) => { const BK = window.BK; return Array.from(BK.midOf(BK.framesOfSyx(Uint8Array.from(b)))); }, Array.from(old198));
  await ev(page, () => { const F = window.__fake; F.banks[0].delete(0); F.banks[2].delete(4); });
  const r3 = await restoreRun(page, file("InfeKt_Backup_ABCDEF.mid", Uint8Array.from(mid)));
  await page.click("#org-confirmyes").catch(() => {});
  check("1.19.8 backup (.mid): the same", r3.sum && r3.sum.h === "Wiederherstellung fertig" && await okOld(page));

  // ---- a file of two banks (B, D)
  const two = cat(single(own(20, "TWO B002"), 1, 4), single(own(21, "TWO B128"), 127, 4), single(own(22, "TWO D010"), 9, 6));
  const pre = await devState(page);
  const up1 = await ev(page, () => window.__fake.uploads.length);
  const r4 = await restoreRun(page, file("two.syx", two));
  await page.click("#org-confirmyes").catch(() => {});
  const post = await devState(page);
  check(`two banks: only B and D written (${r4.conf && r4.conf.lead})`, r4.sum && /Bank B, D/.test(r4.conf.lead) &&
        await ev(page, (k) => window.__fake.uploads.slice(k).map((u) => u.bank).join() === "1,3", up1) &&
        [0, 2, 4, 5].every((k) => post[k].join("|") === pre[k].join("|")) && post[1].length === pre[1].length + 1 && post[3].length === pre[3].length + 1 &&
        await ev(page, () => window.BK.nameOf(window.__fake.banks[1].get(1).data) === "TWO B002" && window.BK.nameOf(window.__fake.banks[1].get(0).data) === "B 0"));

  // ---- files that are not a backup: refused, nothing sent
  const up2 = await ev(page, () => window.__fake.uploads.length);
  const wrong = [
    ["a bank file (bank byte 1)", file("mybank.syx", cat(...Array.from({ length: 5 }, (_, k) => single(own(k, "LOC " + k), k, 1)))), /Bank-Byte 1\)/],
    ["the edit buffer's single (bank byte 0)", file("edit.syx", single(own(1, "EDIT"), 0x40, 0)), /Bank-Byte 0\)/],
    ["a slot twice", file("twice.syx", cat(single(own(1, "ONE"), 7, 3), single(own(2, "TWO"), 7, 3))), /Platz A008 kommt zweimal vor/],
    ["no singles", file("junk.syx", Uint8Array.from([0xF0, 0x7D, 0x01, 0xF7, 1, 2, 3])), /keine Single-Dumps/],
    ["bank bytes mixed (3 and 1)", file("mixed.syx", cat(single(own(1, "A"), 0, 3), single(own(2, "B"), 1, 1))), /Bank-Byte 1\)/],
  ];
  for (const [what, f, re] of wrong) {
    await pick(page, f);
    await page.waitForTimeout(300);
    const s = await status(page);
    check(`not a backup, ${what}: refused (${s})`, re.test(s) && /keine Sicherung der Bänke/.test(s) && /Nichts geschrieben/.test(s) &&
          !(await ev(page, () => document.getElementById("org-confirm").open)) && await ev(page, (k) => window.__fake.uploads.length === k, up2));
  }
  // ---- a damaged single in a backup: skipped and named
  // (in a .mid: a .syx frame with a byte >= 80 inside ends at it and is no single at all)
  const dmg = single(own(30, "DAMAGED"), 2, 3); dmg[30] = 0x80;
  const dmgMid = await ev(page, (fr) => Array.from(window.BK.midOf(fr.map((f) => Uint8Array.from(f)))), [Array.from(single(own(31, "FINE A001"), 0, 3)), Array.from(dmg)]);
  const r5 = await restoreRun(page, file("dmg.mid", Uint8Array.from(dmgMid)));
  await page.click("#org-confirmyes").catch(() => {});
  check(`a damaged single: skipped, named (${r5.conf && r5.conf.lines.join(" / ")})`, r5.sum && r5.conf.lines.includes("Übersprungen: 1 beschädigte Patches (A003).") &&
        await ev(page, () => window.BK.nameOf(window.__fake.banks[0].get(0).data) === "FINE A001" && window.BK.nameOf(window.__fake.banks[0].get(2).data) === "DEV 002"));

  // ---- queued changes: refused (write or discard first), the file chooser not opened
  await page.click('#org-dtabs button[data-b="0"]');
  await page.click('#org-dlist .orow[data-i="3"]'); await page.click("#org-clear");
  check("a change queued", await ev(page, () => window.infekt.org.DB.banks[0].pending.size === 1));
  let chooser = false;
  page.once("filechooser", () => { chooser = true; });
  await page.click("#org-drestore");
  await page.waitForTimeout(300);
  check(`queued changes: refused (${await status(page)})`, !chooser && /1 Änderungen sind für das FM-1 vorgemerkt/.test(await status(page)));
  await page.click("#org-ddiscard");

  // ---- the cable pulled after 50 singles (in bank B), then the restore again
  await ev(page, () => { const F = window.__fake; F.singles = 0; F.muteAfter = 50; for (const s of [0, 1, 2]) F.banks[1].delete(s); F.banks[3].clear(); });
  const t0 = Date.now();
  const r6 = await restoreRun(page, file(B1.name, Uint8Array.from(B1.bytes)));
  check(`cable pulled: a summary of what was written (${r6.sum && r6.sum.lead}; ${Math.round((Date.now() - t0) / 1000)} s)`, r6.sum && r6.sum.h === "Wiederherstellung nicht fertig" &&
        /41 von 185 Patches geschrieben/.test(r6.sum.lead) && r6.sum.lines[0] === "Bank A: 41 geschrieben." && /Bank B: nicht geschrieben \(11\)/.test(r6.sum.lines[1]) &&
        /Bank F: nicht geschrieben \(128\)/.test(r6.sum.lines[5]) && /noch einmal mit derselben Datei/.test(r6.sum.note));
  if (shots) await page.screenshot({ path: shots + "/restore-failed-de.png" });
  await page.click("#org-confirmyes").catch(() => {});
  check("nothing left queued after the failure, the button usable", await ev(page, () => window.infekt.org.DB.banks.every((b) => !b.pending.size)) &&
        !(await page.isDisabled("#org-drestore")) && /abgebrochen/.test(await status(page)));
  await ev(page, () => { window.__fake.mute = false; window.__fake.muteAfter = -1; });
  const r7 = await restoreRun(page, file(B1.name, Uint8Array.from(B1.bytes)));
  await page.click("#org-confirmyes").catch(() => {});
  await ev(page, () => { const F = window.__fake; F.banks[0].delete(50); F.banks[2].delete(3); F.banks[2].delete(4);
    F.banks[1].delete(127); F.banks[3].delete(9); });   // (the patches the later files added; the file's A001 is in it)
  const B3 = await backupAll(page);
  check("run again after the failure: written, a backup equal to the first byte for byte", r7.sum && r7.sum.h === "Wiederherstellung fertig" &&
        B3.bytes.length === B1.bytes.length && B3.bytes.every((v, i) => v === B1.bytes[i]));

  // ---- English: the texts, the screenshots
  await page.click("#lang");
  check("English: the button", (await page.textContent("#org-drestore")) === "Restore all banks" && (await page.textContent("#org-dbakall")) === "Back up all banks");
  if (shots) {
    await page.evaluate(() => document.getElementById("org-drestore").scrollIntoView({ block: "center" }));
    await page.screenshot({ path: shots + "/restore-button-en.png" });
  }
  await ev(page, () => { const F = window.__fake; for (const s of [0, 5]) F.banks[0].delete(s); });
  await pick(page, file(B1.name, Uint8Array.from(B1.bytes)));
  await dlgOpen(page);
  c = await dlgText(page);
  check(`English confirmation: ${c.lead}`, c.h === "Restore banks from the backup?" && /185 patches will be written back/.test(c.lead) && /nothing is cleared/.test(c.lead) && c.go === "Restore");
  if (shots) await page.screenshot({ path: shots + "/restore-confirm-en.png" });
  await page.click("#org-confirmyes");
  await until(page, () => !document.getElementById("org-confirm").open, null, 3000);
  await until(page, () => document.getElementById("org-confirm").open && !window.infekt.org.busy, null, 60000);
  c = await dlgText(page);
  check(`English summary: ${c.lead}`, c.h === "Restore finished" && /Restored: 185 patches in bank A, B, C, D, E, F/.test(c.lead) && c.go === "Close");
  if (shots) await page.screenshot({ path: shots + "/restore-done-en.png" });
  await page.click("#org-confirmyes");
  // the ordinary write's confirmation is as before (its own texts again after the restore's)
  await page.click('#org-dlist .orow[data-i="3"]'); await page.click("#org-clear"); await page.click("#org-dwrite");
  await dlgOpen(page);
  c = await dlgText(page);
  check("the ordinary write's confirmation unchanged after a restore", c.h === "Write to the FM-1?" && c.lines.length === 1 && /A004: clear/.test(c.lines[0]) && c.cancel && c.go === "Write" &&
        /Back up first/.test(c.note));
  await page.click("#org-confirmno");
  await page.click("#org-ddiscard");
  check("no page errors", !errs.length);
  if (errs.length) console.log(errs.join("\n"));
  await browser.close();
}

// ======================= version 2: banks A-C only, no names, no clearing =======================
{
  const { browser, page, errs } = await run(2, "en");
  await openOrg(page);
  await idle(page);
  const full = await ev(page, () => { const F = window.__fake, BK = window.BK, fr = [];
    F.banks.forEach((m, b) => [...m.keys()].sort((x, y) => x - y).forEach((s) => fr.push(...BK.exportFrames([{ data: m.get(s).data, x: m.get(s).x, prog: s, bank: BK.bankByte(b) }]))));
    return Array.from(BK.syxOf(fr)); });
  const before = await ev(page, () => window.__fake.banks.map((m) => m.size));
  await ev(page, () => { const F = window.__fake; F.banks[0].delete(7); F.banks[1].delete(64); F.banks[2].delete(5); F.banks[3].clear(); });
  const up0 = await ev(page, () => window.__fake.uploads.length);
  const r = await restoreRun(page, file("InfeKt_Backup_ABCDEF.syx", Uint8Array.from(full)));
  check(`banks A-C: D-F skipped and named (${r.conf && r.conf.lines.slice(-1)[0]})`, r.conf && /bank A, B, C,/.test(r.conf.lead) &&
        r.conf.lines.includes("Skipped: 132 patches for bank D, E, F (this FM-1 has banks A–C).") && r.sum && r.sum.h === "Restore finished");
  if (shots) {
    await page.screenshot({ path: shots + "/restore-done-3banks-en.png" });
  }
  await page.click("#org-confirmyes").catch(() => {});
  check("banks A-C written (one upload each), D-F not touched", await ev(page, (k) => window.__fake.uploads.slice(k).map((u) => u.bank).join() === "0,1,2", up0) &&
        await ev(page, (b) => { const F = window.__fake; return F.banks[0].size === b[0] && F.banks[1].size === b[1] && F.banks[1].get(64).x && F.banks[2].size === b[2] && F.banks[3].size === 0; }, before));
  check("no page errors (version 2)", !errs.length);
  if (errs.length) console.log(errs.join("\n"));
  await browser.close();
}
console.log(bad ? `${bad} FAILED` : "restore: all ok");
process.exit(bad ? 1 : 0);
