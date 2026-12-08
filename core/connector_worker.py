"""Disposable worker process. OS firewall/container isolation is still required."""
from __future__ import annotations
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

class WorkerError(RuntimeError): pass

def _limits() -> None:
    if os.name != "nt":
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_CPU,(10,10))
            resource.setrlimit(resource.RLIMIT_FSIZE,(2*1024*1024,2*1024*1024))
            resource.setrlimit(resource.RLIMIT_NOFILE,(32,32))
        except (ImportError,OSError,ValueError): os._exit(125)

class DisposableWorker:
    def __init__(self, *, enabled: bool = False, timeout_seconds: int = 15,
                 max_input_bytes: int = 262144, max_output_bytes: int = 1048576):
        self.enabled=enabled
        self.timeout_seconds=max(1,min(timeout_seconds,30))
        self.max_input_bytes=max_input_bytes
        self.max_output_bytes=max_output_bytes
    def run(self,module: str,payload: dict[str,Any],cancel_event: threading.Event|None=None)->dict[str,Any]:
        if not self.enabled: raise WorkerError("Worker execution disabled")
        if module != "core.connector_worker_entry": raise WorkerError("Only fixed built-in worker entrypoint allowed")
        data=json.dumps(payload,separators=(",",":")).encode()
        if len(data)>self.max_input_bytes: raise WorkerError("Input exceeds limit")
        cancel=cancel_event or threading.Event()
        with tempfile.TemporaryDirectory(prefix="ultron-worker-") as workdir:
            env={"PYTHONIOENCODING":"utf-8","PYTHONPATH":str(Path.cwd())}
            opts={}
            if os.name=="nt": opts["creationflags"]=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0)
            else: opts.update(start_new_session=True,preexec_fn=_limits)
            proc=subprocess.Popen([sys.executable,"-m",module],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL,cwd=workdir,env=env,**opts)
            try:
                try: out,_=proc.communicate(data,timeout=self.timeout_seconds)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.communicate(); raise WorkerError("Worker timed out") from None
                if cancel.is_set(): proc.kill(); raise WorkerError("Worker cancelled")
                if proc.returncode!=0: raise WorkerError("Worker exited unsuccessfully")
                if len(out)>self.max_output_bytes: raise WorkerError("Output exceeds limit")
                result=json.loads(out.decode("utf-8"))
                if not isinstance(result,dict): raise WorkerError("Output must be object")
                return result
            finally:
                if proc.poll() is None: proc.kill(); proc.wait(timeout=2)
