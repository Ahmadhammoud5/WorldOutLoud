"""Keep Qwen3-VL fully on the 6 GB GPU; everything else adapts around it.

Root cause of the slow spoken replies (measured 2026-11-15): Ollama decides how many layers fit
in video memory when it LOADS the model. When Whisper (GPU) and the browser's WebGL face
detector already held memory, Qwen loaded 22% on the CPU and an answer took 15.3 s instead of
1.07 s. With a 30-minute keep-alive the bad split then persisted.

Policy (one asyncio lock, so concurrent warm-ups/questions cannot race):
1. Qwen is loaded FIRST at Start Live; Whisper chooses GPU or CPU afterwards by free memory.
2. Before each question, Ollama's placement is checked (~5 ms). If Qwen is split, it is
   reloaded; if it is still split and Whisper is on the GPU, Whisper moves to the CPU (about
   1 s slower to transcribe) and Qwen is reloaded again. A reload costs a few seconds once,
   instead of ~14 extra seconds on every answer.
"""
import asyncio
from collections import deque
import time

from fastapi.concurrency import run_in_threadpool

FULL_GPU = 0.99


class GpuBudget:
    def __init__(self, assistant, transcriber):
        self.assistant, self.transcriber = assistant, transcriber
        self.lock = asyncio.Lock()
        self.notes = deque(maxlen=8)
        self.state = {"qwen_loaded": None, "qwen_gpu_fraction": None, "checked_at": None}

    def note(self, text):
        self.notes.append({"at": round(time.time(), 1), "text": text})

    async def ensure(self, reason):
        """Qwen loaded and fully on the GPU if at all possible; returns the observed state."""
        if not hasattr(self.assistant, "placement"):
            return self.state
        async with self.lock:
            placement = await self.assistant.placement()
            if placement["loaded"] is False:
                started = time.perf_counter()
                await self.assistant.warm()
                placement = await self.assistant.placement()
                self.note(f"{reason}: loaded Qwen in {time.perf_counter() - started:.1f} s")
            fraction = placement["gpu_fraction"]
            if fraction is not None and fraction < FULL_GPU:
                self.note(f"{reason}: Qwen was {round(100 * (1 - fraction))}% on the CPU; reloading")
                await self.assistant.reload()
                placement = await self.assistant.placement()
                fraction = placement["gpu_fraction"]
                if fraction is not None and fraction < FULL_GPU and hasattr(self.transcriber, "move_to_cpu") \
                        and self.transcriber.on_gpu():
                    await run_in_threadpool(self.transcriber.move_to_cpu)
                    self.note(f"{reason}: moved Whisper to the CPU to keep Qwen on the GPU")
                    await self.assistant.reload()
                    placement = await self.assistant.placement()
                    fraction = placement["gpu_fraction"]
                if fraction is not None and fraction < FULL_GPU:
                    self.note(f"{reason}: Qwen still {round(100 * (1 - fraction))}% on the CPU "
                              "(other programs hold video memory)")
            self.state = {"qwen_loaded": placement["loaded"], "qwen_gpu_fraction": fraction,
                          "checked_at": round(time.time(), 1)}
            return self.state

    def report(self):
        whisper = self.transcriber.status() if hasattr(self.transcriber, "status") else {}
        return {**self.state, "whisper": whisper, "notes": list(self.notes), "power": power_status()}


def power_status():
    """{"on_battery": bool | None, "battery_percent": int | None}. Windows only; None elsewhere.

    Measured 2026-11-22 on the target RTX 3060 laptop running on battery: Qwen generated about
    4.5 tokens/s instead of GPU speed and a new image took ~11 s to encode, so a spoken answer
    took 3-27 s instead of ~1-2 s. The user must be told, not left wondering why answers are slow."""
    import sys
    if sys.platform != "win32":
        return {"on_battery": None, "battery_percent": None}
    import ctypes

    class SystemPowerStatus(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                    ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
    status = SystemPowerStatus()
    try:
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return {"on_battery": None, "battery_percent": None}
    except Exception:
        return {"on_battery": None, "battery_percent": None}
    line = {0: True, 1: False}.get(status.ACLineStatus)  # 255 = unknown
    percent = None if status.BatteryLifePercent == 255 else int(status.BatteryLifePercent)
    return {"on_battery": line, "battery_percent": percent}
