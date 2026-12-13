/* OMNIS in-window libretro frontend adapter for software cores.
 * The frame header contains a sequence counter, geometry, pixel format,
 * run state, frame count, aspect ratio and volume, then 4 pad masks (16),
 * analog axes (20) and pointer (36). Pixels start at byte 4096.
 * The writer publishes even sequence numbers after copying complete frames.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

typedef bool (*env_fn)(unsigned, void *);
typedef void (*video_fn)(const void *, unsigned, unsigned, size_t);
typedef int16_t (*input_fn)(unsigned, unsigned, unsigned, unsigned);
typedef size_t (*batch_fn)(const int16_t *, size_t);
typedef void (*sample_fn)(int16_t, int16_t);
typedef void (*poll_fn)(void);
typedef struct {
  unsigned w, h, mw, mh;
  float aspect;
  double fps, rate;
} AV;
static void *core;
static _Atomic unsigned *s;
static env_fn env;
static video_fn video;
static batch_fn batch;
static sample_fn sample;
static unsigned fmt;
static pid_t parent;
static double interval = 1. / 60, deadline;

static void *symbol(const char *name) {
  if (!core) {
    char *path = getenv("OMNIS_CORE"), *fd = getenv("OMNIS_FRAME");
    if (!path || !fd)
      abort();
    parent = getppid();
    s = mmap(NULL, 4096 + 16777216, PROT_READ | PROT_WRITE, MAP_SHARED,
             atoi(fd), 0);
    if (s == MAP_FAILED) {
      perror("OMNIS frame");
      abort();
    }
    core = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!core) {
      fprintf(stderr, "%s\n", dlerror());
      abort();
    }
  }
  void *p = dlsym(core, name);
  if (!p) {
    fprintf(stderr, "%s\n", dlerror());
    abort();
  }
  return p;
}
#define CALL(ret, name, args) ((ret(*) args)symbol("retro_" #name))
#define FORWARD(ret, name, args, vals)                                         \
  ret retro_##name args { return CALL(ret, name, args) vals; }
FORWARD(unsigned, api_version, (void), ())
FORWARD(void, init, (void), ())
FORWARD(void, deinit, (void), ())
FORWARD(void, get_system_info, (void *p), (p))
FORWARD(void, set_controller_port_device, (unsigned p, unsigned d), (p, d))
FORWARD(void, set_input_poll, (poll_fn f), (f))
FORWARD(void, reset, (void), ())
FORWARD(size_t, serialize_size, (void), ())
FORWARD(bool, serialize, (void *d, size_t n), (d, n))
FORWARD(bool, unserialize, (const void *d, size_t n), (d, n))
FORWARD(void, cheat_reset, (void), ())
FORWARD(void, cheat_set, (unsigned a, bool b, const char *c), (a, b, c))
FORWARD(bool, load_game, (const void *g), (g))
FORWARD(bool, load_game_special, (unsigned a, const void *b, size_t c),
        (a, b, c))
FORWARD(void, unload_game, (void), ())
FORWARD(unsigned, get_region, (void), ())
FORWARD(void *, get_memory_data, (unsigned a), (a))
FORWARD(size_t, get_memory_size, (unsigned a), (a))

static void geometry(AV *a) {
  if (a->fps > 5 && a->fps < 250)
    interval = 1. / a->fps;
  s[6] = a->aspect > 0 && a->aspect < 10 ? a->aspect * 10000 : 0;
}
void retro_get_system_av_info(AV *a) {
  CALL(void, get_system_av_info, (AV *))(a);
  geometry(a);
}
static bool environment(unsigned cmd, void *arg) {
  if (cmd == 14)
    return false; /* software only */
  bool result = env(cmd, arg);
  if (result && arg && cmd == 10)
    fmt = *(unsigned *)arg;
  if (result && arg && cmd == 32)
    geometry(arg);
  return result;
}
void retro_set_environment(env_fn f) {
  env = f;
  CALL(void, set_environment, (env_fn))(f ? environment : NULL);
}
static void present(const void *src, unsigned w, unsigned h, size_t pitch) {
  if (src && src != (void *)-1 && w && h && w <= 4096 && h <= 4096) {
    size_t row = w * (fmt == 1 ? 4 : 2);
    if (row * h <= 16777216 && pitch >= row) {
      s[0]++;
      s[1] = w;
      s[2] = h;
      s[3] = fmt;
      unsigned char *dst = (unsigned char *)s + 4096;
      for (unsigned y = 0; y < h; y++)
        memcpy(dst + y * row, (const char *)src + y * pitch, row);
      s[0]++;
    }
  }
  video(src, w, h, pitch);
}
void retro_set_video_refresh(video_fn f) {
  video = f;
  CALL(void, set_video_refresh, (video_fn))(present);
}
static int16_t input(unsigned port, unsigned device, unsigned index,
                     unsigned id) {
  if (port >= 4)
    return 0;
  device &= 255;
  if (device == 1) {
    unsigned mask = s[16 + port];
    return id == 256 ? (int16_t)mask : id < 16 && (mask >> id & 1);
  }
  if (device == 5 && index < 2 && id < 2)
    return s[20 + port * 4 + index * 2 + id];
  if (device == 6 && port == 0 && !index && id <= 2)
    return s[36 + id];
  if (device == 6 && port == 0 && id == 3)
    return s[38];
  return 0;
}
void retro_set_input_state(input_fn f) {
  (void)f;
  CALL(void, set_input_state, (input_fn))(input);
}
static size_t mix(const int16_t *d, size_t n) {
  unsigned level = s[7];
  if (level >= 100)
    return batch(d, n);
  int16_t block[4096];
  size_t i = 0;
  while (i < n) {
    size_t count = n - i > 2048 ? 2048 : n - i;
    for (size_t j = 0; j < count * 2; j++)
      block[j] = d[i * 2 + j] * (int)level / 100;
    size_t done = batch(block, count);
    i += done;
    if (done < count)
      break;
  }
  return i;
}
static void stereo(int16_t l, int16_t r) {
  int level = s[7];
  sample(l * level / 100, r * level / 100);
}
void retro_set_audio_sample_batch(batch_fn f) {
  batch = f;
  CALL(void, set_audio_sample_batch, (batch_fn))(mix);
}
void retro_set_audio_sample(sample_fn f) {
  sample = f;
  CALL(void, set_audio_sample, (sample_fn))(stereo);
}
static double now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return t.tv_sec + t.tv_nsec / 1e9;
}
void retro_run(void) {
  static void (*run)(void);
  if (!run)
    run = CALL(void, run, (void));
  while (s[4] == 1 && getppid() == parent) {
    deadline = 0;
    usleep(4000);
  }
  if (s[4] == 2 || getppid() != parent) {
    env(7, NULL);
    return;
  }
  /* Keep a speed ceiling even when audio is unavailable. Audio sync
     applies backpressure for the device clock. Never build up frame debt. */
  double t = now();
  if (deadline < t - interval * 2 || deadline > t + interval * 2)
    deadline = t;
  if (deadline > t)
    usleep((unsigned)((deadline - t) * 1000000));
  deadline += interval;
  run();
  s[5]++;
}
