"""Check the guarded input backend without spending resources."""
import ctypes
from datetime import datetime
import json
import time

import win32gui


from src.vision import ROOT


def compare_backends(task):
    current = task.executor.interaction
    hwnd = current.hwnd_window.hwnd
    result = {
        "at": datetime.now().isoformat(), "success": False, "status": "running",
        "process_is_admin": bool(ctypes.windll.shell32.IsUserAnAdmin()),
        "window_class": win32gui.GetClassName(hwnd),
        "client_rect": list(win32gui.GetClientRect(hwnd)),
        "tests": [],
    }
    report = ROOT / "docs/compatibility_result.json"

    def save():
        report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    save()
    if not result["process_is_admin"]:
        result["status"] = "administrator_required"
        save()
        task.fail("请以管理员身份运行兼容性检查")
    if win32gui.IsIconic(hwnd):
        result["status"] = "minimized"
        save()
        task.fail("请恢复游戏窗口，不能最小化")
    try:
        task.observe()
        if task.is_daily():
            result["resumed_from_daily"] = True
            save()
            task.return_home()
        if not task.is_home():
            task.fail("兼容性对照需要从带手机菜单的主界面开始")
        for name in ("guarded",):
            task.observe()
            if not task.is_home():
                task.fail("页面已变化，停止后续对照")
            target = task.templates.find(task.image, "phone_checklist")
            if target is None:
                task.fail("检查清单图标不确定")
            h, w = task.frame.shape[:2]
            x, y = round(target.x*w/1920), round(target.y*h/1080)
            case = {"backend": name, "frame_size": [w, h], "click": [x, y],
                    "template_confidence": target.score,
                    "background_before": win32gui.GetForegroundWindow() != hwnd,
                    "image_before": task.save_evidence(name+"-before")}
            result["tests"].append(case)
            save()
            task.click(x, y)
            case["background_after_send"] = win32gui.GetForegroundWindow() != hwnd
            deadline = time.monotonic()+8
            while time.monotonic() < deadline:
                task.sleep(0.5)
                task.observe()
                if task.is_daily():
                    break
            case["daily_opened"] = task.is_daily()
            case["still_home"] = task.is_home()
            case["background_after_observe"] = win32gui.GetForegroundWindow() != hwnd
            case["image_after"] = task.save_evidence(name+"-after")
            save()
            if case["daily_opened"]:
                result["working_backend"] = name
                result["background_verified"] = all(case[k] for k in (
                    "background_before", "background_after_send", "background_after_observe"))
                result["score"] = task.score()
                result["chests"] = task.chests()
                # Re-identify the home icon after stable page detection, then
                # verify the destination; bounded retries only on the source.
                task.return_home()
                result["return_home_verified"] = True
                result["navigation_audit"] = task.navigation_audit
                result["success"] = result["background_verified"]
                result["status"] = "passed" if result["background_verified"] else "menu_opened_background_not_proven"
                task.completed = result["background_verified"]
                save()
                return result
            if not case["still_home"]:
                task.fail("参考输入后出现未知页面，停止对照")
        result["status"] = "guarded_backend_did_not_open_daily"
        task.fail("后台输入未打开检查清单；需要前台对照或其他输入途径")
    except Exception as error:
        result["error"] = str(error)
        result["navigation_audit"] = task.navigation_audit
        if result["status"] == "running":
            result["status"] = "failed"
        save()
        raise
