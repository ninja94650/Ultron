"""Stub heavy/optional third-party modules so the logic can be tested headless."""
import sys
import types
import time

def install():
    if "pyttsx3" not in sys.modules:
        mod = types.ModuleType("pyttsx3")
        class FakeEngine:
            spoken = []
            def __init__(self): self._stop = False
            def setProperty(self, *a): pass
            def getProperty(self, k): return []
            def say(self, t): FakeEngine.spoken.append(t)
            def runAndWait(self):
                end = time.time() + 0.15
                while time.time() < end and not self._stop: time.sleep(0.01)
            def stop(self): self._stop = True
        mod.init = lambda: FakeEngine()
        mod.FakeEngine = FakeEngine
        sys.modules["pyttsx3"] = mod
