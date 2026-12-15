import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import outline_ai as ai

class AIOutlineTests(unittest.TestCase):
    def test_consent_and_bounds_no_process(self):
        manager=ai.Manager(lambda owner:Path("/unused"))
        req={"action":"start","path":"Books/book.pdf","signature":"sig","pages":20,"selected":[2]}
        with patch.object(ai.Job,"run") as run:
            for changes in ({},{"confirmed":1},{"confirmed":True,"selected":[0]},{"confirmed":True,"selected":[2,2]},
                            {"confirmed":True,"selected":list(range(1,10))},{"action":"status"}):
                with self.assertRaises(ValueError):manager.request({**req,**changes})
            run.assert_not_called()

    def test_validation(self):
        data={"entries":[{"title":"  Part   I ","printed":"iv","level":0},{"title":"Chapter","printed":"3","level":1}]}
        self.assertEqual(ai.validate_result(data)[0],{"title":"Part I","printed":"IV","level":0})
        for row in ({"title":"x","printed":"IIX","level":0},{"title":"x","printed":"3","level":True},
                    {"title":"x","printed":"3","level":2},{"title":"x","printed":"0","level":0}):
            with self.assertRaises(ValueError):ai.validate_result({"entries":[row]})

    def test_flags_and_env(self):
        cmd=ai.command("/usr/bin/codex",Path("/tmp/work"),[Path("/tmp/work/page.jpg")])
        self.assertIn('--ignore-user-config',cmd);self.assertIn('--ephemeral',cmd)
        self.assertIn('forced_login_method="chatgpt"',cmd)
        self.assertIn('features.shell_tool=false',cmd)
        self.assertIn('read-only',cmd);self.assertNotIn('--yolo',cmd)
        with patch.dict(os.environ,{"OPENAI_API_KEY":"secret","CODEX_API_KEY":"secret","OPENAI_BASE_URL":"https://invalid","HOME":"/home/test"}):
            self.assertEqual(ai.provider_env()["HOME"],"/home/test")
            self.assertNotIn("OPENAI_API_KEY",ai.provider_env())
            self.assertNotIn("CODEX_API_KEY",ai.provider_env())
            self.assertNotIn("OPENAI_BASE_URL",ai.provider_env())

    def test_one_run_cancel_and_scope(self):
        import threading
        started=threading.Event()
        def fake(job):
            started.set();job.stop.wait(2)
            with job.lock:job.status="cancelled"
        manager=ai.Manager(lambda owner:Path("/unused"))
        req={"action":"start","path":"Books/a.pdf","signature":"sig","pages":20,"selected":[2],"confirmed":True}
        with patch.object(ai.Job,"run",fake):
            job=manager.request(req);self.assertTrue(started.wait(1))
            with self.assertRaises(ValueError):manager.request(req)
            with self.assertRaises(ValueError):manager.request({**req,"path":"Books/b.pdf","action":"cancel","job_id":job["job_id"]})
            manager.request({**req,"action":"cancel","job_id":job["job_id"]})
            manager.close()
            self.assertEqual(manager.request({**req,"action":"status","job_id":job["job_id"]})["status"],"cancelled")

    def test_lease_and_usage(self):
        job=ai.Job(("Books/a.pdf","sig",2),[1],lambda owner:Path("/unused"))
        job.heartbeat-=ai.LEASE+1
        with self.assertRaises(ai.Cancelled):job.check()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"events"
            p.write_text(json.dumps({"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":5,"cached_input_tokens":2}})+"\n")
            self.assertEqual(ai.usage_from(p),{"input_tokens":10,"output_tokens":5,"cached_input_tokens":2})

    def test_provider_pipeline_mock_no_real_model(self):
        selected=[2,4];owner=("Books/a.pdf","sig",10);calls=[]
        def fake(job,args,work,name,**kw):
            calls.append((name,args))
            out=work/(name+".out");out.touch();(work/(name+".err")).touch()
            if name=="help":out.write_text("--ignore-user-config --ignore-rules --ephemeral --output-schema --output-last-message")
            elif name=="login":out.write_text("Logged in using ChatGPT")
            elif name=="pdfinfo":out.write_text("Pages: 10\n")
            elif name.startswith("render-"):Path(args[-1]).with_suffix(".jpg").write_bytes(b"jpeg")
            elif name=="codex":
                (work/"answer.json").write_text(json.dumps({"entries":[{"title":"Chapter","printed":"1","level":0}]}))
                out.write_text(json.dumps({"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":5}}))
                self.assertIn("physical PDF pages 2, 4",kw["prompt"])
                self.assertEqual(args.count("--image"),2)
                self.assertNotIn("/private/book.pdf",args)
            return out
        job=ai.Job(owner,selected,lambda owner:Path("/private/book.pdf"))
        with patch.object(ai.shutil,"which",side_effect=lambda n:"/usr/bin/"+n),patch.object(ai.Job,"run_process",fake):job.run()
        self.assertEqual(job.status,"ready",job.error)
        self.assertEqual([x[0] for x in calls],["help","login","pdfinfo","render-2","render-4","codex"])
        self.assertEqual(job.usage,{"input_tokens":10,"output_tokens":5})
        self.assertEqual(job.entries[0]["title"],"Chapter")

    def test_real_process_cancel_without_model(self):
        import threading
        job=ai.Job(("Books/a.pdf","sig",2),[1],lambda owner:Path("/unused"))
        errors=[]
        with tempfile.TemporaryDirectory() as tmp:
            def worker():
                try:job.run_process([sys.executable,"-c","import time;time.sleep(60)"],Path(tmp),"fake",timeout=10)
                except Exception as exc:errors.append(exc)
            thread=threading.Thread(target=worker);thread.start()
            deadline=time.monotonic()+3
            while job.proc is None and thread.is_alive() and time.monotonic()<deadline:time.sleep(.02)
            with job.lock:proc=job.proc
            job.stop.set()
            thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertIsNotNone(proc)
            self.assertIsNotNone(proc.poll())
            self.assertEqual(len(errors),1)
            self.assertIsInstance(errors[0],ai.Cancelled)

    def test_api_login_never_launches_model(self):
        job=ai.Job(("Books/a.pdf","sig",2),[1],lambda owner:Path("/unused"))
        calls=[]
        def fake(job,args,work,name,**kw):
            calls.append(name)
            out=work/(name+".out");(work/(name+".err")).touch()
            out.write_text("--ignore-user-config --ignore-rules --ephemeral --output-schema --output-last-message" if name=="help" else "Logged in using an API key")
            return out
        with patch.object(ai.shutil,"which",side_effect=lambda n:"/usr/bin/"+n),patch.object(ai.Job,"run_process",fake):job.run()
        self.assertEqual(job.status,"error")
        self.assertEqual(calls,["help","login"])
