"""The edit: picture, score, ducking, subtitles, loudness and end card, all from the storyboard.

Each shot's picture is cached by a hash of its inputs, so only changed shots are rendered again.
A cached Wan clip is used when there is one; otherwise the keyframe gets a camera move.
"""

import json
import subprocess
from datetime import datetime, timezone
from itertools import groupby

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import assemble
import music
import score as fallback_score
from images import KEYFRAME_DIR, find_image
from keyframes import folder_for
from narration import digest
from shots import SHOT_DIR, cached, file_hash, job_inputs
from validate import ROOT, film_duration

FILM_DIR = ROOT / "outputs" / "film"
SEGMENT_DIR = ROOT / "outputs" / "segments"
FPS = 25
SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080)}
LOUDNESS = "I=-16:TP=-1.5:LRA=11"
VERSION = 1  # raise when the rendering code changes
LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def run(ffmpeg, *args, cwd=None):
    done = subprocess.run([ffmpeg, "-y", "-hide_banner", "-nostats", *map(str, args)],
                          cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(done.stderr[-1500:])
    return done.stderr


def camera_filter(move, frames, width, height, crop=(0, 0, 1)):
    p = f"on/{frames - 1}"
    zoom, x, y = {
        "push_in": (f"1+0.10*{p}", "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"),
        "pull_out": (f"1.10-0.10*{p}", "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"),
        "pan_left": ("1.10", f"(iw-iw/zoom)*(1-{p})", "(ih-ih/zoom)/2"),
        "pan_right": ("1.10", f"(iw-iw/zoom)*{p}", "(ih-ih/zoom)/2"),
    }[move]
    # Upscale first: zoompan moves in whole pixels, which jitters at output size.
    left, top, part = crop
    return (f"crop=iw*{part}:ih*{part}:iw*{left}:ih*{top},"
            f"scale={width * 4}:{height * 4}:force_original_aspect_ratio=increase,"
            f"crop={width * 4}:{height * 4},"
            f"zoompan=z='{zoom}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={FPS},setsar=1")


def picture_source(board, shot, ratio):
    """(path, kind): a current Wan clip if there is one, else the keyframe."""
    keyframe = find_image(folder_for(KEYFRAME_DIR, ratio), shot["id"])
    if keyframe is None:
        raise FileNotFoundError(f"{shot['id']} {ratio}: no keyframe")
    folder = folder_for(SHOT_DIR, ratio)
    if cached(folder, shot["id"], digest(job_inputs(board, shot, ratio, keyframe))):
        return folder / f"{shot['id']}.mp4", "wan"
    return keyframe, "still"


def render_segment(ffmpeg, board, shot, ratio):
    source, kind = picture_source(board, shot, ratio)
    width, height = SIZES[ratio]
    frames = shot["duration_s"] * FPS
    move = shot.get("camera", "push_in")
    crop = shot.get("crop_by_ratio", {}).get(ratio, [0, 0, 1])
    key = digest({"crop": crop, "source": file_hash(source), "kind": kind, "camera": move, "frames": frames,
                  "size": [width, height], "version": VERSION})
    folder = folder_for(SEGMENT_DIR, ratio)
    path, key_path = folder / f"{shot['id']}.mp4", folder / f"{shot['id']}.sha256"
    if path.is_file() and key_path.is_file() and key_path.read_text() == key:
        print(f"  {shot['id']} {ratio}: cached")
        return path
    folder.mkdir(parents=True, exist_ok=True)
    if kind == "still":
        inputs, vf = ["-i", source], camera_filter(move, frames, width, height, crop)
    else:  # hold the last frame if the clip is shorter than the shot
        inputs = ["-i", source]
        vf = (f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
              f"fps={FPS},tpad=stop_mode=clone:stop_duration={shot['duration_s']},setsar=1")
    run(ffmpeg, *inputs, "-vf", vf, "-frames:v", frames, "-an", "-c:v", "libx264", "-preset", "medium",
        "-crf", "18", "-pix_fmt", "yuv420p", path)
    key_path.write_text(key)
    print(f"  {shot['id']} {ratio}: rendered from {kind}")
    return path


def end_card(board, ratio, path):
    width, height = SIZES[ratio]
    image = Image.new("RGB", (width, height), (24, 16, 12))
    draw = ImageDraw.Draw(image)
    ethiopic = subprocess.run(["fc-match", "-f", "%{file}", "Noto Sans Ethiopic"],
                              capture_output=True, text=True, check=True).stdout
    y = height * 0.38
    blocks = [(board["title"], LATIN, 84, (240, 200, 140)),
              (board["end_card"]["text_en"], LATIN, 54, (245, 240, 232)),
              (board["end_card"]["text_local"], ethiopic, 50, (245, 240, 232))]
    for text, font_path, size, colour in blocks:
        fonts = {True: ImageFont.truetype(font_path, size), False: ImageFont.truetype(LATIN, size)}

        def parts(line):  # the Ethiopic font has no Latin letters, so switch font by script
            return [(fonts[is_ethiopic], "".join(group)) for is_ethiopic, group
                    in groupby(line, key=lambda c: "\u1200" <= c <= "\u139f")]

        def length(line):
            return sum(draw.textlength(text, font=font) for font, text in parts(line))

        lines = [""]
        for word in text.split():
            trial = f"{lines[-1]} {word}".strip()
            if lines[-1] and length(trial) > width * 0.84:
                lines.append(word)
            else:
                lines[-1] = trial
        for line in lines:
            x = (width - length(line)) / 2
            for font, run_text in parts(line):
                draw.text((x, y), run_text, font=font, fill=colour, anchor="lm")
                x += draw.textlength(run_text, font=font)
            y += size * 1.45
        y += size * 0.7
    image.save(path)


def ass_time(seconds):
    cs = round(seconds * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def ass_file(board, clips, ratio):
    width, height = SIZES[ratio]
    size, margin_v = (58, 300) if ratio == "9:16" else (54, 70)
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0",
             "", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, "
             "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV",
             f"Style: Sub,DejaVu Sans,{size},&H00FFFFFF,&H00000000,&H80000000,0,1,4,1,2,80,80,{margin_v}",
             "", "[Events]", "Format: Layer, Start, End, Style, Text"]
    for (shot, start), (_, samples) in zip(assemble.timeline(board), clips):
        spoken = assemble.LEAD_IN_S + len(samples) / assemble.RATE
        end = start + min(shot["duration_s"] - 0.1, max(spoken + 1.0, 0.8 * shot["duration_s"]))
        text = shot["narration"]["subtitle_en"].replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{ass_time(start + 0.3)},{ass_time(end)},Sub,{text}")
    return "\n".join(lines) + "\n"


def score_track(ffmpeg, board, total):
    """(samples in -1..1, label). The chosen ACE-Step candidate, else the synthesized score."""
    chosen = board["score"]["chosen"]
    if chosen is None:
        return fallback_score.render(board, total, assemble.RATE), "synthesized fallback (not ACE-Step)"
    if not music.is_current(board["score"], chosen):
        raise ValueError(f"score.chosen is {chosen}, but that candidate is missing or out of date")
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", str(music.candidate(chosen)), "-f", "s16le",
                          "-ac", "1", "-ar", str(assemble.RATE), "-"], capture_output=True, check=True).stdout
    samples = np.frombuffer(raw, "<i2").astype(float) / 32768
    track = np.zeros(round(total * assemble.RATE))
    track[:len(samples)] = samples[:len(track)]
    fade = 3 * assemble.RATE
    track[-fade:] *= np.linspace(1, 0, fade)
    track /= max(1e-9, np.abs(track).max()) / 0.7
    for cue in board["music_cues"]:
        track[int(cue["start_s"] * assemble.RATE):int(cue["end_s"] * assemble.RATE)] *= 10 ** ((cue["gain_db"] + 10) / 20)
    return track, f"ACE-Step candidate, seed {chosen}"


def soundtrack(ffmpeg, board, clips, folder):
    """Duck the score under the narration, then normalise loudness in two passes."""
    total = film_duration(board)
    track, label = score_track(ffmpeg, board, total)
    curve = np.array(assemble.duck_curve(len(track), clips, board["ducking"]))
    out = track * curve * 32767 * 0.45
    for start, samples in clips:
        out[start:start + len(samples)] += np.array(samples, dtype=float)
    mixed = folder / "mix.wav"
    assemble.write_wav(mixed, assemble.array.array("h", np.clip(np.round(out), -32768, 32767).astype(np.int16).tobytes()))
    report = run(ffmpeg, "-i", mixed, "-af", f"loudnorm={LOUDNESS}:print_format=json", "-f", "null", "-")
    found = json.loads(report[report.rindex("{"):report.rindex("}") + 1])
    second = (f"loudnorm={LOUDNESS}:measured_I={found['input_i']}:measured_TP={found['input_tp']}:"
              f"measured_LRA={found['input_lra']}:measured_thresh={found['input_thresh']}:"
              f"offset={found['target_offset']}:linear=true")
    final = folder / "soundtrack.wav"
    run(ffmpeg, "-i", mixed, "-af", second, "-ar", "48000", "-ac", "2", final)
    return final, label


def measure_loudness(ffmpeg, path):
    report = run(ffmpeg, "-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-")
    summary = report[report.rindex("Summary:"):]
    value = lambda name: float(summary.split(name)[1].split()[0])
    return {"integrated_lufs": value("I:"), "true_peak_dbfs": value("Peak:")}


def build_film(board, ffmpeg, out_dir=FILM_DIR):
    started = datetime.now(timezone.utc)
    clips = assemble.load_narration(board, assemble.NARRATION_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    audio, label = soundtrack(ffmpeg, board, clips, out_dir)
    print(f"score: {label}")
    (out_dir / "film_en.srt").write_text(assemble.subtitles(board), encoding="utf-8")
    report = {"built": started.isoformat(timespec="seconds"), "score": label, "outputs": {}}
    card_s = board["end_card"]["duration_s"]
    for ratio in board["aspect_ratios"]:
        tag = ratio.replace(":", "x")
        segments = [render_segment(ffmpeg, board, shot, ratio) for shot in board["shots"]]
        card = out_dir / f"end_card_{tag}.png"
        end_card(board, ratio, card)
        (out_dir / f"subs_{tag}.ass").write_text(ass_file(board, clips, ratio), encoding="utf-8")
        inputs = [arg for segment in segments for arg in ("-i", segment)]
        inputs += ["-loop", "1", "-framerate", FPS, "-t", card_s, "-i", card, "-i", audio]
        count = len(segments) + 1
        graph = ("".join(f"[{i}:v]" for i in range(count)) + f"concat=n={count}:v=1:a=0,"
                 f"fade=t=in:st=0:d=0.5,fade=t=out:st={film_duration(board) - 0.8}:d=0.8,"
                 f"subtitles=subs_{tag}.ass,format=yuv420p[v]")
        target = out_dir / f"ingocha_{tag}.mp4"
        run(ffmpeg, *inputs, "-filter_complex", graph, "-map", "[v]", "-map", f"{count}:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "192k",
            "-t", film_duration(board), "-movflags", "+faststart", target.name, cwd=out_dir)
        report["outputs"][target.name] = {
            **measure_loudness(ffmpeg, target),
            "pictures": [picture_source(board, shot, ratio)[1] for shot in board["shots"]]}
        print(f"wrote {target}")
    report["build_seconds"] = round((datetime.now(timezone.utc) - started).total_seconds(), 1)
    (out_dir / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
