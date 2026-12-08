#pragma once

#include "fft_spectrum.h"
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    UI_MODE_HOME = 0,
    UI_MODE_SPECTRUM,
    UI_MODE_TIMER,
    UI_MODE_RECORDING,
} ui_mode_t;

typedef enum {
    UI_THEME_CYBER = 0, /* 方案 B: 赛博声学仪表 · 极客示波器 */
    UI_THEME_ORB   = 1, /* 方案 C: 极简流体球 · AI 点阵内核 */
    UI_THEME_COUNT
} ui_theme_t;

#define UI_WAVE_POINTS 64

typedef struct {
    ui_mode_t mode;
    ui_theme_t theme;
    bool awake;
    int awake_remain_s;
    bool vad_active;
    bool spectrum_ns_on;
    int volume;
    uint8_t mic_level;
    uint8_t bands[SPECTRUM_BANDS];
    int8_t wave_pts[UI_WAVE_POINTS]; /* Live downsampled waveform (-100..+100) */
    int timer_remain_s;
    int timer_total_s;
    bool timer_running;
    int rec_percent;
    char toast[24];
    int64_t toast_until_ms;
} ui_state_t;

bool oled_ui_init(void);
bool oled_ui_is_present(void);
void oled_ui_render(const ui_state_t *st, uint32_t frame_tick);

#ifdef __cplusplus
}
#endif
