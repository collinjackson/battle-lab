"""deploy/stream/stream.sh: which page the stream's browser opens, and whose profile outlives a reload (stub programs, no display)."""
import os, re, signal, subprocess, time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "deploy/stream"
CHROME = '''#!/bin/bash
for a in "$@"; do case $a in --user-data-dir=*) P=${a#*=};; --app=*) U=${a#*=};; esac; done
echo "$U $(basename "$P") $([[ -e $P/state ]] && echo resumed || echo new)" >> "$LOG"
mkdir -p "$P"; touch "$P/state"; exec sleep 600
'''


def wait(cond, s=15):
    end = time.time() + s
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_a_page_file_switches_the_browser_and_keeps_its_profile(tmp_path):
    bin_, log = tmp_path / "bin", tmp_path / "log"
    bin_.mkdir(); log.touch(); (tmp_path / "music").mkdir(); (tmp_path / "music/a.flac").touch()
    for name, body in {"google-chrome": CHROME, **{n: "#!/bin/bash\nexec sleep 600\n" for n in ("Xvfb", "pulseaudio", "ffmpeg")}, "pactl": "#!/bin/bash\n", "shuf": "#!/bin/bash\ncat\n"}.items():
        (bin_ / name).write_text(body); (bin_ / name).chmod(0o755)
    sh = tmp_path / "stream.sh"
    text = (SRC / "stream.sh").read_text()
    sh.write_text(re.sub(r"/var/lib/battlelab-stream/", f"{tmp_path}/state/", text).replace("sleep 3\n", "sleep 0.1\n").replace("seq 50", "seq 1"))
    p = subprocess.Popen(["bash", str(sh), "main"], env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "LOG": str(log), "MUSIC_DIR": str(tmp_path / "music"), "OUTPUT": str(tmp_path / "o"), "WARMUP": "0"},
                         start_new_session=True, stderr=subprocess.DEVNULL)
    lines = lambda: log.read_text().splitlines()
    page, arena, chat = tmp_path / "page-main", "https://battlelab.tv/arena?stream=1", "https://battlelab.tv/chat-plays?host=1"

    def reload_(n):
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,command="], capture_output=True, text=True).stdout
        for line in out.splitlines():      # the browser: the sleep whose parent is the loop (a child of stream.sh)
            a = line.split(None, 3)
            if a[2] == str(p.pid) and a[3] == "sleep 600" and a[1] != str(p.pid):
                os.kill(int(a[0]), signal.SIGTERM)
        assert wait(lambda: len(lines()) == n), lines()
    try:
        assert wait(lambda: len(lines()) == 1), lines()
        reload_(2)
        page.write_text(chat + "\n"); reload_(3); reload_(4)
        page.write_text("http://elsewhere.example/\n"); reload_(5)      # not ours: the Arena
        page.unlink(); reload_(6)
        page.write_text(chat); reload_(7)
        assert lines() == [f"{arena} chrome new", f"{arena} chrome new", f"{chat} chrome-kept new", f"{chat} chrome-kept resumed", f"{arena} chrome new", f"{arena} chrome new", f"{chat} chrome-kept resumed"]
    finally:
        os.killpg(p.pid, signal.SIGKILL)


def test_the_watchdog_finds_both_browsers():
    assert '--user-data-dir=$STATE/chrome"' in (SRC / "watchdog.sh").read_text()      # a prefix of chrome-kept too
