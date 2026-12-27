"""Find the text lines in a photo with RapidOCR, and cut out enlarged pictures.

recipe_reader.py runs this file as a program, with the Python at
WEIGHT_LOSS_RECIPE_OCR_PYTHON, because RapidOCR needs its own environment. It
cannot import from this project. Everything stays on this computer.

read <folder>   turn photo.jpg in the folder upright, save it as page.jpg, and
                write the text lines to standard output as JSON
crop <folder>   make 0.jpg, 1.jpg ... from page.jpg, one for each group of lines
                in the JSON on standard input. All other text is covered, so
                that the second reader sees only these lines.
"""

import json
import logging
import sys
from pathlib import Path
from typing import Any

import cv2  # pyright: ignore[reportMissingImports]
import numpy  # pyright: ignore[reportMissingImports]

MAX_SIDE = 4000
THREADS = 6
# About 400 characters that are upright and sure. A page on its side has almost none.
CLEAR = 400
MARGIN = 25  # pixels around the lines


def _reader() -> Any:
    from rapidocr import RapidOCR  # pyright: ignore[reportMissingImports]

    logging.disable(logging.CRITICAL)
    # The default limits lose the lines near the fold of a page.
    return RapidOCR(params={
        "Global.max_side_len": MAX_SIDE, "Det.limit_side_len": 2000,
        "Det.limit_type": "max", "Det.thresh": 0.2, "Det.box_thresh": 0.3,
        "Global.text_score": 0.3,
        "EngineConfig.onnxruntime.intra_op_num_threads": THREADS,
    })


def _lines(engine: Any, image: Any) -> list[dict[str, Any]]:
    found = engine(image, use_cls=False)
    if found.boxes is None:
        return []
    return [
        {
            "box": [[round(float(x)), round(float(y))] for x, y in box],
            "text": text, "score": round(float(score), 3),
        }
        for box, text, score in zip(found.boxes, found.txts, found.scores)
    ]


def _quality(rows: list[dict[str, Any]]) -> float:
    """High for many sure characters in lines that are wider than high."""
    total = 0.0
    for row in rows:
        xs, ys = zip(*row["box"])
        if max(xs) - min(xs) > max(ys) - min(ys):
            total += len(row["text"]) * row["score"] ** 4
    return total


def _save(path: Path, image: Any) -> None:
    cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 95])


def read(folder: Path) -> None:
    image = cv2.imread(str(folder / "photo.jpg"))
    if image is None:
        sys.exit("the photo cannot be opened")
    scale = MAX_SIDE / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    engine = _reader()
    turns = (
        None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180,
    )
    small = cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    scores = [_quality(_lines(engine, small))]
    if scores[0] < CLEAR:  # a page that is upright and sharp needs no other test
        scores += [_quality(_lines(engine, cv2.rotate(small, turn))) for turn in turns[1:]]
    turn = turns[scores.index(max(scores))]
    page = image if turn is None else cv2.rotate(image, turn)
    _save(folder / "page.jpg", page)
    json.dump(_lines(engine, page), sys.stdout)


def crop(folder: Path) -> None:
    order = json.load(sys.stdin)
    page = cv2.imread(str(folder / "page.jpg"))
    boxes = [numpy.array(box, dtype=numpy.int32) for box in order["boxes"]]
    for number, group in enumerate(order["groups"]):
        wanted = group["lines"]
        # The colour of the paper covers the other lines.
        pixels = []
        for box in (boxes[n].clip(0) for n in wanted):
            (x0, y0), (x1, y1) = box.min(axis=0), box.max(axis=0) + 1
            pixels.append(page[y0:y1, x0:x1].reshape(-1, 3))
        middle = numpy.median(numpy.concatenate(pixels), axis=0)
        paper = tuple(int(value) for value in middle)
        picture = page.copy()
        for n, box in enumerate(boxes):
            if n not in wanted:
                cv2.fillPoly(picture, [box], paper)
        points = numpy.concatenate([boxes[n] for n in wanted])
        x0, y0 = (points.min(axis=0) - MARGIN).clip(0)
        x1, y1 = points.max(axis=0) + MARGIN
        top, bottom = max(min(y0, group["top"]), 0), max(y1, group["bottom"])
        _save(folder / f"{number}.jpg", picture[top:bottom, x0:x1])


if __name__ == "__main__":
    {"read": read, "crop": crop}[sys.argv[1]](Path(sys.argv[2]))
