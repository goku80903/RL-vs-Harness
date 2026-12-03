"""Offline integration checks for the post-validation evaluation coordinator.

Run from the repo root with a Python environment containing the Modal client:
python -m unittest discover -s tests -p test_evaluation_handoff.py
"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from modal_rl import evaluation_handoff as ev


class HandoffTests(unittest.TestCase):
    def test_final_gate_and_budget(self):
        state = {"completed": 39, "latest": "final", "best": "midpoint", "validated_batch": 20}
        self.assertIsNone(ev.final_checkpoint(state))
        state["completed"] = 40
        self.assertIsNone(ev.final_checkpoint(state))
        state["validated_batch"] = 40
        self.assertEqual(ev.final_checkpoint(state), "final")
        self.assertEqual(ev.budget_seconds(490, ev.noon-7200), 0)
        self.assertEqual(ev.budget_seconds(300, ev.noon-30), 0)
        self.assertEqual(ev.budget_seconds(413, ev.noon-7200), 3600)
        self.assertEqual(ev.budget_seconds(413, ev.noon+3600, deadline=None), 3600)
        self.assertEqual(ev.budget_seconds(490, ev.noon+3600, deadline=None), 0)

    def test_shards_cover_every_pair_once(self):
        panel = sorted(ev.splits()["test"])
        for arms in ev.stages:
            work = ev.jobs(arms)
            self.assertEqual(len(work), 8)
            for arm in arms:
                for model in ("base","rl"):
                    assignments = [task for m,h,i,n in work if (m,h)==(model,arm)
                                   for task in panel[i::n]]
                    self.assertCountEqual(assignments, panel)

    def test_aggregation_and_metadata(self):
        panel = ["a","b","c","d"]
        data = {"base/start":[1,0,0,0], "base/joint":[1,1,0,0],
                "rl/start":[1,1,0,0], "rl/joint":[1,1,0,0]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(ev,"root",Path(tmp)):
            for key, wins in data.items():
                model, harness = key.split("/")
                dest = ev.results_dir("final",model,harness,False)
                dest.mkdir(parents=True)
                for i, win in enumerate(wins):
                    record = dict(id=panel[i], seed=33000+i, reward=win)
                    (dest/(panel[i]+".json")).write_text(json.dumps(record))
            result = ev.summarize("final","midpoint",panel,["start","joint"])
            self.assertEqual(result["wins"],{k:sum(v) for k,v in data.items()})
            self.assertEqual(result["paired_interaction"]["joint"]["points"],-25)
            file = dest/"d.json"
            file.write_text(json.dumps(dict(id="d",seed=33001,reward=1)))
            with self.assertRaises(ValueError):
                ev.grade_panel(dest,panel,{"d"})
            file.unlink()
            with self.assertRaises(FileNotFoundError):
                ev.grade_panel(dest,panel,{"d"})

    def test_wave_resumes_and_retries_only_one_shard(self):
        work = ev.jobs(ev.stages[0])
        first = "/".join(map(str,work[0]))
        wave = {"stop":time.time()+600, "calls":{first:{"attempt":1,"id":"old"}}, "done":[]}
        calls = {}
        def spawn(ckpt,job,stop):
            new_id = str(len(calls)+1)
            calls[new_id] = Mock()
            return Mock(object_id=new_id)
        calls["old"] = Mock()
        calls["old"].get.side_effect = RuntimeError("simulated failed shard")
        with patch.object(ev,"shard") as worker, patch.object(ev.modal.FunctionCall,"from_id",
                                                               side_effect=calls.__getitem__):
            worker.spawn.side_effect = spawn
            self.assertTrue(ev.run_wave("final",ev.stages[0],wave,lambda:None))
            self.assertEqual(worker.spawn.call_count,8)
            self.assertEqual(wave["calls"][first]["attempt"],2)
            self.assertTrue(ev.run_wave("final",ev.stages[0],wave,lambda:None))
            self.assertEqual(worker.spawn.call_count,8)

    def test_ambiguous_launch_fails_closed(self):
        key = "/".join(map(str,ev.jobs(ev.stages[0])[0]))
        wave = {"stop":time.time()+600, "calls":{key:{"attempt":1}}, "done":[]}
        with patch.object(ev,"shard") as worker:
            self.assertFalse(ev.run_wave("final",ev.stages[0],wave,lambda:None))
            worker.spawn.assert_not_called()

    def test_full_handoff_publishes_core_before_declining_optional_pair(self):
        panel = sorted(ev.splits()["test"])
        val = sorted(ev.splits()["val"])

        def write(path, data):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data))

        def records(path, ids):
            for i, issue in enumerate(ids):
                write(path / (issue+".json"), dict(id=issue, seed=33000+i, reward=i%2))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root/"state.json", {"completed":40, "validated_batch":40,
                                      "best":"midpoint", "latest":"final"})
            write(root/"parallel-budget.json", {"estimated_usd":290})
            (root/"final").mkdir()
            (root/"final/model.safetensors").touch()
            records(root/"eval/val-40-final/start", val)
            clock = [ev.noon - 4*3600]
            def wave(ckpt, arms, state, save):
                self.assertEqual(arms, ("start","joint"))
                self.assertEqual(ckpt, "final")
                for h in arms:
                    for model in ("base","rl"):
                        records(ev.results_dir(ckpt,model,h,False),panel)
                clock[0] += 80*60
                return True
            with (patch.object(ev,"root",root), patch.object(ev,"folder",root/"output"),
                  patch.object(ev,"volume"), patch.object(ev,"project_estimate",return_value=375),
                  patch.object(ev,"run_wave",side_effect=wave),
                  patch.object(ev.time,"time",side_effect=lambda:clock[0])):
                result = ev.handoff.get_raw_f()()
                self.assertIn("Insufficient budget or time for skills",result)
                summary = ev.read(root/"output/results.json")
                self.assertEqual(summary["wins"],{k:50 for k in
                                 ("base/start","base/joint","rl/start","rl/joint")})
                self.assertEqual(summary["validation_best"], "midpoint")
