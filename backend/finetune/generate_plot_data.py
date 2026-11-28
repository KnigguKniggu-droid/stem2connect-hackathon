"""Write labelled synthetic chart images for a Teachable Machine image project."""
import argparse
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw


CLASSES = [
    ("diverging", "Diverging / Unstable Curve"),
    ("high-variance", "High-Variance / Noisy Error Bars"),
    ("saturating", "Saturating / Diminishing Returns"),
    ("clean", "Clean Monotonic Convergence"),
]


def chart(seed: int, category: str) -> Image.Image:
    rng = random.Random(seed)
    dark = rng.random() < 0.16
    background = (29, 35, 45) if dark else rng.choice([(255, 255, 255), (248, 250, 253), (253, 251, 247)])
    foreground = (218, 225, 236) if dark else (36, 41, 53)
    grid = (70, 82, 96) if dark else (220, 225, 234)
    color = rng.choice([(4, 132, 159), (191, 51, 88), (55, 95, 203), (120, 95, 177), (35, 139, 78)])
    image = Image.new("RGB", (224, 224), background)
    draw = ImageDraw.Draw(image)
    left, right, top, bottom = 27 + rng.randrange(11), 214 - rng.randrange(9), 26 + rng.randrange(19), 185 + rng.randrange(11)
    for i in range(5):
        y = top + i * (bottom - top) / 5
        draw.line([(left, y), (right, y)], fill=grid, width=1)
    draw.line([(left, top), (left, bottom), (right, bottom)], fill=foreground, width=2)
    draw.text((left, top - 17), rng.choice(["Evaluation", "Experiment", "Measured response"]), fill=foreground)
    draw.text((left + (right-left)//3, bottom + 10), rng.choice(["Steps", "Samples", "Iteration"]), fill=foreground)
    count = rng.randrange(20, 36)
    curve = []
    bands = []
    amplitude = rng.uniform(0.58, 0.76)
    rate = rng.uniform(2.4, 5.1)
    for index in range(count):
        x = index / (count - 1)
        if category == "diverging":
            y = 0.13 + amplitude * x ** rng.uniform(2.0, 4.3) + rng.uniform(-0.025, 0.025)
            y += max(0, x - 0.48) * rng.uniform(-0.15, 0.22)
        elif category == "saturating":
            y = 0.17 + amplitude * (1 - math.exp(-rate * x)) + rng.uniform(-0.018, 0.018)
        elif category == "clean":
            y = 0.16 + amplitude * math.exp(-rate * x) + rng.uniform(-0.015, 0.015)
        else:
            y = 0.44 + 0.11 * math.sin(6 * x) + rng.uniform(-0.09, 0.09)
        x_pixel = left + (right-left) * x
        y_pixel = bottom - (bottom-top) * min(0.98, max(0.04, y))
        curve.append((x_pixel, y_pixel))
        band = rng.uniform(12, 27) if category == "high-variance" else rng.uniform(1, 4)
        bands.append((x_pixel, max(top + 1, y_pixel - band), min(bottom - 1, y_pixel + band)))
    if category == "high-variance":
        pale = tuple(round(0.28 * tint + 0.72 * paper) for tint, paper in zip(color, background, strict=True))
        if rng.random() < 0.55:
            draw.polygon([(x, top_y) for x, top_y, _ in bands] +
                         [(x, bottom_y) for x, _, bottom_y in reversed(bands)], fill=pale)
        else:
            for x, top_y, bottom_y in bands[::2]:
                draw.line([(x, top_y), (x, bottom_y)], fill=pale, width=3)
                draw.line([(x-4, top_y), (x+4, top_y)], fill=color, width=1)
                draw.line([(x-4, bottom_y), (x+4, bottom_y)], fill=color, width=1)
    draw.line(curve, fill=color, width=rng.randrange(2, 5))
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--train", type=int, default=28)
    parser.add_argument("--holdout", type=int, default=12)
    args = parser.parse_args()
    for split, samples, offset in (("train", args.train, 0), ("holdout", args.holdout, 90_000)):
        for index, (category, _label) in enumerate(CLASSES):
            directory = args.destination / split / category
            directory.mkdir(parents=True, exist_ok=True)
            for sample in range(samples):
                chart(410 + offset + 1000 * index + sample, category).save(directory / f"{sample:03}.png")
    print(f"{args.train * len(CLASSES)} training plots and {args.holdout * len(CLASSES)} separate synthetic holdout plots.")


if __name__ == "__main__":
    main()
