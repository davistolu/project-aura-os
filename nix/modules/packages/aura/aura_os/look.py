"""Your look: a wallpaper and desktop colours made from your accent colour."""

from __future__ import annotations

import colorsys
import math
import shutil
import subprocess
import sys
from pathlib import Path

from .profile import ACCENT, Profile


def _rgb(accent: str) -> tuple[float, float, float]:
    return tuple(int(accent[i:i + 2], 16) / 255 for i in (1, 3, 5))


def wallpaper(path: Path, accent: str = ACCENT, mode: str = "dark", size: tuple[int, int] = (2560, 1440)) -> Path:
    """Curtains of light over a night (or paper) sky, in the given colour."""
    from PIL import Image, ImageChops

    hue, _, saturation = colorsys.rgb_to_hls(*_rgb(accent))
    dark = mode == "dark"
    top = colorsys.hls_to_rgb(hue, 0.045 if dark else 0.93, 0.35 * saturation)
    low = colorsys.hls_to_rgb((hue + 0.06) % 1, 0.11 if dark else 0.84, 0.45 * saturation)
    curtains = [
        (colorsys.hls_to_rgb((hue + shift) % 1, 0.52 if dark else 0.66, min(1, saturation + 0.1)), base, amp, freq, phase)
        for shift, base, amp, freq, phase in ((0.0, 0.62, 0.10, 1.3, 0.4), (0.07, 0.50, 0.08, 2.1, 2.2), (-0.09, 0.74, 0.07, 1.7, 4.1))
    ]
    width, height = 400, 225
    pixels = []
    for y in range(height):
        v = y / (height - 1)
        sky = [a + (b - a) * v for a, b in zip(top, low)]
        for x in range(width):
            u = x / (width - 1)
            colour = sky
            for glow, base, amp, freq, phase in curtains:
                edge = base + amp * math.sin(freq * math.tau * u / 2 + phase) + 0.02 * math.sin(9 * u + phase)
                above = edge - v
                # sharp lower edge, long fade upwards: the shape of a real aurora
                light = math.exp(-above * 5.5) if above >= 0 else math.exp(above * 38)
                light *= (0.42 if dark else 0.5) * (0.7 + 0.3 * math.sin(14 * u + phase * 2))
                colour = [c + (g - c) * light for c, g in zip(colour, glow)]
            pixels.append(tuple(int(max(0, min(1, c)) * 255) for c in colour))
    small = Image.new("RGB", (width, height))
    small.putdata(pixels)
    image = small.resize(size, Image.Resampling.BICUBIC)
    # A little grain hides the banding that smooth dark gradients show.
    grain = Image.effect_noise(size, 2.5).convert("RGB")
    image = ImageChops.add(image, grain, scale=1, offset=-128)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=92)
    return path


def personal_wallpaper(profile: Profile) -> Path:
    accent, mode = profile.data["accent"], profile.data["mode"]
    # The colour is in the name because Plasma ignores a changed file with an unchanged path.
    path = profile.path.parent / f"wallpaper-{accent[1:]}-{mode}.jpg"
    if not path.exists():
        wallpaper(path, accent, mode)
    return path


def apply(profile: Profile) -> list[str]:
    """Apply the look to the running Plasma desktop. Returns what could not be applied."""
    image = personal_wallpaper(profile)
    scheme = "BreezeDark" if profile.data["mode"] == "dark" else "BreezeLight"
    problems: list[str] = []
    for command in (
        ["plasma-apply-colorscheme", scheme],
        ["plasma-apply-colorscheme", "--accent-color", profile.data["accent"]],
        ["plasma-apply-wallpaperimage", str(image)],
    ):
        if not shutil.which(command[0]):
            return ["The desktop colours can only be changed inside the AURA desktop"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=30)
        if done.returncode != 0:
            problems.append((done.stderr or done.stdout).strip() or f"{command[0]} failed")
    if not problems:  # only now is no desktop still showing an older one
        for old in image.parent.glob("wallpaper-*.jpg"):
            if old != image:
                old.unlink()
    return problems


if __name__ == "__main__":  # used at build time to draw the default wallpaper
    wallpaper(Path(sys.argv[1]), *(sys.argv[2:4]))
