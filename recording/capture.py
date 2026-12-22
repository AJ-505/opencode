import json, sys, time
from pathlib import Path

source = Path("bench.py").read_text().split("for label in LABELS:\n    prepare(label)")[0]
exec(source.replace('"-x", "120", "-y", "40"', '"-x", "68", "-y", "26"'))

LEAD, END = 0.8, 8.6
SCRIPT = [
    (0.0, "Enter", ["Enter"]),
    (1.6, "Page Down", ["PageDown"]),
    (1.9, "Page Down", ["PageDown"]),
    (2.2, "Page Down", ["PageDown"]),
    (2.5, "Page Down", ["PageDown"]),
    (2.8, "Page Down", ["PageDown"]),
    (3.9, "q", ["-l", "q"]),
    (4.05, "qw", ["-l", "w"]),
    (4.2, "qwe", ["-l", "e"]),
    (4.35, "qwen", ["-l", "n"]),
    (5.4, "Down", ["Down"]),
    (5.7, "Down", ["Down"]),
    (6.6, "Enter", ["Enter"]),
    (7.4, "Enter", ["Enter"]),
]


def record(label):
    start(label)
    time.sleep(20)
    key("/models")
    until(lambda text: "/models" in text, 30)
    time.sleep(1)
    zero = time.monotonic() + LEAD
    pending, frames, keys, last = list(SCRIPT), [], [], None
    captures = 0
    while (now := time.monotonic() - zero) < END:
        if pending and now >= pending[0][0]:
            _, name, args = pending.pop(0)
            keys.append([round((time.monotonic() - zero) * 1000), name])
            key(*args)
        text = pane(True)
        captures += 1
        if text != last:
            frames.append([round((time.monotonic() - zero) * 1000), text])
            last = text
    stop()
    plain = lambda text: re.sub(r"\x1b\[[0-9;:]*m", "", text)
    opened = next(moment for moment, text in frames if shown(plain(text)))
    print(f"RECORDED {label}: captures={captures} changes={len(frames)} enter_at={keys[0][0]} dialog_at={opened}", flush=True)
    print(plain(frames[-1][1]), flush=True)
    return {"keys": keys, "frames": frames, "opened": opened}


for label in LABELS:
    prepare(label)
for attempt in range(3):
    models = counts(f"check {attempt + 1}")
assert models["before"] == models["after"]
known = set(models["before"])
recent = [name.split("/", 1) for name in ["opencode-go/subq-savant-1.4-free", "opencode-go/deepseek-v4.1-flash", "opencode/deepseek-v4.1-flash-free", "opencode-go/iceman-contributor-free"] if name in known]
save_preferences({"recent": [{"providerID": provider, "modelID": model} for provider, model in recent], "favorite": [], "variant": {}})
(OUT / "recording.json").write_text(json.dumps({label: record(label) for label in LABELS}))
