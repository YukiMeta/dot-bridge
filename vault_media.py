"""Bounded local video frame extraction; no shell, URLs, paths or model API."""
from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MAX_INPUT = 20 * 1024**2
MAX_OUTPUT = 1024**2
MAX_SECONDS = 30
# Apply OS CPU/file-size limits before exec, avoiding unsafe preexec_fn in threads.
WORKER = """import os, resource, sys
resource.setrlimit(resource.RLIMIT_CPU, (12, 12))
resource.setrlimit(resource.RLIMIT_FSIZE, (1048576, 1048576))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
if sys.platform.startswith('linux'):
    resource.setrlimit(resource.RLIMIT_AS, (805306368, 805306368))
os.execv(sys.argv[1], sys.argv[1:])
"""


def ffmpeg_binary():
    # Use only the binary bundled with the pinned imageio-ffmpeg dependency.
    # No PATH search, caller-controlled command or IMAGEIO_FFMPEG_EXE override.
    import imageio_ffmpeg
    root = Path(imageio_ffmpeg.__file__).resolve().parent / "binaries"
    files = [p for p in root.glob("ffmpeg-*") if p.is_file() and not p.is_symlink() and os.access(p, os.X_OK)]
    if len(files) != 1:
        raise ValueError("media_ffmpeg_unavailable")
    return files[0]


def extract_frame(data: bytes, seconds: int) -> bytes:
    if type(seconds) is not int or not 0 <= seconds <= MAX_SECONDS:
        raise ValueError("media_time_out_of_range")
    if not data or len(data) > MAX_INPUT:
        raise ValueError("media_input_size")
    # Limit to MP4/MOV with a streamable input; no playlists or arbitrary demuxers.
    if len(data) < 12 or data[4:8] != b"ftyp":
        raise ValueError("media_mp4_required")
    try:
        binary = ffmpeg_binary()
    except (ImportError, OSError):
        raise ValueError("media_ffmpeg_unavailable") from None
    cmd = [str(binary), "-hide_banner", "-loglevel", "error", "-nostdin",
           "-max_alloc", "67108864", "-protocol_whitelist", "pipe",
           "-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0",
           "-threads", "1", "-i", "pipe:0", "-ss", str(seconds),
           "-map", "0:v:0", "-an", "-sn", "-dn",
           "-filter_threads", "1", "-vf", "scale=960:960:force_original_aspect_ratio=decrease",
           "-frames:v", "1", "-threads", "1", "-map_metadata", "-1", "-map_chapters", "-1",
           "-c:v", "mjpeg", "-q:v", "4", "-f", "image2pipe", "pipe:1"]
    # Temp regular file bounds stdout through RLIMIT_FSIZE; no output from arbitrary inputs is logged.
    with tempfile.TemporaryDirectory(prefix="vault-frame-") as folder:
        with tempfile.TemporaryFile(dir=folder) as output:
            env = {"PATH": os.defpath, "HOME": folder, "TMPDIR": folder, "LANG": "C"}
            try:
                proc = subprocess.run([sys.executable, "-I", "-B", "-c", WORKER, *cmd],
                                      input=data, stdout=output, stderr=subprocess.DEVNULL,
                                      cwd=folder, env=env, timeout=15, check=False)
            except subprocess.TimeoutExpired:
                raise ValueError("media_timeout") from None
            except OSError:
                raise ValueError("media_ffmpeg_unavailable") from None
            if proc.returncode:
                raise ValueError("media_decode_failed")
            output.seek(0)
            frame = output.read(MAX_OUTPUT+1)
    if not frame or len(frame) > MAX_OUTPUT:
        raise ValueError("media_output_size")
    from PIL import Image
    try:
        with Image.open(io.BytesIO(frame)) as image:
            if image.format != "JPEG" or max(image.size) > 960:
                raise ValueError()
            image.verify()
    except Exception:
        raise ValueError("media_invalid_frame") from None
    return frame
