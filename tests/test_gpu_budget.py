"""GPU budget: keep Qwen fully on the GPU (a split Qwen was measured 15.3 s vs 1.07 s per answer)."""
import asyncio
import unittest

from backend.integration.gpu_budget import GpuBudget


class FakeAssistant:
    def __init__(self, fractions, loaded=True):
        self.fractions, self.loaded, self.reloads, self.warms = list(fractions), loaded, 0, 0

    async def placement(self):
        if not self.loaded:
            return {"loaded": False, "gpu_fraction": None}
        return {"loaded": True, "gpu_fraction": self.fractions[0]}

    async def reload(self):
        self.reloads += 1
        if len(self.fractions) > 1:
            self.fractions.pop(0)

    async def warm(self):
        self.warms += 1; self.loaded = True


class FakeTranscriber:
    def __init__(self, gpu=True):
        self.gpu, self.moved = gpu, 0

    def on_gpu(self):
        return self.gpu

    def move_to_cpu(self):
        self.gpu = False; self.moved += 1

    def status(self):
        return {"device": "gpu" if self.gpu else "cpu"}


def run(coroutine):
    return asyncio.run(coroutine)


class GpuBudgetTests(unittest.TestCase):
    def test_full_gpu_is_left_alone(self):
        assistant, transcriber = FakeAssistant([1.0]), FakeTranscriber()
        state = run(GpuBudget(assistant, transcriber).ensure("question"))
        self.assertEqual((state["qwen_gpu_fraction"], assistant.reloads, transcriber.moved), (1.0, 0, 0))

    def test_split_qwen_is_reloaded(self):
        assistant, transcriber = FakeAssistant([0.78, 1.0]), FakeTranscriber()
        state = run(GpuBudget(assistant, transcriber).ensure("question"))
        self.assertEqual((state["qwen_gpu_fraction"], assistant.reloads, transcriber.moved), (1.0, 1, 0))

    def test_whisper_leaves_the_gpu_when_qwen_still_does_not_fit(self):
        assistant, transcriber = FakeAssistant([0.78, 0.9, 1.0]), FakeTranscriber()
        budget = GpuBudget(assistant, transcriber)
        state = run(budget.ensure("start"))
        self.assertEqual((state["qwen_gpu_fraction"], assistant.reloads, transcriber.moved), (1.0, 2, 1))
        self.assertIn("moved Whisper to the CPU", " ".join(n["text"] for n in budget.report()["notes"]))

    def test_not_loaded_qwen_is_loaded_first(self):
        assistant = FakeAssistant([1.0], loaded=False)
        state = run(GpuBudget(assistant, FakeTranscriber()).ensure("start"))
        self.assertEqual((assistant.warms, state["qwen_loaded"]), (1, True))


if __name__ == "__main__":
    unittest.main()
