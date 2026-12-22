from contextlib import contextmanager
from contextvars import ContextVar
import time

import win32api
import win32con
import win32gui
from ok import PostMessageInteraction
from src.mouse_idle import MouseIdle, busy

_context = ContextVar("mouse_task", default=None)


@contextmanager
def input_scope(task):
    token = _context.set((task, task.frame.shape[:2]))
    try:
        yield
    finally:
        _context.reset(token)


class UndispatchedClick(RuntimeError):
    """No button-down was sent."""


class HorizonInteraction(PostMessageInteraction):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.audit = []

    def post(self, message, wParam=0, lParam=0, hwnd=None):
        win32gui.PostMessage(hwnd or self.hwnd, message, wParam, lParam)

    def click(self, x=-1, y=-1, move_back=True, name=None, down_time=.01,
              move=True, key="left"):
        if key != "left" or min(x, y) < 0 or not move:
            raise ValueError("需要指定左键点击位置")
        self._gesture(x, y, move_back, max(.06, down_time))

    def swipe(self, x1, y1, x2, y2, duration=500, settle_time=0):
        self._gesture(x1, y1, True, duration/1000, (x2, y2))
        time.sleep(settle_time)

    def _gesture(self, x, y, restore, seconds, end=None):
        context = _context.get()
        if context is None:
            raise UndispatchedClick("缺少任务画面，已阻止鼠标操作")
        task, shape = context
        delay = int(task.option("鼠标空闲时间（毫秒）")) / 1000
        if delay not in (.5, 1, 2):
            delay = 1
        hwnd = self.hwnd_window.hwnd
        rect = win32gui.GetWindowRect(hwnd)
        start = time.monotonic()
        event = dict(x=x, y=y, messages_sent=False, min_idle_ms=int(delay*1000),
                     background_before=win32gui.GetForegroundWindow() != hwnd,
                     kind="swipe" if end else "click", interruptions=0)

        def valid():
            return (self.hwnd_window.hwnd == hwnd and win32gui.IsWindow(hwnd)
                    and not win32gui.IsIconic(hwnd) and win32gui.GetWindowRect(hwnd) == rect)

        def absolute(a, b):
            return tuple(map(int, self.capture.get_abs_cords(a, b)))

        def untouched():
            return valid() and not busy() and win32api.GetCursorPos() == expected

        task.info["鼠标状态"] = "正在等待鼠标空闲"
        try:
            with MouseIdle() as mouse:
                while True:
                    if not valid():
                        raise UndispatchedClick("窗口已变化，取消本次操作")
                    if time.monotonic()-start > 120:
                        raise TimeoutError("等待鼠标空闲超过两分钟，已停止操作")
                    saved, quiet = mouse.sample()
                    if quiet < delay:
                        task.sleep(.04)
                        continue
                    task.validate_target(x, y, shape, end)
                    self.try_activate()
                    pos = win32api.MAKELONG(int(x), int(y))
                    expected = absolute(x, y)
                    position, quiet = mouse.sample()
                    if position != saved or quiet < delay or not valid() or busy():
                        continue
                    event["expected_cursor"] = expected
                    win32api.SetCursorPos(expected)
                    self.post(win32con.WM_MOUSEMOVE, 0, pos, hwnd=hwnd)
                    time.sleep(.035)
                    event["cursor_at_down"] = win32api.GetCursorPos()
                    if not untouched():
                        event["interruptions"] += 1
                        mouse.sample()
                        continue
                    self.post(win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, pos, hwnd=hwnd)
                    break
                try:
                    event["messages_sent"] = True
                    event["wait_ms"] = round((time.monotonic()-start)*1000)
                    if end is None:
                        time.sleep(seconds)
                    else:
                        steps = max(2, int(seconds*60))
                        for i in range(1, steps+1):
                            time.sleep(seconds/steps)
                            a = round(x+(end[0]-x)*i/steps)
                            b = round(y+(end[1]-y)*i/steps)
                            target = absolute(a, b)
                            if not untouched():
                                raise RuntimeError("用户接管鼠标或窗口变化，已中断拖动")
                            expected = target
                            win32api.SetCursorPos(expected)
                            if not untouched():
                                raise RuntimeError("拖动位置变化，已中断")
                            pos = win32api.MAKELONG(a, b)
                            self.post(win32con.WM_MOUSEMOVE, win32con.MK_LBUTTON, pos, hwnd=hwnd)
                finally:
                    self.post(win32con.WM_LBUTTONUP, 0, pos, hwnd=hwnd)
                event["cursor_at_up"] = win32api.GetCursorPos()
                time.sleep(.035)
                if restore and event["cursor_at_up"] == expected and untouched():
                    win32api.SetCursorPos(saved)
        finally:
            event["background_after"] = win32gui.GetForegroundWindow() != hwnd
            self.audit.append(event)
            task.info["鼠标状态"] = "已释放"
