import json, re, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(sys.argv[1])
DATA = json.loads((OUT / "recording.json").read_text())
FONTS = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono"
REGULAR, BOLD = ImageFont.truetype(FONTS + ".ttf", 16), ImageFont.truetype(FONTS + "-Bold.ttf", 16)
LABEL = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
W, H, COLUMNS, ROWS = 10, 20, 68, 26
GAP, TOP, BOTTOM = 16, 34, 38
SIZE = (GAP * 3 + W * COLUMNS * 2, TOP + H * ROWS + BOTTOM)
BLOCKS = {"█": (0, 0, 1, 1), "▀": (0, 0, 1, 0.5), "▄": (0, 0.5, 1, 1), "┃": (0.4, 0, 0.6, 1), "╹": (0.4, 0, 0.6, 0.5), "▪": (0.25, 0.35, 0.7, 0.6)}


def cells(line):
    front, back, bold = (238, 238, 238), (3, 3, 3), False
    for code, char in re.findall(r"\x1b\[([0-9;:]*)m|(.)", line):
        if char:
            yield char, front, back, bold
            continue
        parts = [int(part or 0) for part in re.split("[;:]", code)]
        while parts:
            head = parts.pop(0)
            if head == 0:
                front, back, bold = (238, 238, 238), (3, 3, 3), False
            elif head in (1, 22):
                bold = head == 1
            elif head in (38, 48) and parts and parts[0] == 2:
                colour, parts = tuple(parts[1:4]), parts[4:]
                front, back = (colour, back) if head == 38 else (front, colour)
            elif head == 39:
                front = (238, 238, 238)
            elif head == 49:
                back = (3, 3, 3)


def terminal(text):
    image = Image.new("RGB", (W * COLUMNS, H * ROWS), (3, 3, 3))
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(text.splitlines()[:ROWS]):
        for column, (char, front, back, bold) in enumerate(list(cells(line))[:COLUMNS]):
            x, y = column * W, row * H
            draw.rectangle((x, y, x + W - 1, y + H - 1), fill=back)
            if char in BLOCKS:
                left, top, right, bottom = BLOCKS[char]
                draw.rectangle((x + left * W, y + top * H, x + right * W - 1, y + bottom * H - 1), fill=front)
            elif char != " ":
                draw.text((x, y), char, font=BOLD if bold else REGULAR, fill=front)
    return image


SCREENS = {label: [(moment, terminal(text)) for moment, text in DATA[label]["frames"]] for label in DATA}


def at(items, moment):
    return next((item for item in reversed(items) if item[0] <= moment), items[0])


def page(moment, caption):
    image = Image.new("RGB", SIZE, (24, 24, 24))
    draw = ImageDraw.Draw(image)
    for index, (label, name) in enumerate((("before", "Before"), ("after", "After"))):
        x = GAP + index * (W * COLUMNS + GAP)
        draw.text((x, 7), name, font=LABEL, fill=(220, 220, 220))
        image.paste(at(SCREENS[label], moment)[1], (x, TOP))
    draw.text((GAP, SIZE[1] - 29), caption, font=LABEL, fill=(220, 220, 220))
    return image


def keys_until(moment):
    pressed = [name for time, name in DATA["before"]["keys"] if time <= moment]
    if not pressed:
        return "/models typed, Enter not pressed yet"
    return ("Typed " if pressed[-1].startswith("q") else "Pressed ") + pressed[-1]


def segment(start, end, slow, step, caption):
    pages = []
    for tick in range(0, round((end - start) * slow), step):
        moment = start + tick / slow
        now = page(moment, caption(moment))
        if pages and pages[-1][0].tobytes() == now.tobytes():
            pages[-1][1] += step
        else:
            pages.append([now, step])
    return pages


slow_end = DATA["before"]["opened"] + 80
movie = segment(-800, 8500, 1, 20, lambda moment: f"Real speed.  {keys_until(moment)}")
movie += segment(-40, slow_end, 8, 80, lambda moment: f"Same open, 8x slower.  {max(0, round(moment / 10) * 10)} ms after Enter")
movie[-1][1] += 1500
images = [image for image, _ in movie]
sample = Image.new("RGB", (SIZE[0], SIZE[1] * 4))
for index, position in enumerate((0, len(images) // 4, len(images) // 2, len(images) - 1)):
    sample.paste(images[position], (0, SIZE[1] * index))
palette = sample.quantize(96)
flat = [image.quantize(palette=palette, dither=Image.Dither.NONE) for image in images]
flat[0].save(OUT / "raw.gif", save_all=True, append_images=flat[1:], duration=[length for _, length in movie], loop=0, disposal=1, optimize=False)
print("GIF frames", len(flat), "seconds", sum(length for _, length in movie) / 1000, "size", SIZE)
