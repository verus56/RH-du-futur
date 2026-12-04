"""RÃ©gÃ©nÃ¨re les petites fixtures audio (ffmpeg requis, usage manuel uniquement).

    python tests/fixtures/generate_audio.py
"""
import subprocess
import wave
from pathlib import Path

OUT = Path(__file__).parent / "audio"


def _ff(args: list[str], dest: str) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.3",
         "-ac", "1", *args, str(OUT / dest)],
        check=True,
    )


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    _ff(["-ar", "48000", "-c:a", "opus", "-strict", "-2", "-b:a", "16k"], "sample.webm")
    _ff(["-ar", "48000", "-c:a", "opus", "-strict", "-2", "-b:a", "16k"], "sample.ogg")
    _ff(["-ar", "16000", "-c:a", "aac", "-b:a", "24k", "-movflags", "+faststart"], "sample.mp4")
    _ff(["-ar", "16000", "-c:a", "mp3_mf"], "sample.mp3")
    _ff(["-ar", "16000", "-c:a", "pcm_s16le"], "sample.wav")
    with wave.open(str(OUT / "silence.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 4800)
    (OUT / "fake.webm").write_text("Ceci est du texte, pas de l'audio.\n", encoding="utf-8")
    (OUT / "document.pdf").write_bytes(
        b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
    )


if __name__ == "__main__":
    main()


