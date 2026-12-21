import threading
import time
import win32api as api

def busy():
    return any(api.GetAsyncKeyState(k) & 0x8000 for k in (1,2,4,5,6))

class MouseIdle:
    """Sample cursor and buttons only, including while OCR is running."""
    def __init__(self):
        self.stop=threading.Event()
        self.lock=threading.Lock()
        self.pos=None
        self.since=self.sampled=time.monotonic()
        self.worker=threading.Thread(target=self.monitor,daemon=True)

    def sample(self):
        with self.lock:
            pos=api.GetCursorPos()
            now=time.monotonic()
            if pos!=self.pos or busy() or now-self.sampled>.12:
                self.since=now
            self.pos,self.sampled=pos,now
            return pos,now-self.since

    def monitor(self):
        while not self.stop.wait(.02):
            self.sample()

    def __enter__(self):
        self.sample()
        self.worker.start()
        return self

    def __exit__(self,*args):
        self.stop.set()
        self.worker.join()
