import json, os, re, statistics, subprocess, sys, time
from pathlib import Path

ROOT, ROUNDS = Path(sys.argv[1]), int(sys.argv[2])
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)
PROVIDERS = ["deepseek", "github-copilot", "kilo", "nvidia", "openai", "opencode", "opencode-go", "openrouter"]
LABELS = ["before", "after"]
TMUX = ["tmux", "-L", "bench", "-f", "/dev/null"]


def catalogue():
    full = json.loads((ROOT / "catalogue.json").read_text())
    kept = {name: full[name] for name in PROVIDERS if name in full}
    (ROOT / "models.json").write_text(json.dumps(kept))
    return kept


def placeholders(kept):
    return {name: "placeholder" for provider in kept.values() for name in provider["env"] if re.search("KEY|TOKEN", name)}


KEYS = placeholders(catalogue())


def env(label):
    home = ROOT / f"home-{label}"
    return {
        **KEYS,
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
        "TERM": "xterm-256color",
        "COLORTERM": "truecolor",
        "LANG": "C.UTF-8",
        "XDG_DATA_HOME": str(home / "data"),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_STATE_HOME": str(home / "state"),
        "XDG_CACHE_HOME": str(home / "cache"),
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_DISABLE_MODELS_FETCH": "1",
        "OPENCODE_MODELS_PATH": str(ROOT / "models.json"),
    }


def prepare(label):
    home = ROOT / f"home-{label}"
    for part in ("config/opencode", "data/opencode", "state/opencode", "cache", "work"):
        (home / part).mkdir(parents=True, exist_ok=True)
    (home / "config/opencode/opencode.json").write_text(json.dumps({"$schema": "https://opencode.ai/config.json", "autoupdate": False}))


def listed(label):
    result = subprocess.run([str(ROOT / "bin" / label), "models", "--standalone"], env=env(label), cwd=ROOT / f"home-{label}/work", capture_output=True, text=True, timeout=180)
    return sorted(line.strip() for line in result.stdout.splitlines() if re.match(r"^[\w.-]+/\S+$", line.strip()))


def preferences(models):
    names = [name for name in models if "qwen" not in name.lower()]
    picks = [names[len(names) * step // 14] for step in range(1, 14)]
    entries = [{"providerID": name.split("/", 1)[0], "modelID": name.split("/", 1)[1]} for name in picks]
    return {"recent": entries[:10], "favorite": entries[10:], "variant": {}}


def save_preferences(value):
    for label in LABELS:
        (ROOT / f"home-{label}/state/opencode/model.json").write_text(json.dumps(value))


def tm(*args):
    return subprocess.run(TMUX + list(args), env=env("before"), capture_output=True, text=True).stdout


def pane(colour=False):
    return tm("capture-pane", "-t", "p", "-p", *(["-e"] if colour else []))


def until(check, limit):
    start = time.monotonic()
    while time.monotonic() - start < limit:
        if check(pane()):
            return time.monotonic()
        time.sleep(0.005)
    raise TimeoutError("timeout\n" + pane())


def settled():
    last, since = pane(True), time.monotonic()
    limit = since + 20
    while time.monotonic() < limit:
        time.sleep(0.1)
        now = pane(True)
        if now != last:
            last, since = now, time.monotonic()
        if time.monotonic() - since > 0.8:
            return
    print("screen did not settle", flush=True)


def shown(text):
    return "favorite ctrl+f" in text.lower()


def results_shown(text):
    lines = [re.sub(r"^[^A-Za-z]+", "", line) for line in text.splitlines()]
    return any(line.startswith("qwen") for line in lines) and any(line.startswith("Qwen") for line in lines)


def used():
    pid = tm("list-panes", "-t", "p", "-F", "#{pane_pid}").strip()
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) * 10


def cpu():
    values = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
    return sum(values), values[3] + values[4]


def start(label):
    subprocess.run(TMUX + ["kill-server"], capture_output=True)
    began = time.monotonic()
    command = f"exec {ROOT}/bin/{label} --standalone"
    subprocess.run(TMUX + ["new-session", "-d", "-s", "p", "-x", "120", "-y", "40", "-c", str(ROOT / f"home-{label}/work"), command], env=env(label), check=True)
    until(lambda text: "Ask anything" in text, 120)
    return round((time.monotonic() - began) * 1000)


def stop():
    subprocess.run(TMUX + ["kill-server"], capture_output=True)
    time.sleep(2)


def key(*names):
    tm("send-keys", "-t", "p", *names)


def open_dialog():
    key("/models")
    until(lambda text: "/models" in text, 30)
    time.sleep(0.7)
    before, began = used(), time.monotonic()
    key("Enter")
    done = until(shown, 120)
    return round((done - began) * 1000), used() - before


def close_dialog():
    key("Escape")
    until(lambda text: not shown(text), 30)
    time.sleep(1)


def measure(label, round_number):
    boot = start(label)
    time.sleep(20)
    load = os.getloadavg()[0]
    rows = []
    for nth in ("first", "second"):
        whole = cpu()
        open_ms, open_cpu = open_dialog()
        time.sleep(0.5)
        before, began = used(), time.monotonic()
        key("qwen")
        search_ms = round((until(results_shown, 120) - began) * 1000)
        search_cpu = used() - before
        after = cpu()
        busy = round(100 * (1 - (after[1] - whole[1]) / max(1, after[0] - whole[0])))
        close_dialog()
        rows.append({"label": label, "round": round_number, "open": nth, "open_ms": open_ms, "open_cpu_ms": open_cpu, "search_ms": search_ms, "search_cpu_ms": search_cpu, "machine_busy": busy, "load1": round(load, 2), "boot_ms": boot})
    return rows


def capture(label, name):
    settled()
    folder = OUT / "screens" / label
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.txt").write_text(pane())
    (folder / f"{name}.ansi").write_text(pane(True))


def wheel(direction, times):
    for _ in range(times):
        key("-l", f"\x1b[<{64 if direction == 'up' else 65};60;20M")
        time.sleep(0.03)


def repeat(name, times):
    for _ in range(times):
        key(name)
        time.sleep(0.05)


def clear(length):
    repeat("BSpace", length)


def walk(label):
    start(label)
    time.sleep(20)
    open_dialog()
    capture(label, "01-open")
    repeat("Down", 5)
    capture(label, "02-down-5")
    repeat("Down", 60)
    capture(label, "03-down-65")
    repeat("Up", 20)
    capture(label, "04-up-20")
    repeat("PageDown", 5)
    capture(label, "05-page-down-5")
    repeat("PageUp", 2)
    capture(label, "06-page-up-2")
    key("End")
    capture(label, "07-end")
    key("Home")
    capture(label, "08-home")
    key("Up")
    capture(label, "09-up-from-top")
    key("Down")
    capture(label, "10-down-from-end")
    wheel("down", 60)
    capture(label, "11-wheel-down-60")
    wheel("up", 25)
    capture(label, "12-wheel-up-25")
    key("Down")
    capture(label, "13-down-after-wheel")
    key("qwen")
    capture(label, "14-search-qwen")
    repeat("Down", 30)
    capture(label, "15-search-down-30")
    clear(4)
    capture(label, "16-search-cleared")
    key("zzxxqqvv")
    capture(label, "17-search-no-match")
    clear(8)
    capture(label, "18-no-match-cleared")
    key("Home")
    repeat("Down", 40)
    key("C-f")
    capture(label, "19-favourite-added")
    close_dialog()
    open_dialog()
    capture(label, "20-reopened-with-new-favourite")
    repeat("Down", 30)
    key("Enter")
    capture(label, "21-model-chosen")
    key("Escape")
    settled()
    open_dialog()
    capture(label, "22-reopened-with-new-current")
    stop()


def list_rows(text):
    lines = text.splitlines()
    foot = next((index for index, line in enumerate(lines) if shown(line)), 0)
    return sum(1 for line in lines[max(0, foot - 16):foot - 1] if line[34:86].strip())


RECENT = ["opencode-go/subq-savant-1.4-free", "kilo/z-ai/glm-5.3:free", "opencode-go/deepseek-v4.1-flash", "opencode/deepseek-v4.1-flash-free", "opencode-go/iceman-contributor-free", "opencode/glm-5.3-flash-free", "openrouter/minimax/minimax-m3.1-flash:free", "opencode/muse-spark-1.3-contributor-free"]


def gaps(text, headings):
    lines = text.splitlines()
    foot = next((index for index, line in enumerate(lines) if shown(line)), 0)
    rows = [line[34:86].strip() for line in lines[max(0, foot - 16):foot - 2]]
    blank = [index for index, row in enumerate(rows) if not row]
    wrong = [index for index in blank if index + 1 < len(rows) and rows[index + 1] not in headings]
    return len(blank), len(wrong), len(rows) - 1 in blank


def watch_gaps(label, headings):
    start(label)
    time.sleep(20)
    open_dialog()
    settled()
    folder = OUT / "gaps" / label
    folder.mkdir(parents=True, exist_ok=True)
    moves = {
        "wheel_down": lambda: key("-l", "\x1b[<65;60;20M" * 5),
        "wheel_up": lambda: key("-l", "\x1b[<64;60;20M" * 5),
        "page_down": lambda: key("PageDown"),
        "end_home": lambda: key("End" if time.monotonic_ns() // 100000000 % 2 else "Home"),
    }
    for name, move in moves.items():
        total, two, bad, bottom = 0, 0, 0, 0
        for _ in range(100):
            move()
            for _ in range(4):
                text = pane()
                blank, wrong, last = gaps(text, headings)
                total += 1
                two += blank == 2
                bottom += last
                if blank == 2 and two == 1:
                    (folder / f"{name}-two-gaps.txt").write_text(text)
                if wrong:
                    bad += 1
                    (folder / f"{name}-wrong-{bad}.txt").write_text(text)
        print(f"GAPS {label} {name}: screens={total} two_gaps={two} gap_on_last_row={bottom} blank_without_heading={bad}", flush=True)
    stop()


def frames(label):
    boot = start(label)
    time.sleep(20)
    key("/models")
    until(lambda text: "/models" in text, 30)
    time.sleep(0.7)
    folder = OUT / "frames" / label
    folder.mkdir(parents=True, exist_ok=True)
    began = time.monotonic()
    key("Enter")
    kept = []
    while time.monotonic() - began < 0.7:
        text = pane(True)
        kept.append((round((time.monotonic() - began) * 1000), text))
        time.sleep(0.005)
    for moment, text in kept:
        (folder / f"{moment:04d}.ansi").write_text(text)
    opened = next((moment for moment, text in kept if shown(re.sub(r"\x1b\[[0-9;:]*m", "", text))), None)
    print(f"FRAMES {label}: captures={len(kept)} first_frame_with_dialog={opened}", flush=True)
    stop()


def moving(label):
    start(label)
    time.sleep(20)
    open_dialog()
    settled()
    wheel_event = "\x1b[<65;60;20M"
    moves = {
        "wheel": lambda: key("-l", wheel_event * 5),
        "page_down": lambda: key("PageDown"),
        "end_home": lambda: key("End" if time.monotonic_ns() // 100000000 % 2 else "Home"),
    }
    for name, move in moves.items():
        seen = []
        for _ in range(60):
            move()
            for _ in range(4):
                seen.append(list_rows(pane()))
        print(f"MOVING {label} {name}: screens={len(seen)} fewest_rows={min(seen)} most_rows={max(seen)}", flush=True)
        (OUT / f"moving-{label}-{name}.json").write_text(json.dumps(seen))
    stop()


def without_build(text):
    return [line for line in text.splitlines() if "0.0.0-det" not in line]


def compare_screens():
    folder = OUT / "screens"
    report = []
    for file in sorted((folder / "after").glob("*.txt")):
        for kind in (".txt", ".ansi"):
            pair = [(folder / label / file.name).with_suffix(kind) for label in LABELS]
            same = pair[0].exists() and without_build(pair[0].read_text()) == without_build(pair[1].read_text())
            report.append(f"{file.stem}{kind}: {'same' if same else 'DIFFERENT'}")
    print("\n".join(report), flush=True)
    (folder / "compare.log").write_text("\n".join(report))


def summary(rows):
    for nth in ("first", "second"):
        for field in ("open_ms", "open_cpu_ms", "search_ms", "search_cpu_ms"):
            parts = []
            for label in LABELS:
                values = [row[field] for row in rows if row.get("open") == nth and row["label"] == label]
                if values:
                    parts.append(f"{label} n={len(values)} median={statistics.median(values)} range={min(values)}-{max(values)}")
            print(f"SUMMARY {nth} {field}: " + " | ".join(parts), flush=True)


def counts(when):
    found = {label: listed(label) for label in LABELS}
    same = found["before"] == found["after"]
    print(f"MODELS {when}: before={len(found['before'])} after={len(found['after'])} same_list={same}", flush=True)
    return found


for label in LABELS:
    prepare(label)
for attempt in range(3):
    models = counts(f"check {attempt + 1}")
if models["before"] != models["after"] or len(models["before"]) < 500:
    raise SystemExit("the model lists are not usable")
(OUT / "models.txt").write_text("\n".join(models["before"]))
save_preferences(preferences(models["before"]))

if ROUNDS == 0:
    known = set(models["before"])
    recent = [{"providerID": name.split("/", 1)[0], "modelID": name.split("/", 1)[1]} for name in RECENT if name in known]
    headings = {provider["name"] for provider in json.loads((ROOT / "models.json").read_text()).values()} | {"Favorites", "Recent", "Free"}
    print("HEADINGS", sorted(headings), flush=True)
    for label in LABELS:
        watch_gaps(label, headings)
    save_preferences({"recent": recent, "favorite": [], "variant": {}})
    for label in LABELS:
        frames(label)
    raise SystemExit(0)

rows = []
for number in range(1, ROUNDS + 1):
    for label in (LABELS if number % 2 else LABELS[::-1]):
        try:
            found = measure(label, number)
        except (TimeoutError, OSError, ValueError) as error:
            found = [{"label": label, "round": number, "error": str(error)}]
        finally:
            stop()
        rows.extend(found)
        for row in found:
            print(json.dumps(row), flush=True)
(OUT / "results.json").write_text(json.dumps(rows, indent=1))
summary(rows)
counts("after the timing")

for label in LABELS:
    try:
        walk(label)
        moving(label)
    except TimeoutError as error:
        print(f"WALK {label} stopped: {error}", flush=True)
        stop()
compare_screens()
for name in ("01-open", "17-search-no-match", "22-reopened-with-new-current"):
    file = OUT / "screens/after" / f"{name}.txt"
    print(f"=== {name}\n{file.read_text() if file.exists() else 'missing'}", flush=True)
