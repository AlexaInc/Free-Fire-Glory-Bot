#!/usr/bin/env python3
"""
HAZU BOT — structural UI patches applied AFTER apply_hazu_ui.py.

Runs on the freshly-rebuilt templates and adds:
  * Singapore option in the region select (10 regions)
  * Match Mode select (BR Ranked / CS Ranked)
  * Player environment toggle (Mobile / Tablet / Emulator)
  * JS helpers that send mode+env with the launch request
  * mode / env chips on each squad card
Idempotent: safe to run repeatedly.
"""
import pathlib
import re
import sys

TPL = pathlib.Path(__file__).resolve().parent / "templates"

REGION_ANCHOR = '<option value="NA">NA - North America</option>'
REGION_ADD = '\n                        <option value="SG">SG - Singapore</option>'

CLAN_FIELD = '<div class="field"><label><i class="fa-solid fa-users"></i>Clan ID</label>'
MODE_FIELD = '''<div class="field"><label><i class="fa-solid fa-crosshairs"></i>Match Mode</label>
                    <select id="g-mode">
                        <option value="BR_RANKED" selected>BR Ranked</option>
                        <option value="CS_RANKED">CS Ranked</option>
                    </select></div>
                '''

GRID_ANCHOR = '''<div class="form-grid-3">
                <div class="field"><label><i class="fa-solid fa-earth-asia"></i>Region</label>'''

ENV_ROW = '''<div class="hz-env-row">
                <div class="hz-env-label"><i class="fa-solid fa-mobile-screen"></i><span>Player environment</span></div>
                <div class="hz-env-toggle" id="g-env-toggle" role="tablist" aria-label="Player environment">
                    <button type="button" class="hz-env-btn active" data-env="mobile" role="tab" aria-selected="true">Mobile</button>
                    <button type="button" class="hz-env-btn" data-env="tablet" role="tab" aria-selected="false">Tablet</button>
                    <button type="button" class="hz-env-btn" data-env="emulator" role="tab" aria-selected="false">Emulator</button>
                </div>
            </div>

            ''' + GRID_ANCHOR

ESC_HOOK = "function escAttr(s){return esc(s);}"

JS_HELPERS = ESC_HOOK + """

/* ---- HAZU: match mode + player environment ---- */
function _hzGetMode(){
    const el = document.getElementById("g-mode");
    const v = el ? String(el.value || "").toUpperCase() : "BR_RANKED";
    return (v === "CS_RANKED") ? "CS_RANKED" : "BR_RANKED";
}
function _hzGetEnv(){
    const btn = document.querySelector("#g-env-toggle .hz-env-btn.active");
    return btn ? btn.dataset.env : "mobile";
}
function _hzSetEnv(env){
    document.querySelectorAll("#g-env-toggle .hz-env-btn").forEach(b=>{
        const on = b.dataset.env === env;
        b.classList.toggle("active", on);
        b.setAttribute("aria-selected", on ? "true" : "false");
    });
    try{ localStorage.setItem("hazu_env", env); }catch(_){}
}
function _hzRestoreChoices(){
    try{
        const m = localStorage.getItem("hazu_mode");
        const el = document.getElementById("g-mode");
        if (m && el) el.value = (m === "CS_RANKED") ? "CS_RANKED" : "BR_RANKED";
        const e = localStorage.getItem("hazu_env");
        if (e) _hzSetEnv(e);
    }catch(_){}
}
document.addEventListener("click", (ev)=>{
    const b = ev.target.closest("#g-env-toggle .hz-env-btn");
    if (b) _hzSetEnv(b.dataset.env);
    const modeSel = ev.target.closest("#g-mode");
    if (modeSel){ try{ localStorage.setItem("hazu_mode", _hzGetMode()); }catch(_){} }
});
document.addEventListener("change", (ev)=>{
    if (ev.target.id === "g-mode"){ try{ localStorage.setItem("hazu_mode", _hzGetMode()); }catch(_){} }
});
window.addEventListener("load", _hzRestoreChoices);"""

LAUNCH_OLD = "body: JSON.stringify({guild_id: clan, count, region})"
LAUNCH_NEW = "body: JSON.stringify({guild_id: clan, count, region, mode: _hzGetMode(), env: _hzGetEnv()})"

SUBDOT_OLD = '<span class="gc-subdot"><b>${esc(region)}</b>·<span>${totalBots} bots</span></span>'
CHIPS = SUBDOT_OLD + '''
                <span class="ch-pill mode">${esc(team.mode_label || (team.mode === "CS_RANKED" ? "CS Ranked" : "BR Ranked"))}</span>
                <span class="ch-pill env ${String(team.env || "mobile") === "emulator" ? "emu" : ""}">${esc(team.env_label || ({mobile:"Mobile",tablet:"Tablet",emulator:"Emulator"}[String(team.env || "mobile")]) || "Mobile")}</span>'''


def patch_dashboard(html: str) -> tuple[str, list[str]]:
    done = []

    if REGION_ANCHOR in html and 'value="SG"' not in html:
        html = html.replace(REGION_ANCHOR, REGION_ANCHOR + REGION_ADD, 1)
        done.append("region SG option")

    if 'id="g-mode"' not in html and CLAN_FIELD in html:
        html = html.replace(CLAN_FIELD, MODE_FIELD + CLAN_FIELD, 1)
        done.append("match-mode select")

    if 'id="g-env-toggle"' not in html and GRID_ANCHOR in html:
        html = html.replace(GRID_ANCHOR, ENV_ROW, 1)
        done.append("environment toggle")

    cap_old = 'Choose your region, enter the clan ID, then set your bot count.'
    cap_new = 'Pick a region, match mode and player environment, enter the clan ID, then set your bot count.'
    if cap_old in html:
        html = html.replace(cap_old, cap_new, 1)
        done.append("caption copy")

    if "_hzGetMode" not in html and ESC_HOOK in html:
        html = html.replace(ESC_HOOK, JS_HELPERS, 1)
        done.append("js helpers")

    if LAUNCH_OLD in html:
        html = html.replace(LAUNCH_OLD, LAUNCH_NEW, 1)
        done.append("launch payload + mode/env")

    dtl_old = '''<div class="dtl-kpi">
                <div class="k">4-Bot Glory (Real)</div>'''
    dtl_new = '''<div class="dtl-kpi">
                <div class="k">Match Mode / Env</div>
                <div class="v"><span class="hz-mode-badge">${team.mode === "CS_RANKED" ? "CS RANKED" : "BR RANKED"}</span><span class="hz-env-badge ${String(team.env || "mobile") === "emulator" ? "emu" : ""}">${String(team.env || "mobile").toUpperCase()}</span></div>
                <div class="s">Sent with every create-team + join packet</div>
            </div>
            <div class="dtl-kpi">
                <div class="k">4-Bot Glory (Real)</div>'''
    if dtl_old in html and "Match Mode / Env" not in html:
        html = html.replace(dtl_old, dtl_new, 1)
        done.append("details modal mode/env row")

    if "ch-pill mode" not in html and SUBDOT_OLD in html:
        html = html.replace(SUBDOT_OLD, CHIPS, 1)
        done.append("squad card chips")

    # live, per-squad mode switch on the card (queued -> applies next match)
    chip_old = '<span class="ch-pill mode">${esc(team.mode_label || (team.mode === "CS_RANKED" ? "CS Ranked" : "BR Ranked"))}</span>'
    chip_new = ('<button type="button" class="ch-pill mode hz-mode-switch" '
                'title="Switch this squad\'s match mode \u2014 the change is queued and applied at the next match" '
                'onclick="queueSquadMode(\'${sqKey}\', this)">'
                '${esc(team.mode_label || (team.mode === "CS_RANKED" ? "CS Ranked" : "BR Ranked"))}'
                '${(team.mode_state && team.mode_state.pending) ? `<i class="fa-solid fa-clock"></i>` : `<i class="fa-solid fa-repeat"></i>`}'
                '</button>'
                '${(team.mode_state && team.mode_state.pending) ? `<span class="ch-pill pending" title="Queued mode">${esc(team.mode_state.pending_label || team.mode_state.pending)} <i class="fa-solid fa-arrow-right"></i> next match</span>` : ""}')
    if chip_old in html and "queueSquadMode" not in html:
        html = html.replace(chip_old, chip_new, 1)
        done.append("per-squad mode switch")

    # JS for the switch
    js_anchor = "function _hzGetMode(){"
    mode_js = '''function queueSquadMode(groupId, btn){
    const isCs = String((btn && btn.innerText) || "").toLowerCase().indexOf("cs") >= 0;
    const next = isCs ? "BR_RANKED" : "CS_RANKED";
    const label = next === "CS_RANKED" ? "CS Ranked" : "BR Ranked";
    if (typeof toast === "function") toast(`Queued ${label} for squad #${groupId} \u2014 applies from the next match`, "info");
    fetch("/api/team/action", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({group_id: groupId, action: "set_mode", mode: next})
    }).then(r => r.json()).then(r => {
        if (!r || !r.ok) { if (typeof toast === "function") toast((r && r.error) || "Mode switch failed", "error"); return; }
        if (typeof loadBots === "function") loadBots();
        else if (typeof refreshAll === "function") refreshAll();
    }).catch(()=>{ if (typeof toast === "function") toast("Mode switch failed", "error"); });
}

function _hzGetMode(){'''
    if js_anchor in html and "queueSquadMode" not in html.split(js_anchor)[0]:
        html = html.replace(js_anchor, mode_js, 1)
        done.append("mode switch js")

    return html, done


def main() -> int:
    total = []
    for p in sorted(TPL.glob("*.html")):
        s = p.read_text(encoding="utf-8")
        orig = s
        applied = []
        if p.name == "dashboard.html":
            s, applied = patch_dashboard(s)
        else:
            # keep region markup consistent everywhere it appears
            if REGION_ANCHOR in s and 'value="SG"' not in s:
                s = s.replace(REGION_ANCHOR, REGION_ANCHOR + REGION_ADD, 1)
                applied.append("region SG option")
        if s != orig:
            p.write_text(s, encoding="utf-8")
        print(f"  {p.name:16s} {', '.join(applied) if applied else 'no changes'}")
        total += applied
    print(f"structural patches applied: {len(total)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
