"""Finalize a recovered core evaluation and resume remaining budgeted ablations."""
import time

import modal
from modal_rl import evaluation_handoff as ev

app = modal.App("cmu-swebench-poster-finalize")


@app.function(image=ev.runtime, volumes=ev.volumes, cpu=0.25, memory=512,
              max_containers=1, timeout=8*3600)
def finish(recovered_call, billed_floor):
    ev.volume.reload()
    state = ev.read(ev.root / "state.json")
    checkpoint = ev.final_checkpoint(state)
    if not checkpoint:
        raise RuntimeError("Training validation is incomplete")
    # Full on-volume grades are authoritative even if a call lost its response.
    try:
        modal.FunctionCall.from_id(recovered_call).get(timeout=1800)
    except Exception as error:
        print("Checking persisted grades after call exception",repr(error),flush=True)
    ev.volume.reload()
    panel = sorted(ev.splits()["test"])
    arms = list(ev.stages[0])
    out = ev.folder / "results.json"
    if not out.exists():
        ev.persist(out, ev.summarize(checkpoint,state["best"],panel,arms))
    # The noon-limited coordinator exited before launching any ablations.
    old = ev.folder / "recovery.json"
    if old.exists() and ev.read(old).get("waves"):
        raise RuntimeError("Reconcile prior ablation calls before continuing")
    manifest = ev.folder / "ablation-schedule.json"
    m = ev.read(manifest) if manifest.exists() else {
        "core_recovery_call":recovered_call, "checkpoint":checkpoint, "waves":{},
        # Only one bounded, 20-minute single-H200 recovery has run since the
        # verified billing cutoff. $8 covers it and the idle coordinator.
        "admitted":time.time(), "cost_anchor":billed_floor+8}
    def save():
        ev.persist(manifest,m)
    save()
    worker = modal.Function.from_name("cmu-swebench-poster-test","shard")
    for group in ev.stages[1:]:
        name = group[0]
        if name not in m["waves"]:
            now = time.time()
            estimate = m["cost_anchor"] + sum(w["reserved_usd"] for w in m["waves"].values())
            remaining = ev.budget_seconds(estimate,now,deadline=None)
            if remaining < 38*60:
                m["status"] = "Insufficient remaining project budget for "+name
                save()
                return m["status"]
            m["status"] = "Running "+name
            m["waves"][name] = {"started":now,"stop":now+min(remaining,3*3600-90),
                                "calls":{},"done":[]}
            save()
        if not ev.run_wave(checkpoint,group,m["waves"][name],save,worker=worker):
            m["status"]="Incomplete "+name
            save()
            return m["status"]
        arms.extend(group)
        ev.volume.reload()
        wave = m["waves"][name]
        if "reserved_usd" not in wave:
            timings = [ev.read(ev.folder/"ablation-timing"/checkpoint/name/f"{model}-{i}.json")
                       for model,harness,i,count in ev.jobs(group)]
            if any(t["stop"] != wave["stop"] or t["count"] != 4 for t in timings):
                raise ValueError("Unexpected ablation shard timing")
            wave["reserved_usd"] = (ev.wave_rate/8)*sum(
                max(0,t["finished"]-wave["started"])+60 for t in timings)/3600
            save()
        ev.persist(out,ev.summarize(checkpoint,state["best"],panel,arms))
    m["status"] = "Complete"
    save()
    return m["status"]
