#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define REC_DURATION_SEC 2
#define REC_TOTAL_SAMPLES (16000 * REC_DURATION_SEC)

void sample_recorder_init(void);
void sample_recorder_start(void);
bool sample_recorder_is_recording(void);
int  sample_recorder_progress_pct(void);
void sample_recorder_push_raw(const int16_t *pcm, size_t n_samples);
void sample_recorder_push_denoised(const int16_t *pcm, size_t n_samples);
bool sample_recorder_poll_dump(void);

#ifdef __cplusplus
}
#endif
