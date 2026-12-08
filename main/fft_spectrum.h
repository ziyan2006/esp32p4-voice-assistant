#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SPECTRUM_BANDS 16

void fft_spectrum_init(void);
void fft_spectrum_compute(const int16_t *pcm, size_t n_samples, bool is_raw,
                          uint8_t out_bands[SPECTRUM_BANDS], uint8_t *out_level);

#ifdef __cplusplus
}
#endif
