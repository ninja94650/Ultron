import threading
from collections.abc import Callable
class MissionStopped(RuntimeError): pass
class StopController:
    def __init__(self) -> None:
        self._lock=threading.RLock(); self._stopped=False; self._reason=""; self._generation=0; self._callbacks={}; self._next=1
    @property
    def stopped(self) -> bool:
        with self._lock: return self._stopped
    @property
    def reason(self) -> str:
        with self._lock: return self._reason
    def register_canceller(self,callback: Callable[[],None]) -> Callable[[],None]:
        with self._lock: key=self._next; self._next+=1; self._callbacks[key]=callback
        def unregister():
            with self._lock: self._callbacks.pop(key,None)
        return unregister
    def stop(self,reason: str="user_stop") -> int:
        with self._lock:
            self._stopped=True; self._reason=reason[:160]; self._generation+=1; callbacks=tuple(self._callbacks.values()); generation=self._generation
        for callback in callbacks:
            try: callback()
            except Exception: continue
        return generation
    def reset_for_new_mission(self) -> int:
        with self._lock: self._stopped=False; self._reason=""; self._generation+=1; return self._generation
    def raise_if_stopped(self) -> None:
        if self.stopped: raise MissionStopped(self.reason or "Mission stopped")
    @property
    def generation(self) -> int:
        with self._lock: return self._generation
