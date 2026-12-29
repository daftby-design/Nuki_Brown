/*
 * Nuki Brown card: lock status, guest door codes and activity for one Nuki lock.
 * Served and loaded automatically by the Nuki Brown integration.
 *
 *   type: custom:nuki-brown-card
 *   entity: lock.annexe_door          # the Nuki Brown lock
 *   title: The Annexe                 # optional, defaults to the lock's name
 *   image: /local/annexe.jpg          # optional header photo
 *   guide_image: /local/lock_guide.png  # optional "how to use the door" picture, shown and shared with guests
 *   show_unlock: false                # optional, adds an Unlock button
 */
const CARD_VERSION = "1.2.2";

const EVENTS = {
  unlocked: ["Unlocked", "mdi:lock-open-variant", "unlock"],
  locked: ["Locked", "mdi:lock", "lock"],
  unlatched: ["Opened", "mdi:door-open", "unlock"],
  lock_n_go: ["Locked (Lock 'n' Go)", "mdi:lock", "lock"],
  lock_n_go_unlatch: ["Opened (Lock 'n' Go)", "mdi:door-open", "unlock"],
  door_opened: ["Door opened", "mdi:door-open", "door"],
  door_closed: ["Door closed", "mdi:door-closed", "door"],
  door_warning: ["Door warning", "mdi:alert", "fail"],
  door_sensor_jammed: ["Door sensor jammed", "mdi:alert", "fail"],
  doorbell: ["Doorbell", "mdi:bell", "door"],
  firmware_update: ["Firmware updated", "mdi:update", "info"],
  initialized: ["Lock set up", "mdi:cog", "info"],
  calibrated: ["Lock calibrated", "mdi:cog", "info"],
};
const HOW = {
  keypad: "Keypad", fingerprint: "Fingerprint", app: "Nuki app", manual: "By hand", button: "Button on the lock",
  automatic: "Automatically", web: "Home Assistant / Nuki Web", auto_lock: "Auto-lock", accessory: "Keypad",
};
const LOCK_TEXT = {
  locked: "Locked", unlocked: "Unlocked", locking: "Locking…", unlocking: "Unlocking…", open: "Open",
  opening: "Opening…", jammed: "Motor blocked", unavailable: "Offline", unknown: "Unknown",
};

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pad = (n) => String(n).padStart(2, "0");
const isoDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

class NukiBrownCard extends HTMLElement {
  static getStubConfig(hass) {
    const lock = Object.values(hass.entities || {}).find((e) => e.platform === "nuki_brown" && e.entity_id.startsWith("lock."));
    return { entity: lock ? lock.entity_id : "lock.your_nuki_lock" };
  }

  setConfig(config) {
    if (!config || !config.entity || !String(config.entity).startsWith("lock.")) {
      throw new Error("Set 'entity' to your Nuki Brown lock, for example lock.annexe_door");
    }
    this._config = { show_unlock: false, ...config };
    this._ui = { form: false, send: null, result: null, ended: false, activity: false, tools: false, error: "", busy: "" };
    this._form = {};
    this._sig = null;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.addEventListener("click", (e) => this._click(e));
      this.shadowRoot.addEventListener("input", (e) => this._input(e));
      this.shadowRoot.addEventListener("change", (e) => this._input(e));
      this.shadowRoot.addEventListener("focusout", () => { if (this._pending) setTimeout(() => this._maybeRender(true), 0); });
    }
    this._render(true);
  }

  set hass(hass) {
    this._hass = hass;
    this._maybeRender(false);
  }

  getCardSize() { return 9; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }

  // ---------- data ----------
  _ents() {
    const h = this._hass;
    const lockReg = h.entities?.[this._config.entity];
    const dev = lockReg?.device_id;
    const mine = Object.values(h.entities || {}).filter((e) => dev && e.device_id === dev && e.platform === "nuki_brown");
    const byKey = (k) => mine.find((e) => e.translation_key === k)?.entity_id;
    const byClass = (domain, cls) => mine.find((e) => e.entity_id.startsWith(domain + ".") &&
      h.states[e.entity_id]?.attributes?.device_class === cls && !e.translation_key)?.entity_id;
    return {
      lock: this._config.entity,
      codes: byKey("active_codes"), next: byKey("next_arrival"), activity: byKey("last_activity"),
      doorState: byKey("door"), door: byClass("binary_sensor", "door"), battery: byClass("sensor", "battery"),
      lockBattery: byKey("lock_battery"), keypadBattery: byKey("keypad_battery"), connected: byKey("connected"),
      check: byKey("check_bookings"), sync: byKey("sync"), clean: byKey("delete_expired"),
    };
  }

  _st(id) { return id ? this._hass.states[id] : undefined; }

  _maybeRender(force) {
    if (!this._hass || !this._config) return;
    const e = this._ents();
    const sig = Object.values(e).map((id) => this._st(id)).concat([this._hass.themes?.darkMode]);
    const same = this._sig && sig.length === this._sig.length && sig.every((s, i) => s === this._sig[i]);
    if (same && !force) return;
    // Don't redraw while someone is typing in the form; redraw when they leave the field.
    const active = this.shadowRoot?.activeElement;
    if (!force && active && active.closest?.("form")) { this._pending = true; return; }
    this._pending = false;
    this._sig = sig;
    this._render();
  }

  _tz() { return this._hass?.config?.time_zone; }

  _nice(iso) {
    if (!iso) return "";
    const d = new Date(iso), tz = this._tz();
    const day = d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: tz });
    const t = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: tz });
    return `${day}, ${t}`;
  }

  _message(code, from, until) {
    return [
      `Your door code is ${code}`, "",
      `It works from ${this._nice(from)} until ${this._nice(until)}.`, "",
      "To get in:", "Type your code on the keypad. The door will unlock.", "",
      "To lock the door from inside:", "1. Lift the handle up, then let it go.", "2. Press the button on the handle.", "",
      "To lock the door from outside:", "1. Lift the handle up, then let it go.", "2. Press the arrow button on the keypad.",
    ].join("\n");
  }

  _groups(codes) {
    const g = { now: [], soon: [], permanent: [], ended: [] };
    for (const c of codes || []) {
      if (c.status === "expired" || c.status === "disabled") g.ended.push(c);
      else if (!c.end) g.permanent.push(c);
      else if (c.status === "upcoming" || c.status === "sending") g.soon.push(c);
      else g.now.push(c);
    }
    const by = (a, b) => (a.start || "").localeCompare(b.start || "");
    g.now.sort(by); g.soon.sort(by); g.ended.sort((a, b) => by(b, a));
    g.permanent.sort((a, b) => (a.label || "").localeCompare(b.label || ""));
    return g;
  }

  // ---------- rendering ----------
  _render() {
    if (!this.shadowRoot || !this._config) return;
    if (!this._hass) { this.shadowRoot.innerHTML = `<ha-card><div class="pad">Loading…</div></ha-card>`; return; }
    const e = this._ents(), lock = this._st(e.lock);
    if (!lock) {
      this.shadowRoot.innerHTML = `${STYLE}<ha-card><div class="pad warn">Entity ${esc(this._config.entity)} not found.</div></ha-card>`;
      return;
    }
    const codesSt = this._st(e.codes), A = codesSt?.attributes || {};
    const groups = this._groups(A.codes);
    const ui = this._ui;
    const title = this._config.title || lock.attributes.friendly_name || "Door";

    const header = this._config.image
      ? `<div class="hero" style="background-image:url('${esc(this._config.image)}')"><div class="hero-text"><div class="eyebrow">Guest door codes</div><div class="h1">${esc(title)}</div></div></div>`
      : `<div class="head"><div class="eyebrow">Guest door codes</div><div class="h1">${esc(title)}</div></div>`;

    this.shadowRoot.innerHTML = `${STYLE}<ha-card>
      ${header}
      <div class="body">
        ${this._lockHtml(e, lock)}
        ${ui.error ? `<div class="banner bad"><ha-icon icon="mdi:alert-circle"></ha-icon><span>${esc(ui.error)}</span><button class="x" data-a="dismiss" aria-label="Dismiss">×</button></div>` : ""}
        ${ui.result ? this._resultHtml() : ui.form ? this._formHtml(A) : `<button class="btn primary wide big" data-a="new"><ha-icon icon="mdi:plus"></ha-icon>New door code</button>`}
        ${this._section("Staying now", groups.now, "No one has a working guest code right now.")}
        ${this._section("Coming up", groups.soon, "No upcoming guest codes. Booking.com codes appear the day before arrival.")}
        ${this._section("Permanent codes", groups.permanent, "No permanent codes.", "perm")}
        ${this._fold("ended", `Ended codes${groups.ended.length ? ` (${groups.ended.length})` : ""}`,
          groups.ended.length ? groups.ended.map((c) => this._codeHtml(c, "ended")).join("") : `<p class="empty">None.</p>`)}
        ${this._activitySection(e)}
        ${this._fold("tools", "Something not right?", this._toolsHtml(e))}
      </div>
    </ha-card>`;
  }

  _lockHtml(e, lock) {
    const s = lock.state, h = this._hass;
    const locked = s === "locked", moving = ["locking", "unlocking", "opening"].includes(s);
    const bad = ["jammed", "unavailable", "unknown"].includes(s);
    const cls = moving ? "wait" : bad ? "bad" : locked ? "ok" : "open";
    const icon = moving ? "mdi:lock-clock" : locked ? "mdi:lock" : bad ? "mdi:lock-alert" : "mdi:lock-open-variant";
    const chips = [];
    const door = this._st(e.door), doorState = this._st(e.doorState);
    if (door && !["unavailable", "unknown"].includes(door.state)) {
      chips.push(door.state === "on" ? ["warn", "mdi:door-open", "Door open"] : ["", "mdi:door-closed", "Door closed"]);
    } else if (doorState && doorState.state !== "unknown") {
      chips.push(["", "mdi:door", h.formatEntityState ? h.formatEntityState(doorState) : doorState.state]);
    }
    const batt = this._st(e.battery), lowLock = this._st(e.lockBattery)?.state === "on";
    if (batt && !isNaN(parseFloat(batt.state))) {
      const pct = Math.round(parseFloat(batt.state));
      const lvl = Math.min(100, Math.max(10, Math.round(pct / 10) * 10));
      chips.push([lowLock || pct <= 20 ? "bad" : pct <= 40 ? "warn" : "", pct >= 95 ? "mdi:battery" : `mdi:battery-${lvl === 100 ? "" : lvl}`.replace(/-$/, ""), `Battery ${pct}%`]);
    } else {
      chips.push(lowLock ? ["bad", "mdi:battery-alert", "Battery low"] : ["", "mdi:battery", "Battery OK"]);
    }
    if (this._st(e.keypadBattery)?.state === "on") chips.push(["bad", "mdi:battery-alert", "Keypad battery low"]);
    if (this._st(e.connected)?.state === "off") chips.push(["bad", "mdi:cloud-off-outline", "Not connected"]);
    const busy = this._ui.busy === "lock";
    const lockBtn = `<button class="btn ${locked ? "" : "primary"}" data-a="lock" ${busy || moving || s === "unavailable" ? "disabled" : ""}>
        <ha-icon icon="mdi:lock"></ha-icon>${busy ? "Locking…" : locked ? "Lock again" : "Lock now"}</button>`;
    const unlockBtn = this._config.show_unlock
      ? `<button class="btn" data-a="unlock" ${moving || s === "unavailable" ? "disabled" : ""}><ha-icon icon="mdi:lock-open-variant"></ha-icon>Unlock</button>` : "";
    const changed = lock.last_changed ? `since ${this._nice(lock.last_changed)}` : "";
    return `<div class="lockcard">
      <div class="lc-top">
        <div class="pad-ic ${cls}"><ha-icon icon="${icon}"></ha-icon></div>
        <div class="grow"><div class="lc-state">${esc(LOCK_TEXT[s] || s)}</div><div class="sub">${esc(changed)}</div></div>
      </div>
      <div class="chips">${chips.map(([c, i, t]) => `<span class="chip ${c}"><ha-icon icon="${i}"></ha-icon>${esc(t)}</span>`).join("")}</div>
      <div class="row">${lockBtn}${unlockBtn}</div>
    </div>`;
  }

  _section(title, codes, empty, cls = "") {
    return `<div class="sec ${cls}"><div class="h2">${esc(title)}</div>
      ${codes.length ? codes.map((c) => this._codeHtml(c, cls === "perm" ? "perm" : "live")).join("") : `<p class="empty">${esc(empty)}</p>`}</div>`;
  }

  _codeHtml(c, kind) {
    const tag = c.status === "sending" ? ["warn", "Sending to lock…"] : c.status === "disabled" ? ["off", "Switched off"]
      : kind === "ended" ? ["off", "Ended"] : kind === "perm" ? ["", "Always on"]
      : c.status === "upcoming" ? ["off", "Upcoming"] : ["", "Working now"];
    const via = (c.name || "").startsWith(this._prefix()) ? "Booked on Booking.com" : /airbnb/i.test(c.name || "") ? "Airbnb" : "";
    const when = c.start && c.end ? `${this._nice(c.start)} → ${this._nice(c.end)}` : c.end ? `Until ${this._nice(c.end)}`
      : c.start ? `From ${this._nice(c.start)}, never expires` : "Works at any time, never expires";
    const open = this._ui.send === c.name;
    const actions = [];
    if (c.code && kind !== "ended") {
      actions.push(`<button class="btn sm" data-a="copy" data-v="${esc(c.code)}"><ha-icon icon="mdi:content-copy"></ha-icon>Copy</button>`);
      if (c.start && c.end) actions.push(`<button class="btn sm ${open ? "on" : ""}" data-a="send" data-n="${esc(c.name)}"><ha-icon icon="mdi:send"></ha-icon>Send</button>`);
    }
    if (c.status !== "sending") actions.push(`<button class="btn sm danger" data-a="remove" data-n="${esc(c.name)}" data-l="${esc(c.label)}"><ha-icon icon="mdi:delete-outline"></ha-icon>Remove</button>`);
    return `<div class="code-card ${kind}">
      <div class="top"><div><div class="who">${esc(c.label || c.name)}</div>${via ? `<div class="sub">${esc(via)}</div>` : ""}</div>
        <span class="tag ${tag[0]}">${esc(tag[1])}</span></div>
      ${c.code ? `<div class="digits">${esc(c.code)}</div>` : `<div class="sub nodigits">Nuki doesn't show this code. Check the Nuki app.</div>`}
      <div class="sub">${esc(when)}</div>
      ${actions.length ? `<div class="row">${actions.join("")}</div>` : ""}
      ${open ? this._sendHtml(c.code, c.start, c.end) : ""}
    </div>`;
  }

  _sendHtml(code, from, until) {
    const msg = this._message(code, from, until);
    const share = navigator.share ? `<button class="btn primary" data-a="share" data-c="${esc(code)}" data-f="${esc(from)}" data-u="${esc(until)}"><ha-icon icon="mdi:share-variant"></ha-icon>Share message${this._config.guide_image ? " and picture" : ""}</button>` : "";
    return `<div class="send">
      <div class="msg">${esc(msg).replace(esc(code), `<b>${esc(code)}</b>`)}</div>
      <div class="row wrap">${share}
        <button class="btn" data-a="copymsg" data-c="${esc(code)}" data-f="${esc(from)}" data-u="${esc(until)}"><ha-icon icon="mdi:content-copy"></ha-icon>Copy message</button>
        <a class="btn" href="sms:&body=${encodeURIComponent(msg)}"><ha-icon icon="mdi:message-text-outline"></ha-icon>Text</a>
        <a class="btn" href="mailto:?subject=${encodeURIComponent("Your door code")}&body=${encodeURIComponent(msg)}"><ha-icon icon="mdi:email-outline"></ha-icon>Email</a>
      </div>
      ${this._config.guide_image ? `<p class="sub">Door guide picture: press and hold to save it, then add it to your message.</p><img class="guide" src="${esc(this._config.guide_image)}" alt="How to use the door">` : ""}
    </div>`;
  }

  _formHtml(A) {
    const f = this._form, today = new Date(), tmw = new Date(Date.now() + 86400000);
    const arrive = f.arrive || isoDay(today), leave = f.leave || isoDay(tmw);
    const cin = (A.check_in || "15:00:00").slice(0, 5), cout = (A.check_out || "11:00:00").slice(0, 5);
    const busy = this._ui.busy === "create";
    return `<form class="form" autocomplete="off">
      <div class="h3">New door code</div>
      <label>Guest's name<input name="name" maxlength="20" placeholder="e.g. Sarah Jones" value="${esc(f.name || "")}"></label>
      <div class="two">
        <label>Arriving<input type="date" name="arrive" value="${esc(arrive)}" min="${isoDay(today)}"></label>
        <label>Leaving<input type="date" name="leave" value="${esc(leave)}" min="${esc(arrive)}"></label>
      </div>
      <p class="sub">Works from ${esc(cin)} on the arrival day until ${esc(cout)} on the leaving day.</p>
      <label class="check"><input type="checkbox" name="booking" ${f.booking ? "checked" : ""}> They booked on Booking.com</label>
      <label>Code <span class="sub">(optional)</span><input name="code" inputmode="numeric" maxlength="6" placeholder="Leave empty for a random code" value="${esc(f.code || "")}"></label>
      <div class="row">
        <button type="button" class="btn" data-a="cancel">Cancel</button>
        <button type="button" class="btn primary grow" data-a="create" ${busy ? "disabled" : ""}><ha-icon icon="mdi:dialpad"></ha-icon>${busy ? "Creating…" : "Create code"}</button>
      </div>
    </form>`;
  }

  _resultHtml() {
    const r = this._ui.result;
    return `<div class="form result">
      <div class="h3">Code ready</div>
      <div class="digits big">${esc(r.code)}</div>
      <p class="sub">It can take a few minutes to reach the door. Test it before the guest arrives if you can.</p>
      ${this._sendHtml(r.code, r.start, r.end)}
      <button class="btn wide" data-a="done">Done</button>
    </div>`;
  }

  _fold(key, title, inner) {
    const open = this._ui[key];
    return `<div class="fold ${open ? "open" : ""}"><button class="fold-h" data-a="fold" data-k="${key}" aria-expanded="${!!open}"><span>${esc(title)}</span><ha-icon icon="mdi:chevron-down"></ha-icon></button>
      ${open ? `<div class="fold-b">${inner}</div>` : ""}</div>`;
  }

  _activitySection(e) {
    const recent = this._st(e.activity)?.attributes?.recent || [];
    const open = this._ui.activity, more = recent.length - 3;
    const btn = more > 0
      ? `<button class="btn wide more" data-a="fold" data-k="activity" aria-expanded="${open}">${open ? "Show less" : `Show all activity (${more} more)`}</button>` : "";
    return `<div class="sec"><div class="h2">Activity</div>
      <div class="actbox">${this._activityHtml(open ? recent : recent.slice(0, 3))}</div>${btn}</div>`;
  }

  _activityHtml(recent) {
    if (!recent.length) return `<p class="empty">No activity recorded yet.</p>`;
    let day = "", out = "";
    for (const ev of recent) {
      const d = ev.date ? new Date(ev.date) : null;
      const label = d ? this._dayLabel(d) : "";
      if (label !== day) { day = label; out += `<div class="day">${esc(label)}</div>`; }
      let [what, icon, kind] = EVENTS[ev.event] || [ev.event, "mdi:information-outline", "info"];
      if (ev.wrong_code) { what = "Wrong code entered"; icon = "mdi:dialpad"; kind = "fail"; }
      else if (!ev.succeeded) { what += " (failed)"; kind = "fail"; }
      const sub = [kind === "door" ? "" : ev.by, kind === "door" ? "Door sensor" : HOW[ev.how] || ev.how].filter(Boolean).join(" · ");
      const t = d ? d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: this._tz() }) : "";
      out += `<div class="ev"><div class="dot ${kind}"><ha-icon icon="${icon}"></ha-icon></div>
        <div class="grow"><div class="w">${esc(what)}</div>${sub ? `<div class="sub">${esc(sub)}</div>` : ""}</div><time>${esc(t)}</time></div>`;
    }
    return out;
  }

  _dayLabel(d) {
    const tz = this._tz(), key = (x) => x.toLocaleDateString("en-CA", { timeZone: tz });
    const today = new Date(), yest = new Date(Date.now() - 86400000);
    if (key(d) === key(today)) return "Today";
    if (key(d) === key(yest)) return "Yesterday";
    return d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: tz });
  }

  _toolsHtml(e) {
    return `<p class="sub">New codes can take a few minutes to reach the door. If a code is missing or doesn't work yet, tap Sync with lock and give it a minute.</p>
      <div class="stack">
        ${e.check ? `<button class="btn" data-a="press" data-e="${esc(e.check)}"><ha-icon icon="mdi:calendar-refresh"></ha-icon>Check bookings now</button>` : ""}
        ${e.sync ? `<button class="btn" data-a="press" data-e="${esc(e.sync)}"><ha-icon icon="mdi:sync"></ha-icon>Sync with lock</button>` : ""}
        ${e.clean ? `<button class="btn" data-a="press" data-e="${esc(e.clean)}" data-confirm="Remove all ended codes from the lock?"><ha-icon icon="mdi:delete-clock"></ha-icon>Remove all ended codes</button>` : ""}
      </div>`;
  }

  _prefix() { return this._st(this._ents().codes)?.attributes?.code_prefix || "BDC "; }

  // ---------- actions ----------
  _input(ev) {
    const t = ev.target;
    if (!t.name || !t.closest("form")) return;
    if (t.name === "code") t.value = t.value.replace(/\D/g, "").slice(0, 6);
    this._form[t.name] = t.type === "checkbox" ? t.checked : t.value;
    if (t.name === "arrive" && ev.type === "change") {
      const leave = this.shadowRoot.querySelector('input[name="leave"]');
      const next = new Date(t.value + "T12:00"); next.setDate(next.getDate() + 1);
      if (leave) { leave.min = t.value; if (!leave.value || leave.value <= t.value) { leave.value = isoDay(next); this._form.leave = leave.value; } }
    }
  }

  async _click(ev) {
    const b = ev.target.closest("[data-a]");
    if (!b) return;
    const a = b.dataset.a, ui = this._ui, h = this._hass;
    try {
      if (a === "new") { this._form = {}; ui.form = true; ui.result = null; ui.error = ""; }
      else if (a === "cancel") { ui.form = false; }
      else if (a === "done") { ui.result = null; }
      else if (a === "dismiss") { ui.error = ""; }
      else if (a === "fold") { ui[b.dataset.k] = !ui[b.dataset.k]; }
      else if (a === "send") { ui.send = ui.send === b.dataset.n ? null : b.dataset.n; this._preloadGuide(); }
      else if (a === "copy") { await this._copy(b.dataset.v, "Code copied"); return; }
      else if (a === "copymsg") { await this._copy(this._message(b.dataset.c, b.dataset.f, b.dataset.u), "Message copied"); return; }
      else if (a === "share") { await this._share(this._message(b.dataset.c, b.dataset.f, b.dataset.u)); return; }
      else if (a === "lock" || a === "unlock") {
        if (!confirm(a === "lock" ? "Lock the door now?" : "Unlock the door now?")) return;
        ui.busy = "lock"; this._render();
        await h.callService("lock", a, { entity_id: this._config.entity });
        this._toast(a === "lock" ? "Lock sent. It usually takes a few seconds." : "Unlock sent.");
      }
      else if (a === "remove") {
        if (!confirm(`Remove the code for ${b.dataset.l}?\n\nIt will stop opening the door.`)) return;
        await h.callService("nuki_brown", "delete_code", { config_entry_id: this._entryId(), name: b.dataset.n });
        this._toast("Code removed. It can take a few minutes to leave the lock.");
      }
      else if (a === "press") {
        if (b.dataset.confirm && !confirm(b.dataset.confirm)) return;
        await h.callService("button", "press", { entity_id: b.dataset.e });
        this._toast("Done.");
      }
      else if (a === "create") { await this._create(); }
    } catch (err) {
      ui.error = err?.message || String(err);
    } finally {
      if (a === "lock" || a === "unlock") ui.busy = "";
    }
    this._render();
  }

  _entryId() {
    const id = this._st(this._ents().codes)?.attributes?.config_entry_id;
    if (!id) throw new Error("Couldn't find this lock's Nuki Brown settings. Update the integration and reload the page.");
    return id;
  }

  async _create() {
    const f = this._form, ui = this._ui;
    const form = this.shadowRoot.querySelector("form");
    if (form) for (const el of form.elements) if (el.name) f[el.name] = el.type === "checkbox" ? el.checked : el.value;
    const A = this._st(this._ents().codes)?.attributes || {};
    const name = (f.name || "").trim(), arrive = f.arrive || isoDay(new Date()), leave = f.leave || isoDay(new Date(Date.now() + 86400000));
    if (!name) throw new Error("Please enter the guest's name.");
    if (leave <= arrive) throw new Error("The leaving day must be after the arrival day.");
    if (f.code && !/^[1-9]{6}$/.test(f.code)) throw new Error("Codes are 6 digits using 1 to 9 (no zeros).");
    if (f.code && f.code.startsWith("12")) throw new Error("Codes can't start with 12.");
    const data = { config_entry_id: this._entryId(), name, start: `${arrive} ${(A.check_in || "15:00:00").slice(0, 8)}`,
                   end: `${leave} ${(A.check_out || "11:00:00").slice(0, 8)}`, booking_com: !!f.booking };
    if (f.code) data.code = f.code;
    ui.busy = "create"; ui.error = ""; this._render();
    try {
      const res = await this._hass.callWS({ type: "call_service", domain: "nuki_brown", service: "create_code",
                                            service_data: data, return_response: true });
      const r = res?.response || res;
      ui.result = { code: r.code, start: r.start, end: r.end };
      ui.form = false; this._form = {};
    } finally { ui.busy = ""; }
  }

  async _copy(text, done) {
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); ok = true; }
      else {
        const ta = document.createElement("textarea");
        ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
        document.body.append(ta); ta.select(); ok = document.execCommand("copy"); ta.remove();
      }
    } catch (e) { ok = false; }
    this._toast(ok ? done : "Couldn't copy. Press and hold the text to select it.");
  }

  _preloadGuide() {
    if (!this._config.guide_image || this._guideFile) return;
    fetch(this._config.guide_image).then((r) => r.ok ? r.blob() : null).then((b) => {
      if (b) this._guideFile = new File([b], "How to use the door.png", { type: b.type || "image/png" });
    }).catch(() => {});
  }

  async _share(msg) {
    const data = this._guideFile ? { text: msg + "\n\n", files: [this._guideFile] } : { text: msg };
    try {
      await navigator.share(navigator.canShare && !navigator.canShare(data) ? { text: msg } : data);
    } catch (e) {
      if (e?.name !== "AbortError") this._toast("Couldn't open sharing. Use Copy message instead.");
    }
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true }));
  }
}

// Status colours are mixed with the theme's text colour, so they darken in light mode and brighten in dark mode and stay
// readable (4.5:1) as text. --nb-fill is the solid button colour, kept dark enough for white text.
const STYLE = `<style>
:host{--nb-ink:var(--primary-text-color,#212121);
  --nb-ok:color-mix(in srgb,var(--success-color,#43a047) 60%,var(--nb-ink));--nb-warn:color-mix(in srgb,var(--warning-color,#ffa600) 45%,var(--nb-ink));
  --nb-bad:color-mix(in srgb,var(--error-color,#db4437) 62%,var(--nb-ink));--nb-accent:color-mix(in srgb,var(--primary-color,#03a9f4) 60%,var(--nb-ink));
  --nb-fill:color-mix(in srgb,var(--primary-color,#03a9f4) 75%,#000);
  font-family:-apple-system,BlinkMacSystemFont,var(--ha-font-family-body,Roboto),sans-serif;--nb-line:var(--divider-color,rgba(127,127,127,.25));--nb-mut:var(--secondary-text-color,#727272);
  --nb-soft:color-mix(in srgb,var(--nb-accent) 12%,transparent)}
ha-card{overflow:hidden}
.pad{padding:16px}.warn{color:var(--nb-bad)}
.hero{position:relative;height:150px;background:center/cover no-repeat var(--nb-fill)}
.hero::after{content:"";position:absolute;inset:0;background:linear-gradient(to top,rgba(0,0,0,.62),rgba(0,0,0,.05) 70%)}
.hero-text{position:absolute;left:16px;right:16px;bottom:14px;z-index:1;color:#fff}
.head{padding:16px 16px 0}
.eyebrow{font-size:13px;font-weight:600}
.head .eyebrow{color:var(--nb-mut)}
.h1{font-size:24px;font-weight:600;line-height:1.15;margin-top:2px}
.body{padding:12px 16px 16px}
.h2{font-size:15px;font-weight:600;color:var(--nb-mut);margin:18px 2px 8px}
.h3{font-size:18px;font-weight:600;margin-bottom:4px}
.sub{font-size:13px;color:var(--nb-mut);line-height:1.35}
.empty{color:var(--nb-mut);font-size:15px;margin:4px 2px}
.grow{flex:1;min-width:0}
.row{display:flex;gap:8px;margin-top:12px}.row.wrap{flex-wrap:wrap}
.stack{display:grid;gap:8px;margin-top:10px}
.btn{-webkit-appearance:none;appearance:none;display:inline-flex;align-items:center;justify-content:center;gap:6px;flex:1;min-width:0;
  font:inherit;font-size:15px;font-weight:600;padding:9px 12px;min-height:44px;border-radius:12px;cursor:pointer;
  border:1px solid var(--nb-line);background:var(--card-background-color,var(--ha-card-background,#fff));color:var(--primary-text-color);text-decoration:none;box-sizing:border-box}
.btn ha-icon{--mdc-icon-size:18px}
.btn.primary{background:var(--nb-fill);border-color:var(--nb-fill);color:var(--text-primary-color,#fff)}
.btn.danger{color:var(--nb-bad)}
.btn.on{border-color:var(--nb-accent);color:var(--nb-accent)}
.btn.sm{flex:1 1 auto;padding:6px}
.btn.wide{width:100%;flex:none;margin-top:10px}.btn.big{min-height:50px;font-size:17px;margin-top:14px}
.btn:disabled{opacity:.5;cursor:default}
.lockcard{border:1px solid var(--nb-line);border-radius:16px;padding:14px}
.lc-top{display:flex;gap:14px;align-items:center}
.pad-ic{width:52px;height:52px;border-radius:16px;display:flex;align-items:center;justify-content:center;flex:none;background:var(--nb-soft);color:var(--nb-accent)}
.pad-ic ha-icon{--mdc-icon-size:28px}
.pad-ic.ok{background:color-mix(in srgb,var(--nb-ok) 15%,transparent);color:var(--nb-ok)}
.pad-ic.open{background:color-mix(in srgb,var(--nb-warn) 18%,transparent);color:var(--nb-warn)}
.pad-ic.bad{background:color-mix(in srgb,var(--nb-bad) 15%,transparent);color:var(--nb-bad)}
.pad-ic.wait{background:var(--nb-line);color:var(--nb-mut)}
.lc-state{font-size:20px;font-weight:600}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}
.chip{display:inline-flex;align-items:center;gap:4px;font-size:13px;font-weight:600;padding:4px 10px 4px 7px;border-radius:99px;background:var(--nb-soft);color:var(--nb-accent)}
.chip ha-icon{--mdc-icon-size:16px}
.chip.warn{background:color-mix(in srgb,var(--nb-warn) 18%,transparent);color:var(--nb-warn)}
.chip.bad{background:color-mix(in srgb,var(--nb-bad) 15%,transparent);color:var(--nb-bad)}
.banner{display:flex;align-items:center;gap:8px;margin-top:12px;padding:10px 12px;border-radius:12px;font-size:15px}
.banner.bad{background:color-mix(in srgb,var(--nb-bad) 14%,transparent);color:var(--nb-bad)}
.banner span{flex:1}.x{border:0;background:none;color:inherit;font-size:20px;cursor:pointer;min-width:44px;min-height:44px;margin:-10px -12px -10px 0}
.code-card{border:1px solid var(--nb-line);border-radius:16px;padding:12px 14px;margin-bottom:10px}
.perm .code-card{border-left:4px solid var(--nb-accent)}
.code-card.ended .who,.code-card.ended .digits{color:var(--nb-mut)}
.top{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}
.who{font-weight:600;font-size:17px;line-height:1.25}
.tag{flex:none;font-size:13px;font-weight:600;padding:3px 9px;border-radius:99px;background:color-mix(in srgb,var(--nb-ok) 15%,transparent);color:var(--nb-ok)}
.tag.warn{background:color-mix(in srgb,var(--nb-warn) 18%,transparent);color:var(--nb-warn)}
.tag.off{background:transparent;border:1px solid var(--nb-line);color:var(--nb-mut)}
.digits{font:700 28px/1.1 ui-monospace,"SF Mono",Menlo,Consolas,monospace;letter-spacing:.14em;margin:10px 0 4px;-webkit-user-select:all;user-select:all}
.digits.big{font-size:40px;text-align:center;margin:12px 0}
.nodigits{margin:8px 0 4px}
.send{margin-top:12px;border-top:1px solid var(--nb-line);padding-top:12px}
.msg{white-space:pre-line;font-size:15px;line-height:1.45;background:var(--secondary-background-color,rgba(127,127,127,.08));border-radius:12px;padding:12px}
.guide{display:block;width:100%;height:auto;border-radius:12px;border:1px solid var(--nb-line);margin-top:8px}
.form{border:1px solid var(--nb-accent);border-radius:16px;padding:14px;margin-top:14px}
.form label{display:block;font-size:13px;font-weight:600;color:var(--nb-mut);margin-top:10px}
.form input:not([type=checkbox]){display:block;width:100%;box-sizing:border-box;margin-top:5px;font:inherit;font-size:16px;padding:10px 12px;min-height:44px;
  border-radius:10px;border:1px solid var(--nb-line);background:var(--card-background-color,#fff);color:var(--primary-text-color)}
.form input:focus{outline:2px solid var(--nb-accent);outline-offset:0}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:10px}
.check{display:flex!important;align-items:center;gap:10px;min-height:44px;font-size:15px!important;color:var(--primary-text-color)!important}
.check input{width:20px;height:20px;accent-color:var(--nb-accent)}
.fold{border:1px solid var(--nb-line);border-radius:14px;margin-top:10px}
.sec + .fold{margin-top:18px}
.fold-h{width:100%;display:flex;justify-content:space-between;align-items:center;padding:12px 14px;min-height:44px;border:0;background:none;font:inherit;font-weight:600;font-size:15px;color:var(--primary-text-color);cursor:pointer}
.fold-h ha-icon{transition:transform .2s;color:var(--nb-mut)}
.fold.open .fold-h ha-icon{transform:rotate(180deg)}
.fold-b{padding:0 14px 14px}
.day{font-size:13px;font-weight:600;color:var(--nb-mut);margin:12px 0 4px}
.actbox{border:1px solid var(--nb-line);border-radius:14px;padding:0 14px 4px}
.btn.more{margin-top:8px}
.ev{display:flex;gap:10px;align-items:center;padding:8px 0;border-bottom:1px solid var(--nb-line)}
.ev:last-child{border-bottom:0}
.dot{width:32px;height:32px;border-radius:10px;flex:none;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb,var(--nb-ok) 15%,transparent);color:var(--nb-ok)}
.dot ha-icon{--mdc-icon-size:18px}
.dot.unlock{background:color-mix(in srgb,var(--nb-warn) 18%,transparent);color:var(--nb-warn)}
.dot.door,.dot.info{background:var(--nb-line);color:var(--nb-mut)}
.dot.fail{background:color-mix(in srgb,var(--nb-bad) 15%,transparent);color:var(--nb-bad)}
.ev .w{font-weight:600;font-size:15px}
.ev time{font-size:13px;color:var(--nb-mut);font-variant-numeric:tabular-nums}
@media (prefers-reduced-motion:reduce){.fold-h ha-icon{transition:none}}
</style>`;

customElements.get("nuki-brown-card") || customElements.define("nuki-brown-card", NukiBrownCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "nuki-brown-card")) {
  window.customCards.push({
    type: "nuki-brown-card", name: "Nuki Brown", preview: true,
    description: "Lock status, guest door codes and activity for a Nuki Brown lock.",
    documentationURL: "https://github.com/daftby-design/Nuki_Brown",
  });
}
console.info(`%c NUKI-BROWN-CARD %c ${CARD_VERSION} `, "color:#fff;background:#2f5d50;font-weight:700", "color:#2f5d50;background:#e7f0ec");
