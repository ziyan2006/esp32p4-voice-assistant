#include "voice_prompts.h"
#include "audio_hal.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include <stddef.h>
#include <stdint.h>

static const char *TAG = "prompts";

#define DECL_CLIP(name) \
    extern const uint8_t _binary_##name##_pcm_start[]; \
    extern const uint8_t _binary_##name##_pcm_end[]

DECL_CLIP(boot);
DECL_CLIP(wake);
DECL_CLIP(spectrum);
DECL_CLIP(timer_go);
DECL_CLIP(timer_pa);
DECL_CLIP(timer_dn);
DECL_CLIP(vol_up);
DECL_CLIP(vol_down);
DECL_CLIP(home);
DECL_CLIP(rec_go);
DECL_CLIP(rec_done);
DECL_CLIP(ns_on);
DECL_CLIP(ns_off);
DECL_CLIP(theme_b);
DECL_CLIP(theme_c);

typedef struct {
    const uint8_t *start;
    const uint8_t *end;
    const char *label;
} prompt_clip_t;

static const prompt_clip_t s_clips[PROMPT_COUNT] = {
    [PROMPT_BOOT]        = { _binary_boot_pcm_start,     _binary_boot_pcm_end,     "boot" },
    [PROMPT_WAKE]        = { _binary_wake_pcm_start,     _binary_wake_pcm_end,     "wake" },
    [PROMPT_SPECTRUM]    = { _binary_spectrum_pcm_start, _binary_spectrum_pcm_end, "spectrum" },
    [PROMPT_TIMER_START] = { _binary_timer_go_pcm_start, _binary_timer_go_pcm_end, "timer_go" },
    [PROMPT_TIMER_PAUSE] = { _binary_timer_pa_pcm_start, _binary_timer_pa_pcm_end, "timer_pa" },
    [PROMPT_TIMER_DONE]  = { _binary_timer_dn_pcm_start, _binary_timer_dn_pcm_end, "timer_dn" },
    [PROMPT_VOL_UP]      = { _binary_vol_up_pcm_start,   _binary_vol_up_pcm_end,   "vol_up" },
    [PROMPT_VOL_DOWN]    = { _binary_vol_down_pcm_start, _binary_vol_down_pcm_end, "vol_down" },
    [PROMPT_HOME]        = { _binary_home_pcm_start,     _binary_home_pcm_end,     "home" },
    [PROMPT_REC_START]   = { _binary_rec_go_pcm_start,   _binary_rec_go_pcm_end,   "rec_go" },
    [PROMPT_REC_DONE]    = { _binary_rec_done_pcm_start, _binary_rec_done_pcm_end, "rec_done" },
    [PROMPT_NS_ON]       = { _binary_ns_on_pcm_start,    _binary_ns_on_pcm_end,    "ns_on" },
    [PROMPT_NS_OFF]      = { _binary_ns_off_pcm_start,   _binary_ns_off_pcm_end,   "ns_off" },
    [PROMPT_THEME_B]     = { _binary_theme_b_pcm_start,  _binary_theme_b_pcm_end,  "theme_b" },
    [PROMPT_THEME_C]     = { _binary_theme_c_pcm_start,  _binary_theme_c_pcm_end,  "theme_c" },
};

static QueueHandle_t s_prompt_queue = NULL;

void voice_prompts_play_sync(voice_prompt_id_t id)
{
    if (id < 0 || id >= PROMPT_COUNT) {
        return;
    }
    const prompt_clip_t *c = &s_clips[id];
    size_t n_samples = (size_t)(c->end - c->start) / sizeof(int16_t);
    ESP_LOGI(TAG, "Playing prompt [%s] (%u samples)", c->label, (unsigned)n_samples);
    audio_hal_play_pcm((const int16_t *)c->start, n_samples);
}

static void prompt_player_task(void *arg)
{
    (void)arg;
    voice_prompt_id_t id;
    while (1) {
        if (xQueueReceive(s_prompt_queue, &id, portMAX_DELAY) == pdTRUE) {
            voice_prompts_play_sync(id);
        }
    }
}

void voice_prompts_init(void)
{
    s_prompt_queue = xQueueCreate(4, sizeof(voice_prompt_id_t));
    xTaskCreatePinnedToCore(prompt_player_task, "prompt_play", 4096, NULL, 4, NULL, 0);
}

void voice_prompts_play_async(voice_prompt_id_t id)
{
    if (!s_prompt_queue) {
        return;
    }
    xQueueSend(s_prompt_queue, &id, 0);
}
