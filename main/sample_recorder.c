#include "sample_recorder.h"

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/base64.h"
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

static const char *TAG = "recorder";

static int16_t *s_raw_buf = NULL;
static int16_t *s_den_buf = NULL;
static atomic_size_t s_raw_pos = 0;
static atomic_size_t s_den_pos = 0;
static atomic_bool s_recording = false;
static atomic_bool s_dump_pending = false;

void sample_recorder_init(void)
{
    size_t bytes = REC_TOTAL_SAMPLES * sizeof(int16_t);
    s_raw_buf = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    s_den_buf = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!s_raw_buf || !s_den_buf) {
        ESP_LOGE(TAG, "Failed to allocate PSRAM sample buffers");
    } else {
        ESP_LOGI(TAG, "PSRAM WAV recorder ready (2x %u bytes = %ds raw + denoised)",
                 (unsigned)bytes, REC_DURATION_SEC);
    }
}

void sample_recorder_start(void)
{
    if (!s_raw_buf || !s_den_buf) {
        return;
    }
    atomic_store(&s_raw_pos, 0);
    atomic_store(&s_den_pos, 0);
    atomic_store(&s_dump_pending, false);
    atomic_store(&s_recording, true);
    ESP_LOGI(TAG, "Recording %ds RAW + AFE_NS audio samples...", REC_DURATION_SEC);
}

bool sample_recorder_is_recording(void)
{
    return atomic_load(&s_recording);
}

int sample_recorder_progress_pct(void)
{
    size_t p = atomic_load(&s_den_pos);
    return (int)((p * 100) / REC_TOTAL_SAMPLES);
}

void sample_recorder_push_raw(const int16_t *pcm, size_t n_samples)
{
    if (!atomic_load(&s_recording) || !s_raw_buf) {
        return;
    }
    size_t pos = atomic_load(&s_raw_pos);
    if (pos >= REC_TOTAL_SAMPLES) {
        return;
    }
    size_t copy_n = (REC_TOTAL_SAMPLES - pos > n_samples) ? n_samples : (REC_TOTAL_SAMPLES - pos);
    memcpy(s_raw_buf + pos, pcm, copy_n * sizeof(int16_t));
    atomic_store(&s_raw_pos, pos + copy_n);
}

void sample_recorder_push_denoised(const int16_t *pcm, size_t n_samples)
{
    if (!atomic_load(&s_recording) || !s_den_buf) {
        return;
    }
    size_t pos = atomic_load(&s_den_pos);
    if (pos >= REC_TOTAL_SAMPLES) {
        return;
    }
    size_t copy_n = (REC_TOTAL_SAMPLES - pos > n_samples) ? n_samples : (REC_TOTAL_SAMPLES - pos);
    memcpy(s_den_buf + pos, pcm, copy_n * sizeof(int16_t));
    pos += copy_n;
    atomic_store(&s_den_pos, pos);

    if (pos >= REC_TOTAL_SAMPLES) {
        atomic_store(&s_recording, false);
        atomic_store(&s_dump_pending, true);
    }
}

static void dump_wav_base64(const char *label, const int16_t *pcm, size_t n_samples)
{
    uint32_t data_bytes = (uint32_t)(n_samples * sizeof(int16_t));
    uint32_t chunk_size = 36 + data_bytes;
    uint32_t sample_rate = 16000;
    uint32_t byte_rate = sample_rate * 2;
    uint16_t block_align = 2;
    uint16_t bits = 16;

    uint8_t hdr[44] = {
        'R','I','F','F',
        (uint8_t)(chunk_size & 0xFF), (uint8_t)((chunk_size >> 8) & 0xFF),
        (uint8_t)((chunk_size >> 16) & 0xFF), (uint8_t)((chunk_size >> 24) & 0xFF),
        'W','A','V','E',
        'f','m','t',' ',
        16, 0, 0, 0,
        1, 0,
        1, 0,
        (uint8_t)(sample_rate & 0xFF), (uint8_t)((sample_rate >> 8) & 0xFF),
        (uint8_t)((sample_rate >> 16) & 0xFF), (uint8_t)((sample_rate >> 24) & 0xFF),
        (uint8_t)(byte_rate & 0xFF), (uint8_t)((byte_rate >> 8) & 0xFF),
        (uint8_t)((byte_rate >> 16) & 0xFF), (uint8_t)((byte_rate >> 24) & 0xFF),
        (uint8_t)(block_align & 0xFF), (uint8_t)(block_align >> 8),
        (uint8_t)(bits & 0xFF), (uint8_t)(bits >> 8),
        'd','a','t','a',
        (uint8_t)(data_bytes & 0xFF), (uint8_t)((data_bytes >> 8) & 0xFF),
        (uint8_t)((data_bytes >> 16) & 0xFF), (uint8_t)((data_bytes >> 24) & 0xFF),
    };

    printf("\n===WAV_BEGIN:%s===\n", label);
    unsigned char b64[128];
    size_t olen = 0;

    /* Encode header + PCM in multiples of 57 bytes (76 Base64 chars per line) */
    uint8_t line_in[57];
    size_t total = 44 + data_bytes;
    const uint8_t *pcm_bytes = (const uint8_t *)pcm;
    size_t idx = 0;
    int line_cnt = 0;
    while (idx < total) {
        size_t chunk = (total - idx > 57) ? 57 : (total - idx);
        for (size_t i = 0; i < chunk; i++) {
            size_t p = idx + i;
            line_in[i] = (p < 44) ? hdr[p] : pcm_bytes[p - 44];
        }
        mbedtls_base64_encode(b64, sizeof(b64), &olen, line_in, chunk);
        b64[olen] = '\0';
        printf("%s\n", (char *)b64);
        idx += chunk;
        if (++line_cnt % 24 == 0) {
            fflush(stdout);
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    }
    printf("===WAV_END:%s===\n", label);
    fflush(stdout);
}

bool sample_recorder_poll_dump(void)
{
    if (!atomic_exchange(&s_dump_pending, false)) {
        return false;
    }
    size_t raw_n = atomic_load(&s_raw_pos);
    size_t den_n = atomic_load(&s_den_pos);
    ESP_LOGI(TAG, "Dumping WAV samples over USB serial (raw=%u, denoised=%u)...",
             (unsigned)raw_n, (unsigned)den_n);
    dump_wav_base64("raw", s_raw_buf, raw_n);
    dump_wav_base64("denoised", s_den_buf, den_n);
    ESP_LOGI(TAG, "WAV dump complete.");
    return true;
}
