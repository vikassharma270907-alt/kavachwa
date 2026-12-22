"use strict";
const $ = id => document.getElementById(id);
const labels = {
  legacy:"Closed locally", open:"Open", assigned:"Assigned", in_progress:"In progress", needs_review:"Needs review",
  sending:"Sending", awaiting:"Awaiting reply", uncertain:"Send uncertain",
  confirmed:"Confirmed · CMS pending", resolved:"Closed", superseded:"Superseded"
};
const steps = {open:"assigned", assigned:"in_progress", in_progress:"awaiting", needs_review:"awaiting"};
const captions = {open:"Confirm assignment", assigned:"Start review"};
const active = status => !["resolved","superseded","legacy"].includes(status);
const time = stamp => stamp ? new Date(stamp * 1000).toLocaleString() : "Unknown";
let enabled = false, demo = false;

function preview() {
  $("length").textContent = $("draft").value.length + " / 500";
  const note = $("draft").value.trim() || "[your resolution]";
  $("sample").textContent = "KavachWA update: " + note + " Kya issue solve ho gaya? Reply YES CODE ya NO CODE.";
}

function controls() {
  const unavailable = saving || !!$("error").textContent;
  $("advance").disabled = unavailable || (steps[current?.status] === "awaiting" && !enabled);
  $("accept").disabled = $("decline").disabled = unavailable || !demo || !current?.token;
}

function timeline(c) {
  $("timeline").hidden = !c?.history?.length;
  $("history").replaceChildren(...(c?.history || []).map(event => {
    const li = document.createElement("li");
    li.textContent = labels[event.stage] || event.stage;
    const date = document.createElement("small");
    date.textContent = time(event.stamp);
    li.append(date);
    return li;
  }));
}
let cases = [], current, reading = false, saving = false;
let revision = 0;
const drafts = new Map();

function draw(preferred = current?.id) {
  const filter = $("filter").value;
  const rows = cases.filter(c => filter === "all" || filter === c.status ||
    (filter === "active" && active(c.status)));
  current = rows.find(c => c.id === preferred) || rows[0];
  $("count").textContent = rows.length + (rows.length === 1 ? " case" : " cases");
  $("empty").hidden = !!current;
  $("empty").textContent = "No cases in this view.";
  document.querySelector("article").hidden = !current;
  $("list").replaceChildren(...rows.map(c => {
    const button = document.createElement("button");
    button.textContent = c.desk + " · " + labels[c.status];
    const summary = document.createElement("small");
    summary.textContent = c.channel + " · " + c.id;
    button.append(summary);
    button.setAttribute("aria-current", String(c === current));
    button.disabled = saving;
    button.onclick = () => {
      $("notice").textContent = "";
      draw(c.id);
      $("list").querySelector('[aria-current=true]').focus({preventScroll:true});
    };
    return button;
  }));
  timeline(current);
  controls();
  if (!current) return;
  const c = current;
  const values = {
    desk:c.desk, stage:labels[c.status], reference:c.id, message:c.text,
    owner:c.owner || "Unassigned", channel:c.channel, note:c.note,
    verified:c.verified ? "Verified" : "Unverified",
    updated:time(c.updated)
  };
  for (const [key,value] of Object.entries(values)) $(key).textContent = value;
  $("stage").dataset.state = c.status;
  $("resolution").hidden = !c.note || !!c.prompt;
  $("sent").hidden = !c.prompt;
  $("prompt").textContent = c.prompt || "";
  $("simulation").hidden = !demo || c.status !== "awaiting";
  const request = steps[c.status] === "awaiting";
  const blocked = !c.verified ? "Waiting for CMS verification." :
    !c.owner ? "A reviewer must be assigned before review." : "";
  const reasons = {
    needs_review:"The customer declined the previous resolution. Review the case and propose a new outcome.",
    sending:"The confirmation request is being processed. Do not resend.",
    awaiting:"Waiting for YES or HAAN to confirm, or NO or NAHI to decline, with the matching code.",
    uncertain:"Delivery is uncertain. Check the original conversation before taking further action.",
    confirmed:"The customer confirmed. Closure is waiting for the CMS update.",
    legacy:"Earlier local closure. Customer confirmation was not recorded.",
    resolved:"Customer confirmation recorded. This case is closed.",
    superseded:"A newer request replaced this case."
  };
  $("reason").textContent = [reasons[c.status], steps[c.status] && blocked,
    request && !enabled && "Confirmation is disabled pending Meta approval."].filter(Boolean).join(" ");
  document.querySelector("form").hidden = !!blocked || !steps[c.status];
  $("editor").hidden = $("preview").hidden = !request;
  $("draft").required = request;
  $("draft").value = drafts.get(c.id) || "";
  $("draft").setCustomValidity("");
  preview();
  $("advance").textContent = request ? (demo ? "Simulate confirmation request" :
    "Send confirmation request on WhatsApp") : captions[c.status] || "";
}
async function sync(change = null) {
  if (saving || (!change && reading)) return;
  if (change) {
    revision++;
    saving = true;
    $("notice").textContent = "Saving…";
    document.querySelectorAll("button, select, textarea").forEach(el => el.disabled = true);
  } else reading = true;
  const startRevision = revision;
  let conflict = false;
  try {
    const options = {cache:"no-store", headers:{"X-Desk":"1"}, signal:AbortSignal.timeout(45000)};
    if (change) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(change);
    }
    const response = await fetch("/queue", options);
    conflict = response.status === 409;
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (startRevision !== revision) return;
    $("error").textContent = "";
    $("mode").textContent = data.demo ? "Practice data" : "Local support queue";
    $("sync").textContent = "Checked " + new Date().toLocaleTimeString();
    $("scope").textContent = data.demo ? "Practice mode. Messages, customer replies and CMS updates are simulated." :
      data.enabled ? "Live mode. Confirmation requests send the resolution note to the customer on WhatsApp." :
      "Live queue. WhatsApp confirmation requests are disabled pending Meta approval.";
    if (change || demo !== data.demo || enabled !== data.enabled || JSON.stringify(data.cases) !== JSON.stringify(cases) || !current) {
      demo = data.demo;
      $("restart").hidden = !demo;
      if (change?.status === "reset") {
        drafts.clear();
        $("filter").value = "active";
      }
      enabled = data.enabled;
      cases = data.cases;
      $("work").textContent = cases.filter(c => active(c.status) && c.status !== "awaiting").length;
      $("pending").textContent = cases.filter(c => c.status === "awaiting").length;
      $("closed").textContent = cases.filter(c => c.status === "resolved").length;
      if (change) {
        drafts.delete(change.id);
        const outcome = cases.find(c => c.id === change.id)?.status;
        $("notice").textContent = outcome ? "Case updated · " + labels[outcome] : "Queue refreshed.";
        if (outcome && $("filter").value !== "all" &&
            ($("filter").value !== "active" || !active(outcome))) {
          $("filter").value = outcome;
        }
      }
      draw(change?.id);
    }
  } catch {
    if (startRevision !== revision) return;
    $("error").textContent = change ? "Save unconfirmed. Check the case and original conversation. Do not resend." :
      "Queue unavailable. Displayed cases may be out of date.";
    if (change) $("notice").textContent = "";
    $("advance").disabled = true;
  } finally {
    if (change) {
      saving = false;
      document.querySelectorAll("button, select, textarea").forEach(el => el.disabled = false);
    } else reading = false;
    controls();
  }
  if (conflict && change) {
    $("notice").textContent = "Case changed or action unavailable. Check the latest status.";
    sync();
  }
}

$("filter").onchange = () => draw();
$("restart").onclick = () => {
  if (demo && !saving) sync({id:"practice", status:"reset"});
};
$("refresh").onclick = () => sync();
$("draft").oninput = () => {
  $("draft").setCustomValidity("");
  drafts.set(current.id, $("draft").value);
  preview();
};
document.querySelector("form").onsubmit = event => {
  event.preventDefault();
  if (!current || saving || $("advance").disabled) return;
  const note = $("draft").value.trim();
  if (steps[current.status] === "awaiting" && !note) {
    $("draft").setCustomValidity("Enter a resolution note.");
    $("draft").reportValidity();
    return;
  }
  sync({id:current.id, status:steps[current.status], note});
};
function reply(status) {
  if (demo && current?.status === "awaiting" && current.token && !$("accept").disabled) {
    sync({id:current.id, status, token:current.token});
  }
}
$("accept").onclick = () => reply("resolved");
$("decline").onclick = () => reply("needs_review");
sync();
setInterval(() => { if (!document.hidden) sync(); }, 10000);


