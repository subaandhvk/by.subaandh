"""Download the transcription models into the image (HF_HOME, TORCH_HOME), the same ones transcribe.py loads."""
import os
import whisperx

model = os.environ.get("REEL_WHISPER_MODEL", "small.en")
whisperx.load_model(model, "cpu", compute_type="int8", language="en")
whisperx.load_align_model(language_code="en", device="cpu")
print(f"models ready: whisper {model} + English alignment")
