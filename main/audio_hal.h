#pragma once

#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define AUDIO_SAMPLE_RATE 16000

esp_err_t audio_hal_init(void);
esp_err_t audio_hal_read_mic(int16_t *dst, size_t sample_count);
esp_err_t audio_hal_play_pcm(const int16_t *pcm, size_t sample_count);
int audio_hal_set_volume(int vol_percent);
int audio_hal_get_volume(void);
bool audio_hal_is_playing(void);

#ifdef __cplusplus
}
#endif
