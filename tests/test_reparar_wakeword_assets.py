import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.reparar_wakeword_assets import prepare_tflite_interpreter


class FakeInterpreter:
    def __init__(self):
        self.calls = []

    def resize_tensor_input(self, index, shape, strict=False):
        self.calls.append(("resize", index, shape, strict))

    def allocate_tensors(self):
        self.calls.append(("allocate",))


def test_melspectrogram_is_resized_before_allocation():
    interpreter = FakeInterpreter()
    prepare_tflite_interpreter(interpreter, "melspectrogram.tflite")
    assert interpreter.calls == [
        ("resize", 0, [1, 1280], True),
        ("allocate",),
    ]


def test_embedding_uses_fixed_shape_before_allocation():
    interpreter = FakeInterpreter()
    prepare_tflite_interpreter(interpreter, "embedding_model.tflite")
    assert interpreter.calls == [("allocate",)]
