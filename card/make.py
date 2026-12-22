import html, re, sys
from pathlib import Path

FRAMES = Path(sys.argv[1])
ROWS, COLUMNS = slice(9, 33), (22, 102)


def cells(line):
    front, back, bold, out = None, None, False, []
    for code, char in re.findall(r"\x1b\[([0-9;:]*)m|(.)", line):
        if char:
            out.append((char, front, back, bold))
            continue
        parts = [int(part or 0) for part in re.split("[;:]", code)]
        while parts:
            head = parts.pop(0)
            if head == 0:
                front, back, bold = None, None, False
            elif head == 1:
                bold = True
            elif head == 22:
                bold = False
            elif head in (38, 48) and parts and parts[0] == 2:
                colour = "rgb(%d,%d,%d)" % tuple(parts[1:4])
                parts = parts[4:]
                front, back = (colour, back) if head == 38 else (front, colour)
            elif head == 39:
                front = None
            elif head == 49:
                back = None
    return out


def screen(path):
    lines = [cells(line) for line in path.read_text().splitlines()]
    rows = []
    for line in lines[ROWS]:
        line = line + [(" ", None, None, False)] * (COLUMNS[1] - len(line))
        spans, last, text = [], None, ""
        for char, *style in line[slice(*COLUMNS)] + [("", "end", None, False)]:
            if style != last and text:
                front, back, bold = last
                css = "".join([f"color:{front};" if front else "", f"background:{back};" if back else "", "font-weight:700;" if bold else ""])
                spans.append(f'<span style="{css}">{html.escape(text)}</span>')
                text = ""
            last, text = style, text + char
        rows.append(f"<div>{''.join(spans)}</div>")
    return "".join(rows)


PAGE = """<!doctype html><meta charset="utf-8"><title>opencode model dialog, before and after</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Inter+Tight:wght@400;500;600&display=block">
<style>
*{box-sizing:border-box}body{margin:0;width:1600px;height:800px;background:#00091a;color:#fff;font-family:"Inter Tight",sans-serif;padding:20px;display:grid;grid-template:minmax(0,1fr) 44px/minmax(0,1fr) minmax(0,1fr);gap:12px}
section{border-radius:10px;padding:34px 32px 32px;display:flex;flex-direction:column;justify-content:space-between}
.before{background:#e9edf2;color:#00091a}.after{background:#1666b8}
header{display:flex;justify-content:space-between;align-items:flex-end}
h2{margin:0;font-size:30px;font-weight:500;letter-spacing:-.6px}p{margin:8px 0 0;font-size:18px;opacity:.72}
strong{font:400 96px/0.8 "JetBrains Mono",monospace;letter-spacing:-7px;white-space:nowrap}strong small{font-size:36px;letter-spacing:-1px;margin-left:16px}
.term{background:#030303;border-radius:8px;padding:16px 18px;overflow:hidden;font:14px/20px "JetBrains Mono",monospace;font-variant-ligatures:none;color:#fff}
.term div{white-space:pre;height:20px;width:672px;overflow:hidden}.term span{display:inline-block;height:20px;vertical-align:top}
footer{grid-column:1/3;display:flex;justify-content:space-between;align-items:center;padding:0 12px;font-size:17px;color:#a9b8cc}
</style>
<section class="before"><header><div><h2>Before</h2><p>Still on the command menu</p></div><strong>287<small>ms</small></strong></header><div class="term">BEFORE</div></section>
<section class="after"><header><div><h2>After</h2><p>The model list is open</p></div><strong>68<small>ms</small></strong></header><div class="term">AFTER</div></section>
<footer><span>Both screens: 154 ms after Enter on /models, 1,066 models, one start each</span><span>Large numbers: median time to open, 12 fresh starts per build on one GitHub runner</span></footer>"""

Path(sys.argv[2]).write_text(PAGE.replace("BEFORE</div>", screen(FRAMES / "before/0154.ansi") + "</div>").replace("AFTER</div>", screen(FRAMES / "after/0154.ansi") + "</div>"))
