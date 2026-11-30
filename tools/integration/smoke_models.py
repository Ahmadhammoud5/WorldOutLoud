"""Opt-in real local STT/VLM smoke; emits timings/resources, never media or text.

This uses generated pixels and an explicitly consented recording. It is not a
phone, detection, OCR, PostgreSQL or accuracy test. Ollama must already be running.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
from io import BytesIO
import json
from pathlib import Path
import statistics
import subprocess
import time

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.main import app


class Memory(ctypes.Structure):
    _fields_ = [("cb",wintypes.DWORD),("PageFaultCount",wintypes.DWORD),
                *[(name,ctypes.c_size_t) for name in ("PeakWorkingSetSize","WorkingSetSize","QuotaPeakPagedPoolUsage","QuotaPagedPoolUsage","QuotaPeakNonPagedPoolUsage","QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]]


def resources():
    result = {}
    try:
        memory=Memory(); memory.cb=ctypes.sizeof(memory)
        kernel=ctypes.WinDLL("kernel32"); kernel.GetCurrentProcess.restype=wintypes.HANDLE
        info=ctypes.WinDLL("psapi").GetProcessMemoryInfo
        info.argtypes=[wintypes.HANDLE,ctypes.POINTER(Memory),wintypes.DWORD]
        info.restype=wintypes.BOOL
        if not info(kernel.GetCurrentProcess(),ctypes.byref(memory),memory.cb):
            raise OSError("Process memory measurement unavailable")
        result["python_working_set_mib"]=round(memory.WorkingSetSize/1024**2,2)
        result["python_peak_working_set_mib"]=round(memory.PeakWorkingSetSize/1024**2,2)
        gpu=subprocess.run(["nvidia-smi","--query-gpu=memory.used,utilization.gpu","--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=5)
        result["gpu_device_memory_mib_utilization_percent"]=gpu.stdout.strip() if gpu.returncode==0 else None
    except (OSError,subprocess.SubprocessError):
        pass
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio",type=Path,required=True)
    parser.add_argument("--consent",action="store_true",required=True)
    args=parser.parse_args()
    audio=args.audio.read_bytes()
    image=Image.new("RGB",(320,240),"white")
    ImageDraw.Draw(image).rectangle((80,40,240,200),fill="red")
    output=BytesIO(); image.save(output,"JPEG"); jpeg=output.getvalue()
    with TestClient(app) as client:
        def request():
            started=time.perf_counter(); cpu=time.process_time()
            response=client.post("/assistant/ask",files={"audio":("question.m4a",audio,"audio/mp4"),"image":("synthetic.jpg",jpeg,"image/jpeg")})
            result={"status":response.status_code,"http_seconds":round(time.perf_counter()-started,3),"python_cpu_seconds":round(time.process_time()-cpu,3)}
            if response.status_code==200:
                result.update({k:v for k,v in response.json().items() if k.endswith("_seconds")})
            return result
        records=[request() for _ in range(4)]
        with ThreadPoolExecutor(max_workers=2) as executor:
            concurrent=list(executor.map(lambda _:request(),range(2)))
    print(json.dumps({"scope":"real local Whisper/Ollama; generated image; no detection/OCR/database/phone",
          "audio_bytes":len(audio),"image_bytes":len(jpeg),"sequential":records,
          "warm_median_http_seconds":statistics.median(r["http_seconds"] for r in records[1:]),
          "two_concurrent":concurrent,"resources_after":resources(),
          "limits":"CPU is Python process time; concurrent samples overlap. GPU is whole-device post-run snapshot, not peak or per-stage. RAM includes TestClient process; no server/phone throughput guarantee."},indent=2))


if __name__=="__main__": main()
