"""Feed a D-pad input to the real mGBA core and check Beacon's framebuffer."""

import ctypes as C, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from managed import locate
from omniplay import ROOT

core = C.CDLL(locate("gba")[1])
U = C.c_uint
P = C.c_void_p
S = C.c_size_t


class Info(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", P), ("size", S), ("meta", C.c_char_p)]


callbacks = []


def bind(key, fn, returns, *args):
    cb = C.CFUNCTYPE(returns, *args)(fn)
    callbacks.append(cb)
    getattr(core, "retro_set_" + key)(cb)


frames = []
pressed = False


def video(data, w, h, pitch):
    if data:
        frames.append(C.string_at(data, pitch * h))


def env(cmd, data):
    if cmd == 10:
        return C.cast(data, C.POINTER(C.c_int))[0] == 2
    return False


bind("environment", env, C.c_bool, U, P)
bind("video_refresh", video, None, P, U, U, S)
bind("audio_sample", lambda *a: None, None, C.c_short, C.c_short)
bind("audio_sample_batch", lambda data, n: n, S, P, S)
bind("input_poll", lambda: None, None)
bind(
    "input_state",
    lambda port, device, index, key: int(pressed and key == 7),
    C.c_short,
    U,
    U,
    U,
    U,
)
core.retro_init()
rom = ROOT / "extras/Beacon.gba"
data = C.create_string_buffer(rom.read_bytes())
info = Info(bytes(rom), C.cast(data, P), len(data) - 1, None)
core.retro_load_game.restype = C.c_bool
assert core.retro_load_game(C.byref(info))
for i in range(120):
    core.retro_run()


def player():
    data = frames[-1]
    row = data[len(data) // 160 * 80 : len(data) // 160 * 80 + 480]
    pixels = [
        i for i in range(240) if row[i * 2 : i * 2 + 2] in (b"\xff\xff", b"\xdf\xff")
    ]
    assert len(pixels) == 8, pixels
    return pixels[0]


x = player()
pressed = True
for i in range(10):
    core.retro_run()
assert x == 110 and player() > x, (x, player())
print("PASS: Beacon, real mGBA framebuffer, D-pad right", x, "to", player())
core.retro_unload_game()
core.retro_deinit()
