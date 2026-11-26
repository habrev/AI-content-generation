"""Pipeline stage: assemble. Builds the film (see film.py), or the radio cut with --radio-cut."""

import array
import math
import os
import shutil
import subprocess
import sys
import wave

from narration import digest, request_for
from validate import ROOT, film_duration, load_storyboard

NARRATION_DIR = ROOT / "outputs" / "narration"
OUT_DIR = ROOT / "outputs" / "radio_cut"
RATE = 24000
LEAD_IN_S = 0.5  # pause between the start of a shot and its narration
PLACEHOLDER_NOTES = (220.0, 261.63, 329.63, 293.66)  # one per beat, repeating
BEAT_S = 2.0


def gain(db):
    return 10 ** (db / 20)


def timeline(board):
    """Return (shot, start_seconds) pairs."""
    start = 0
    for shot in board["shots"]:
        yield shot, start
        start += shot["duration_s"]


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
            raise ValueError(f"{path.name}: expected 16-bit mono {RATE} Hz")
        samples = array.array("h", w.readframes(w.getnframes()))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def load_narration(board, folder):
    """Return (start_sample, samples) per shot; fail if any is missing or too long."""
    clips, problems = [], []
    for shot, start in timeline(board):
        path = folder / f"{shot['id']}.wav"
        if not path.is_file():
            problems.append(f"{shot['id']}: no narration file")
            continue
        key_path = path.with_suffix(".sha256")
        expected = digest(request_for(board["voice"], shot["narration"]["text"]))
        if not key_path.is_file() or key_path.read_text() != expected:
            problems.append(f"{shot['id']}: narration file is out of date")
            continue
        samples = read_wav(path)
        needed = LEAD_IN_S + len(samples) / RATE
        if needed > shot["duration_s"]:
            problems.append(f"{shot['id']}: needs {needed:.1f}s but the shot is {shot['duration_s']}s")
        clips.append((round((start + LEAD_IN_S) * RATE), samples))
    if problems:
        raise ValueError("\n".join(problems))
    return clips


def placeholder_music(board):
    """Plain synthesized tones at each cue's level. This is NOT the film's score."""
    total = round(film_duration(board) * RATE)
    music = [0.0] * total
    for cue in board["music_cues"]:
        first, last = round(cue["start_s"] * RATE), min(round(cue["end_s"] * RATE), total)
        level = gain(cue["gain_db"]) * 9000
        for i in range(first, last):
            t = i / RATE
            into = t % BEAT_S
            envelope = min(into / 0.02, 1.0) * math.exp(-1.8 * into)
            note = PLACEHOLDER_NOTES[int(t // BEAT_S) % len(PLACEHOLDER_NOTES)]
            music[i] = level * envelope * math.sin(2 * math.pi * note * t)
    return music


def duck_curve(total, clips, ducking):
    """Music multiplier per sample: lowered before each line, restored after it."""
    low = gain(-ducking["reduction_db"])
    attack = max(1, round(ducking["attack_ms"] * RATE / 1000))
    release = max(1, round(ducking["release_ms"] * RATE / 1000))
    curve = [1.0] * total
    for start, samples in clips:
        end = start + len(samples)
        for i in range(max(0, start - attack), min(total, end + release)):
            if i < start:
                value = 1 - (1 - low) * (i - (start - attack)) / attack
            elif i < end:
                value = low
            else:
                value = low + (1 - low) * (i - end) / release
            curve[i] = min(curve[i], value)
    return curve


def mix(board, clips):
    music = placeholder_music(board)
    curve = duck_curve(len(music), clips, board["ducking"])
    out = [m * c for m, c in zip(music, curve)]
    for start, samples in clips:
        for offset, sample in enumerate(samples):
            out[start + offset] += sample
    return array.array("h", (max(-32768, min(32767, round(v))) for v in out))


def write_wav(path, samples):
    if sys.byteorder == "big":
        samples = array.array("h", samples)
        samples.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def srt_time(seconds):
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def subtitles(board):
    cues = [(start, start + shot["duration_s"], shot["narration"]["subtitle_en"])
            for shot, start in timeline(board)]
    total = film_duration(board)
    card = board["end_card"]
    cues.append((total - card["duration_s"], total, f"{card['text_en']}\n{card['text_local']}"))
    return "".join(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n"
                   for n, (a, b, text) in enumerate(cues, 1))


def build_radio_cut(board, narration_dir=NARRATION_DIR, out_dir=OUT_DIR, ffmpeg=None):
    clips = load_narration(board, narration_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wav = out_dir / "radio_cut.wav"
    write_wav(wav, mix(board, clips))
    (out_dir / "radio_cut.srt").write_text(subtitles(board), encoding="utf-8")
    print(f"wrote {wav}")
    if not ffmpeg:
        print("FFmpeg not found, so no black-screen video was made. See README.md.")
        return
    # Run inside out_dir so the subtitle filter gets a path with nothing to escape.
    subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", f"color=c=black:s=1280x720:r=25:d={film_duration(board)}",
         "-i", "radio_cut.wav", "-vf", "subtitles=radio_cut.srt",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "libmp3lame", "-ar", "48000", "-ac", "2", "-b:a", "192k",
         "-movflags", "+faststart", "-shortest", "radio_cut.mp4"],
        cwd=out_dir, check=True)
    print(f"wrote {out_dir / 'radio_cut.mp4'}")


def main() -> None:
    board = load_storyboard()
    ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        try:
            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            pass
    try:
        if "--radio-cut" in sys.argv[1:]:
            build_radio_cut(board, ffmpeg=ffmpeg)
            return
        if not ffmpeg:
            sys.exit("FFmpeg not found. Run: make setup")
        sys.modules.setdefault("assemble", sys.modules[__name__])
        from film import build_film
        build_film(board, ffmpeg)
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        sys.exit(f"Cannot assemble:\n{exc}")


if __name__ == "__main__":
    main()
