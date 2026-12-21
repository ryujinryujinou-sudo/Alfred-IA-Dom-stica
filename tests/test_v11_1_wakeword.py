from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_requirements_use_litert_not_tflite_runtime():
    t = (ROOT / "requirements-v11.1-wakeword.txt").read_text(encoding="utf-8")
    assert "tflite-runtime>" not in t
    assert "ai-edge-litert" in t
    assert "onnxruntime" in t

def test_listener_auto_backend():
    t = (ROOT / "app/alfred_wake_listener.py").read_text(encoding="utf-8")
    assert 'self.framework = os.environ.get("ALFRED_WAKEWORD_FRAMEWORK", "auto")' in t
    assert 'framework = "onnx" if self.model_path.suffix.lower() == ".onnx" else "tflite"' in t

def test_service_auto_backend():
    t = (ROOT / "systemd/alfred-agent.service").read_text(encoding="utf-8")
    assert "ALFRED_WAKEWORD_FRAMEWORK=auto" in t

def test_setup_uses_modern_installer():
    t = (ROOT / "scripts/configurar_alfred_v11.sh").read_text(encoding="utf-8")
    assert "instalar_wakeword_python312.py" in t
