#include <math.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#include "esp_afe_config.h"
#include "esp_afe_sr_iface.h"
#include "esp_afe_sr_models.h"
#include "esp_mn_iface.h"
#include "esp_mn_models.h"
#include "esp_mn_speech_commands.h"
#include "esp_nsn_models.h"
#include "esp_vadn_models.h"
#include "model_path.h"

#include "audio_hal.h"
#include "fft_spectrum.h"
#include "oled_ui.h"
#include "sample_recorder.h"
#include "voice_prompts.h"

static const char *TAG = "p4_voice";

/* Voice Command IDs (start from 1 per ESP-SR convention) */
enum {
    CMD_WAKE_UESTC = 1,  /* 电子科大 (4-syllable wake word) */
    CMD_OPEN_SPECTRUM,   /* 打开频谱 / 频谱模式 */
    CMD_START_TIMER,     /* 开始计时 */
    CMD_PAUSE_TIMER,     /* 暂停计时 */
    CMD_VOL_UP,          /* 调大音量 / 大声一点 */
    CMD_VOL_DOWN,        /* 调小音量 / 小声一点 */
    CMD_GO_HOME,         /* 返回主页 */
    CMD_RECORD_SAMPLE,   /* 录制样本 / 开始录音 */
    CMD_NS_ON,           /* 开启降噪 (仅频谱模式) */
    CMD_NS_OFF,          /* 关闭降噪 (仅频谱模式) */
    CMD_RESUME_TIMER,    /* 继续 / 开始 (仅计时模式短词，防误触) */
    CMD_SWITCH_THEME,    /* 切换主题 (赛博仪表 B <-> 流体球 C) */
};

typedef struct {
    int id;
    const char *cn_name;
    const char *en_toast;
} voice_cmd_info_t;

static const voice_cmd_info_t s_cmd_info[] = {
    { CMD_WAKE_UESTC,    "电子科大(唤醒)", "WAKE: UESTC!" },
    { CMD_OPEN_SPECTRUM, "打开频谱",       "MODE: SPECTRUM" },
    { CMD_START_TIMER,   "开始计时",       "TIMER: START" },
    { CMD_PAUSE_TIMER,   "暂停计时",       "TIMER: PAUSE" },
    { CMD_VOL_UP,        "调大音量",       "VOLUME UP" },
    { CMD_VOL_DOWN,      "调小音量",       "VOLUME DOWN" },
    { CMD_GO_HOME,       "返回主页",       "MODE: HOME" },
    { CMD_RECORD_SAMPLE, "录制样本",       "REC 2s WAV..." },
    { CMD_NS_ON,         "开启降噪",       "SPECTRUM: NS ON" },
    { CMD_NS_OFF,        "关闭降噪",       "SPECTRUM: RAW" },
    { CMD_RESUME_TIMER,  "继续计时",       "TIMER: RESUME" },
    { CMD_SWITCH_THEME,  "切换主题",       "THEME SWITCH" },
};

/* Multiple phonetic aliases per command_id (covers in/ing, l/n accents + natural synonyms) */
typedef struct {
    int id;
    const char *pinyin;
} voice_phrase_t;

static const voice_phrase_t s_phrases[] = {
    /* 1: 电子科大 (唤醒词) */
    { CMD_WAKE_UESTC,    "dian zi ke da" },

    /* 2: 打开频谱 (含前后鼻音容错 pin/ping + 备选词) */
    { CMD_OPEN_SPECTRUM, "da kai pin pu" },
    { CMD_OPEN_SPECTRUM, "da kai ping pu" },
    { CMD_OPEN_SPECTRUM, "pin pu mo shi" },
    { CMD_OPEN_SPECTRUM, "ping pu mo shi" },
    { CMD_OPEN_SPECTRUM, "da kai sheng pu" },

    /* 3: 开始计时 / 继续计时 */
    { CMD_START_TIMER,   "kai shi ji shi" },
    { CMD_START_TIMER,   "kai shi ji si" },
    { CMD_START_TIMER,   "da kai ji shi" },
    { CMD_START_TIMER,   "ji xu ji shi" },
    { CMD_START_TIMER,   "ji xu ji si" },

    /* 4: 暂停计时 (基于实机 raw_pinyin 诊断，覆盖 zan/zhan/dan 声母与尾音截断；仅计时模式生效防误触) */
    { CMD_PAUSE_TIMER,   "zan ting" },
    { CMD_PAUSE_TIMER,   "zhan ting" },
    { CMD_PAUSE_TIMER,   "dan ting" },
    { CMD_PAUSE_TIMER,   "zan ting ji" },
    { CMD_PAUSE_TIMER,   "zhan ting ji" },
    { CMD_PAUSE_TIMER,   "dan ting ji" },
    { CMD_PAUSE_TIMER,   "zan ting ji shi" },
    { CMD_PAUSE_TIMER,   "zhan ting ji shi" },
    { CMD_PAUSE_TIMER,   "dan ting ji shi" },
    { CMD_PAUSE_TIMER,   "zang ting ji shi" },
    { CMD_PAUSE_TIMER,   "zan ting ji si" },
    { CMD_PAUSE_TIMER,   "zhan ting ji si" },
    { CMD_PAUSE_TIMER,   "zhan ping" },
    { CMD_PAUSE_TIMER,   "zan ting yi xia" },
    { CMD_PAUSE_TIMER,   "ting zhi ji shi" },
    { CMD_PAUSE_TIMER,   "ting zi ji shi" },
    { CMD_PAUSE_TIMER,   "ting zhi ji si" },
    { CMD_PAUSE_TIMER,   "jie shu ji shi" },
    { CMD_PAUSE_TIMER,   "guan bi ji shi" },

    /* 5: 调大音量 (含 yin/ying, l/n, tiao/diao 容错 + 口语同义词) */
    { CMD_VOL_UP,        "tiao da yin liang" },
    { CMD_VOL_UP,        "tiao da ying liang" },
    { CMD_VOL_UP,        "tiao da yin niang" },
    { CMD_VOL_UP,        "diao da yin liang" },
    { CMD_VOL_UP,        "zeng da yin liang" },
    { CMD_VOL_UP,        "zeng da ying liang" },
    { CMD_VOL_UP,        "da sheng yi dian" },
    { CMD_VOL_UP,        "sheng yin da dian" },

    /* 6: 调小音量 (含 yin/ying, l/n, tiao/diao 容错 + 口语同义词) */
    { CMD_VOL_DOWN,      "tiao xiao yin liang" },
    { CMD_VOL_DOWN,      "tiao xiao ying liang" },
    { CMD_VOL_DOWN,      "tiao xiao yin niang" },
    { CMD_VOL_DOWN,      "diao xiao yin liang" },
    { CMD_VOL_DOWN,      "jian xiao yin liang" },
    { CMD_VOL_DOWN,      "jian xiao ying liang" },
    { CMD_VOL_DOWN,      "xiao sheng yi dian" },
    { CMD_VOL_DOWN,      "sheng yin xiao dian" },

    /* 7: 返回主页 */
    { CMD_GO_HOME,       "fan hui zhu ye" },
    { CMD_GO_HOME,       "hui dao zhu ye" },

    /* 8: 录制样本 */
    { CMD_RECORD_SAMPLE, "lu zhi yang ben" },
    { CMD_RECORD_SAMPLE, "kai shi lu yin" },

    /* 9: 开启降噪 (频谱模式下切换为 AFE NSNet2 降噪后频谱，含平翘舌容错) */
    { CMD_NS_ON,         "kai qi jiang zao" },
    { CMD_NS_ON,         "kai qi jiang zhao" },
    { CMD_NS_ON,         "da kai jiang zao" },
    { CMD_NS_ON,         "da kai jiang zhao" },

    /* 10: 关闭降噪 (频谱模式下切换为 RAW 原始麦频谱，不影响 MultiNet 听指令) */
    { CMD_NS_OFF,        "guan bi jiang zao" },
    { CMD_NS_OFF,        "guan bi jiang zhao" },
    { CMD_NS_OFF,        "guan diao jiang zao" },
    { CMD_NS_OFF,        "guan diao jiang zhao" },

    /* 11: 继续计时 (仅计时模式生效，支持直接说“继续 / 开始 / 恢复”及尾音截断容错) */
    { CMD_RESUME_TIMER,  "ji xu" },
    { CMD_RESUME_TIMER,  "ji qu" },
    { CMD_RESUME_TIMER,  "ji shu" },
    { CMD_RESUME_TIMER,  "ji xu ji" },
    { CMD_RESUME_TIMER,  "ji qu ji" },
    { CMD_RESUME_TIMER,  "kai shi" },
    { CMD_RESUME_TIMER,  "kai si" },
    { CMD_RESUME_TIMER,  "hui fu" },
    { CMD_RESUME_TIMER,  "hui fu ji shi" },

    /* 12: 切换主题 (赛博声学仪表 B <-> 极简 AI 流体球 C) */
    { CMD_SWITCH_THEME,  "qie huan zhu ti" },
    { CMD_SWITCH_THEME,  "qie huan zu ti" },
    { CMD_SWITCH_THEME,  "geng huan zhu ti" },
    { CMD_SWITCH_THEME,  "huan ge zhu ti" },
    { CMD_SWITCH_THEME,  "qie huan feng ge" },
    { CMD_SWITCH_THEME,  "huan yi ge zhu ti" },
};

#define AWAKE_WINDOW_MS (15000)
#define DEFAULT_TIMER_S (60)

static const esp_afe_sr_iface_t *s_afe_handle = NULL;
static esp_afe_sr_data_t *s_afe_data = NULL;
static esp_mn_iface_t *s_multinet = NULL;
static model_iface_data_t *s_mn_data = NULL;

static SemaphoreHandle_t s_state_mutex = NULL;
static ui_state_t s_ui = {
    .mode = UI_MODE_HOME,
    .theme = UI_THEME_CYBER, /* 默认方案 B: 赛博声学仪表，说“切换主题”切至方案 C 流体球 */
    .awake = false,
    .awake_remain_s = 0,
    .vad_active = false,
    .spectrum_ns_on = true,
    .volume = 72,
    .timer_remain_s = DEFAULT_TIMER_S,
    .timer_total_s = DEFAULT_TIMER_S,
    .timer_running = false,
};
static int64_t s_awake_until_ms = 0;
static atomic_bool s_ascii_spectrum = false;
static atomic_bool s_spectrum_ns_on = true;

/* Latest raw mic frame (pre-NSNet2) used ONLY for OLED/serial spectrum when NS display is OFF */
#define RAW_SPEC_MAX_SAMPLES 512
static portMUX_TYPE s_raw_mux = portMUX_INITIALIZER_UNLOCKED;
static int16_t s_latest_raw_pcm[RAW_SPEC_MAX_SAMPLES];
static size_t s_latest_raw_len = 0;

static void set_toast_locked(const char *msg, int duration_ms)
{
    snprintf(s_ui.toast, sizeof(s_ui.toast), "%s", msg);
    s_ui.toast_until_ms = (esp_timer_get_time() / 1000) + duration_ms;
}

static void handle_command(int cmd_id, float prob, const char *matched_str, bool from_console)
{
    int64_t now_ms = esp_timer_get_time() / 1000;
    const char *cn = "未知";
    const char *toast = "CMD";
    for (size_t i = 0; i < sizeof(s_cmd_info) / sizeof(s_cmd_info[0]); i++) {
        if (s_cmd_info[i].id == cmd_id) {
            cn = s_cmd_info[i].cn_name;
            toast = s_cmd_info[i].en_toast;
            break;
        }
    }

    xSemaphoreTake(s_state_mutex, portMAX_DELAY);
    bool in_spectrum = (s_ui.mode == UI_MODE_SPECTRUM);
    bool in_timer = (s_ui.mode == UI_MODE_TIMER);
    bool is_ns_toggle = (cmd_id == CMD_NS_ON || cmd_id == CMD_NS_OFF);
    bool is_timer_only = (cmd_id == CMD_PAUSE_TIMER || cmd_id == CMD_RESUME_TIMER);
    bool is_timer_ctrl = (is_timer_only || cmd_id == CMD_START_TIMER);

    /* 开启降噪 / 关闭降噪 仅在频谱模式下生效 */
    if (is_ns_toggle && !in_spectrum && !from_console) {
        xSemaphoreGive(s_state_mutex);
        ESP_LOGI(TAG, "[非频谱模式忽略] 识别到 [%s] (%s, prob=%.2f)，请先说“打开频谱”",
                 cn, matched_str ? matched_str : "", prob);
        return;
    }

    /* 暂停/继续短词 仅在计时模式下生效（避免其它页面误触） */
    if (is_timer_only && !in_timer && !from_console) {
        xSemaphoreGive(s_state_mutex);
        ESP_LOGI(TAG, "[非计时模式忽略] 识别到 [%s] (%s, prob=%.2f)",
                 cn, matched_str ? matched_str : "", prob);
        return;
    }

    /* 在频谱模式/计时模式下，页面内专属控制、切换主题与返回主页可直接说，无需因 15s 超时重复唤醒 */
    bool page_direct = (in_spectrum && (is_ns_toggle || cmd_id == CMD_GO_HOME || cmd_id == CMD_SWITCH_THEME)) ||
                       (in_timer && (is_timer_ctrl || cmd_id == CMD_GO_HOME || cmd_id == CMD_SWITCH_THEME));
    bool is_awake = (now_ms < s_awake_until_ms) || from_console || page_direct;

    if (cmd_id != CMD_WAKE_UESTC && !is_awake) {
        xSemaphoreGive(s_state_mutex);
        ESP_LOGI(TAG, "[待机忽略] 识别到 [%s] (%s, prob=%.2f)，请先说“电子科大”唤醒",
                 cn, matched_str ? matched_str : "", prob);
        return;
    }

    /* Refresh awake window on any valid interaction */
    s_awake_until_ms = now_ms + AWAKE_WINDOW_MS;
    s_ui.awake = true;
    s_ui.awake_remain_s = AWAKE_WINDOW_MS / 1000;

    ESP_LOGI(TAG, ">>> 执行指令 [%d] %s (matched=\"%s\", prob=%.2f)%s",
             cmd_id, cn, matched_str ? matched_str : "", prob,
             from_console ? " [串口触发]" : "");

    voice_prompt_id_t prompt = PROMPT_COUNT;
    bool trigger_rec = false;

    switch (cmd_id) {
    case CMD_WAKE_UESTC:
        set_toast_locked(toast, 2200);
        prompt = PROMPT_WAKE;
        break;

    case CMD_OPEN_SPECTRUM:
        s_ui.mode = UI_MODE_SPECTRUM;
        set_toast_locked(toast, 2000);
        prompt = PROMPT_SPECTRUM;
        break;

    case CMD_START_TIMER:
    case CMD_RESUME_TIMER:
        if (s_ui.timer_remain_s <= 0) {
            s_ui.timer_remain_s = s_ui.timer_total_s;
        }
        s_ui.timer_running = true;
        s_ui.mode = UI_MODE_TIMER;
        set_toast_locked(toast, 2000);
        prompt = PROMPT_TIMER_START;
        break;

    case CMD_PAUSE_TIMER:
        s_ui.timer_running = false;
        s_ui.mode = UI_MODE_TIMER;
        set_toast_locked(toast, 2000);
        prompt = PROMPT_TIMER_PAUSE;
        break;

    case CMD_VOL_UP: {
        int v = audio_hal_set_volume(audio_hal_get_volume() + 10);
        s_ui.volume = v;
        char buf[24];
        snprintf(buf, sizeof(buf), "VOLUME: %d%%", v);
        set_toast_locked(buf, 2000);
        prompt = PROMPT_VOL_UP;
        break;
    }

    case CMD_VOL_DOWN: {
        int v = audio_hal_set_volume(audio_hal_get_volume() - 10);
        s_ui.volume = v;
        char buf[24];
        snprintf(buf, sizeof(buf), "VOLUME: %d%%", v);
        set_toast_locked(buf, 2000);
        prompt = PROMPT_VOL_DOWN;
        break;
    }

    case CMD_GO_HOME:
        s_ui.mode = UI_MODE_HOME;
        set_toast_locked(toast, 2000);
        prompt = PROMPT_HOME;
        break;

    case CMD_RECORD_SAMPLE:
        s_ui.mode = UI_MODE_RECORDING;
        s_ui.rec_percent = 0;
        set_toast_locked(toast, 2500);
        trigger_rec = true;
        break;

    case CMD_NS_ON:
        atomic_store(&s_spectrum_ns_on, true);
        s_ui.spectrum_ns_on = true;
        s_ui.mode = UI_MODE_SPECTRUM;
        set_toast_locked(toast, 2000);
        prompt = PROMPT_NS_ON;
        break;

    case CMD_NS_OFF:
        atomic_store(&s_spectrum_ns_on, false);
        s_ui.spectrum_ns_on = false;
        s_ui.mode = UI_MODE_SPECTRUM;
        set_toast_locked(toast, 2000);
        prompt = PROMPT_NS_OFF;
        break;

    case CMD_SWITCH_THEME:
        s_ui.theme = (s_ui.theme == UI_THEME_CYBER) ? UI_THEME_ORB : UI_THEME_CYBER;
        if (s_ui.theme == UI_THEME_CYBER) {
            set_toast_locked("THEME: CYBER", 2000);
            prompt = PROMPT_THEME_B;
        } else {
            set_toast_locked("THEME: AI ORB", 2000);
            prompt = PROMPT_THEME_C;
        }
        break;

    default:
        break;
    }

    xSemaphoreGive(s_state_mutex);

    if (trigger_rec) {
        voice_prompts_play_sync(PROMPT_REC_START);
        sample_recorder_start();
    } else if (prompt < PROMPT_COUNT) {
        voice_prompts_play_async(prompt);
    }
}

static void audio_feed_task(void *arg)
{
    (void)arg;
    int chunk = s_afe_handle->get_feed_chunksize(s_afe_data);
    int ch = s_afe_handle->get_feed_channel_num(s_afe_data);
    ESP_LOGI(TAG, "audio_feed_task started: chunk=%d samples, ch=%d", chunk, ch);

    int16_t *pcm = heap_caps_malloc((size_t)(chunk * ch) * sizeof(int16_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    int16_t *zeros = heap_caps_calloc((size_t)(chunk * ch), sizeof(int16_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    assert(pcm && zeros);

    while (1) {
        if (audio_hal_read_mic(pcm, (size_t)chunk) == ESP_OK) {
            size_t copy_n = ((size_t)chunk <= RAW_SPEC_MAX_SAMPLES) ? (size_t)chunk : RAW_SPEC_MAX_SAMPLES;
            if (audio_hal_is_playing()) {
                portENTER_CRITICAL(&s_raw_mux);
                memset(s_latest_raw_pcm, 0, copy_n * sizeof(int16_t));
                s_latest_raw_len = copy_n;
                portEXIT_CRITICAL(&s_raw_mux);
                s_afe_handle->feed(s_afe_data, zeros);
            } else {
                portENTER_CRITICAL(&s_raw_mux);
                memcpy(s_latest_raw_pcm, pcm, copy_n * sizeof(int16_t));
                s_latest_raw_len = copy_n;
                portEXIT_CRITICAL(&s_raw_mux);
                sample_recorder_push_raw(pcm, (size_t)chunk);
                s_afe_handle->feed(s_afe_data, pcm);
            }
        } else {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    }
}

static bool feed_samples_to_multinet(const int16_t *samples, size_t n_samp,
                                     int16_t *mn_buf, int mn_chunk, int *mn_fill)
{
    size_t offset = 0;
    while (offset < n_samp) {
        size_t need = (size_t)(mn_chunk - *mn_fill);
        size_t avail = n_samp - offset;
        size_t take = (avail < need) ? avail : need;
        memcpy(mn_buf + *mn_fill, samples + offset, take * sizeof(int16_t));
        *mn_fill += (int)take;
        offset += take;

        if (*mn_fill == mn_chunk) {
            esp_mn_state_t mn_state = s_multinet->detect(s_mn_data, mn_buf);
            *mn_fill = 0;

            if (mn_state == ESP_MN_STATE_DETECTED) {
                esp_mn_results_t *mn_res = s_multinet->get_results(s_mn_data);
                if (mn_res && mn_res->num > 0) {
                    int cmd_id = mn_res->command_id[0];
                    float prob = mn_res->prob[0];
                    char matched[64];
                    snprintf(matched, sizeof(matched), "%.63s", mn_res->string);
                    s_multinet->clean(s_mn_data);
                    handle_command(cmd_id, prob, matched, false);
                    return true;
                }
            } else if (mn_state == ESP_MN_STATE_TIMEOUT) {
                s_multinet->clean(s_mn_data);
                return true;
            }
        }
    }
    return false;
}

static void sr_detect_task(void *arg)
{
    (void)arg;
    int afe_chunk = s_afe_handle->get_fetch_chunksize(s_afe_data);
    int mn_chunk = s_multinet->get_samp_chunksize(s_mn_data);
    ESP_LOGI(TAG, "sr_detect_task started (VAD-gated): afe_fetch=%d, multinet_chunk=%d", afe_chunk, mn_chunk);

    int16_t *mn_buf = heap_caps_malloc((size_t)mn_chunk * sizeof(int16_t), MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    assert(mn_buf);
    int mn_fill = 0;

    uint8_t bands[SPECTRUM_BANDS];
    uint8_t level = 0;
    uint32_t frame_cnt = 0;

    /* VAD-gated speech segmentation: prevents MultiNet 5.8s timeout chopping utterances */
    bool mn_active = false;
    int silence_tail_frames = 0;
    const int MAX_SILENCE_TAIL_FRAMES = 25; /* ~800ms flush tail so CTC finishes decoding cleanly */

    while (1) {
        afe_fetch_result_t *res = s_afe_handle->fetch(s_afe_data);
        if (!res || res->ret_value == ESP_FAIL) {
            continue;
        }

        size_t n_samp = (size_t)res->data_size / sizeof(int16_t);
        bool vad = (res->vad_state == VAD_SPEECH);

        sample_recorder_push_denoised(res->data, n_samp);

        /* Spectrum + live oscilloscope waveform follow spectrum_ns_on; MultiNet7 ALWAYS uses AFE res->data */
        bool spec_ns = atomic_load(&s_spectrum_ns_on);
        const int16_t *vis_pcm = res->data;
        size_t vis_n = n_samp;
        static int16_t raw_snap[RAW_SPEC_MAX_SAMPLES];
        if (spec_ns) {
            fft_spectrum_compute(res->data, n_samp, false, bands, &level);
        } else {
            size_t raw_n = 0;
            portENTER_CRITICAL(&s_raw_mux);
            raw_n = s_latest_raw_len;
            if (raw_n > 0) {
                memcpy(raw_snap, s_latest_raw_pcm, raw_n * sizeof(int16_t));
            }
            portEXIT_CRITICAL(&s_raw_mux);
            if (raw_n > 0) {
                vis_pcm = raw_snap;
                vis_n = raw_n;
                fft_spectrum_compute(raw_snap, raw_n, true, bands, &level);
            } else {
                fft_spectrum_compute(res->data, n_samp, false, bands, &level);
            }
        }

        int8_t wave_pts[UI_WAVE_POINTS];
        float gain = spec_ns ? 1.8f : 3.5f;
        for (int i = 0; i < UI_WAVE_POINTS; i++) {
            size_t idx = (vis_n > 0) ? ((size_t)i * vis_n) / UI_WAVE_POINTS : 0;
            float v = ((float)vis_pcm[idx] / 32768.0f) * 100.0f * gain;
            if (v > 100.0f) v = 100.0f;
            if (v < -100.0f) v = -100.0f;
            wave_pts[i] = (int8_t)v;
        }

        xSemaphoreTake(s_state_mutex, portMAX_DELAY);
        s_ui.vad_active = vad;
        s_ui.mic_level = level;
        memcpy(s_ui.bands, bands, sizeof(bands));
        memcpy(s_ui.wave_pts, wave_pts, sizeof(wave_pts));
        if (sample_recorder_is_recording()) {
            s_ui.rec_percent = sample_recorder_progress_pct();
        }
        xSemaphoreGive(s_state_mutex);

        if (atomic_load(&s_ascii_spectrum) && (++frame_cnt % 6 == 0)) {
            char line[104];
            int pos = snprintf(line, sizeof(line), "[SPEC %-3s %s LV:%3u] ",
                               spec_ns ? "NS" : "RAW", vad ? "SPEECH" : "NOISE ", level);
            static const char bars[] = " .:-=+*#%@";
            for (int b = 0; b < SPECTRUM_BANDS; b++) {
                int idx = (bands[b] * 9) / 100;
                if (idx > 9) idx = 9;
                line[pos++] = bars[idx];
                line[pos++] = bars[idx];
                line[pos++] = ' ';
            }
            line[pos] = '\0';
            printf("%s\n", line);
        }

        if (audio_hal_is_playing() || sample_recorder_is_recording()) {
            if (mn_active) {
                s_multinet->clean(s_mn_data);
                mn_active = false;
            }
            mn_fill = 0;
            silence_tail_frames = 0;
            continue;
        }

        if (vad) {
            if (!mn_active) {
                /* Fresh utterance start: clean MultiNet and prepend vad_cache so first syllable isn't clipped */
                s_multinet->clean(s_mn_data);
                mn_fill = 0;
                mn_active = true;
                silence_tail_frames = 0;

                if (res->vad_cache && res->vad_cache_size > 0) {
                    size_t cache_samp = (size_t)res->vad_cache_size / sizeof(int16_t);
                    if (feed_samples_to_multinet(res->vad_cache, cache_samp, mn_buf, mn_chunk, &mn_fill)) {
                        mn_active = false;
                        mn_fill = 0;
                        continue;
                    }
                }
            }
            silence_tail_frames = 0;
            if (feed_samples_to_multinet(res->data, n_samp, mn_buf, mn_chunk, &mn_fill)) {
                mn_active = false;
                mn_fill = 0;
            }
        } else if (mn_active) {
            /* Keep feeding brief trailing silence so MultiNet CTC finishes last syllable */
            if (feed_samples_to_multinet(res->data, n_samp, mn_buf, mn_chunk, &mn_fill)) {
                mn_active = false;
                mn_fill = 0;
                silence_tail_frames = 0;
            } else if (++silence_tail_frames >= MAX_SILENCE_TAIL_FRAMES) {
                /* Log raw decoded pinyin for easy debugging if no command matched */
                esp_mn_results_t *mn_res = s_multinet->get_results(s_mn_data);
                if (mn_res && mn_res->raw_string[0] != '\0') {
                    ESP_LOGI(TAG, "[未匹配语音] raw_pinyin=\"%s\"", mn_res->raw_string);
                }
                s_multinet->clean(s_mn_data);
                mn_active = false;
                mn_fill = 0;
                silence_tail_frames = 0;
            }
        }
    }
}

static void print_help_banner(void)
{
    printf("\n============================================================\n");
    printf("  ESP32-P4 (v1.3) 离线抗噪语音交互终端 (ESP-SR AFE + MultiNet7)\n");
    printf("============================================================\n");
    printf("  [语音唤醒词]  说 \"电子科大\" (唤醒 15 秒)\n");
    printf("  [语音指令表]  (已支持前后鼻音容错与常用口语)\n");
    printf("    1) 电子科大       (唤醒词)\n");
    printf("    2) 打开频谱       (或: 频谱模式 / 打开声谱)\n");
    printf("    3) 开始计时       (或: 打开计时)\n");
    printf("    4) 暂停计时       (或: 停止计时)\n");
    printf("    5) 调大音量       (或: 增大音量 / 大声一点 / 声音大点)\n");
    printf("    6) 调小音量       (或: 减小音量 / 小声一点 / 声音小点)\n");
    printf("    7) 返回主页       (或: 回到主页)\n");
    printf("    8) 录制样本       (或: 开始录音)\n");
    printf("    9) 开启降噪       (频谱模式专属: 切换为 NSNet2 降噪后频谱)\n");
    printf("    0) 关闭降噪       (频谱模式专属: 切换为 RAW 原始麦频谱，不影响听指令)\n");
    printf("    m) 切换主题       (赛博声学仪表 B <-> 极简 AI 流体球 C)\n");
    printf("  [串口快捷调试键]\n");
    printf("    1~9,0 : 模拟对应编号语音指令 (9=开启降噪, 0=关闭降噪)\n");
    printf("    m   : 切换 OLED 主题 (赛博仪表 B <-> AI 流体球 C)\n");
    printf("    r   : 立即录制 2 秒 RAW + AFE 降噪 WAV 并导出 Base64\n");
    printf("    s   : 开启/关闭串口实时 FFT 频谱柱状图\n");
    printf("    i   : 重新扫描 I2C 总线并初始化 OLED\n");
    printf("    t   : 测试扬声器播报\n");
    printf("    h   : 显示本帮助信息\n");
    printf("============================================================\n\n");
}

static void oled_render_task(void *arg)
{
    (void)arg;
    uint32_t frame = 0;
    TickType_t last_wake = xTaskGetTickCount();
    const TickType_t period = pdMS_TO_TICKS(20); /* Locked 50 FPS */

    while (1) {
        if (oled_ui_is_present()) {
            ui_state_t snap;
            xSemaphoreTake(s_state_mutex, portMAX_DELAY);
            snap = s_ui;
            xSemaphoreGive(s_state_mutex);
            oled_ui_render(&snap, frame++);
        }
        vTaskDelayUntil(&last_wake, period);
    }
}

static void ui_and_console_task(void *arg)
{
    (void)arg;
    int64_t last_sec_ms = esp_timer_get_time() / 1000;

    while (1) {
        int64_t now_ms = esp_timer_get_time() / 1000;

        if (sample_recorder_poll_dump()) {
            xSemaphoreTake(s_state_mutex, portMAX_DELAY);
            s_ui.mode = UI_MODE_HOME;
            set_toast_locked("WAV DUMPED!", 2000);
            xSemaphoreGive(s_state_mutex);
            voice_prompts_play_async(PROMPT_REC_DONE);
        }

        bool timer_finished = false;
        if (now_ms - last_sec_ms >= 1000) {
            last_sec_ms += 1000;
            xSemaphoreTake(s_state_mutex, portMAX_DELAY);
            if (now_ms < s_awake_until_ms) {
                s_ui.awake = true;
                s_ui.awake_remain_s = (int)((s_awake_until_ms - now_ms + 999) / 1000);
            } else {
                if (s_ui.awake) {
                    ESP_LOGI(TAG, "唤醒窗口超时，回到待机状态（说“电子科大”再次唤醒）");
                }
                s_ui.awake = false;
                s_ui.awake_remain_s = 0;
            }
            if (s_ui.timer_running && s_ui.timer_remain_s > 0) {
                s_ui.timer_remain_s--;
                if (s_ui.timer_remain_s == 0) {
                    s_ui.timer_running = false;
                    set_toast_locked("TIME IS UP!", 3000);
                    timer_finished = true;
                }
            }
            xSemaphoreGive(s_state_mutex);
        }

        if (timer_finished) {
            ESP_LOGI(TAG, ">>> 专注倒计时结束！");
            voice_prompts_play_async(PROMPT_TIMER_DONE);
        }

        int ch = getchar();
        if (ch != EOF) {
            if (ch >= '1' && ch <= '9') {
                handle_command(ch - '0', 1.0f, "console", true);
            } else if (ch == '0') {
                handle_command(CMD_NS_OFF, 1.0f, "console", true);
            } else if (ch == 'm' || ch == 'M') {
                handle_command(CMD_SWITCH_THEME, 1.0f, "console", true);
            } else if (ch == 'r' || ch == 'R') {
                handle_command(CMD_RECORD_SAMPLE, 1.0f, "console", true);
            } else if (ch == 's' || ch == 'S') {
                bool next = !atomic_load(&s_ascii_spectrum);
                atomic_store(&s_ascii_spectrum, next);
                ESP_LOGI(TAG, "串口实时频谱显示: %s", next ? "开启" : "关闭");
            } else if (ch == 't' || ch == 'T') {
                voice_prompts_play_async(PROMPT_WAKE);
            } else if (ch == 'i' || ch == 'I') {
                oled_ui_init();
            } else if (ch == 'h' || ch == 'H') {
                print_help_banner();
            }
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);

    s_state_mutex = xSemaphoreCreateMutex();
    fft_spectrum_init();
    sample_recorder_init();

    /* 1. Init ES8311 duplex audio (mic + speaker @ 16kHz mono) */
    ESP_ERROR_CHECK(audio_hal_init());
    voice_prompts_init();

    /* 2. Auto-detect I2C OLED (I2C0 GPIO7/8 or I2C1 GPIO20/21) */
    oled_ui_init();

    /* 3. Load ESP-SR models from "model" partition */
    srmodel_list_t *models = esp_srmodel_init("model");
    if (!models) {
        ESP_LOGE(TAG, "Failed to load ESP-SR models from 'model' partition!");
        return;
    }

    /* 4. Configure AFE (Single Mic "M" + NSNet2 Noise Suppression + VADNet1 + AGC) */
    afe_config_t *afe_cfg = afe_config_init("M", models, AFE_TYPE_VC, AFE_MODE_HIGH_PERF);
    afe_cfg->aec_init = false;
    afe_cfg->se_init = false;
    afe_cfg->wakenet_init = false;
    afe_cfg->ns_init = true;
    afe_cfg->afe_ns_mode = AFE_NS_MODE_NET;
    afe_cfg->ns_model_name = esp_srmodel_filter(models, ESP_NSNET_PREFIX, NULL);
    afe_cfg->vad_init = true;
    afe_cfg->vad_mode = VAD_MODE_1;
    afe_cfg->vad_model_name = esp_srmodel_filter(models, ESP_VADN_PREFIX, NULL);
    afe_cfg->vad_min_speech_ms = 128;
    afe_cfg->vad_min_noise_ms = 600;
    afe_cfg->vad_delay_ms = 256; /* Generous pre-speech cache so first syllable is never clipped */
    afe_cfg->agc_init = true;
    afe_cfg->memory_alloc_mode = AFE_MEMORY_ALLOC_MORE_PSRAM;
    afe_cfg->afe_perferred_core = 1;
    afe_cfg->afe_perferred_priority = 5;

    afe_config_t *checked_cfg = afe_config_check(afe_cfg);
    s_afe_handle = esp_afe_handle_from_config(checked_cfg);
    s_afe_data = s_afe_handle->create_from_config(checked_cfg);
    assert(s_afe_data != NULL);
    s_afe_handle->print_pipeline(s_afe_data);
    afe_config_free(checked_cfg);

    /* 5. Configure MultiNet7 Chinese custom wake word + phonetic alias commands */
    char *mn_name = esp_srmodel_filter(models, ESP_MN_PREFIX, ESP_MN_CHINESE);
    if (!mn_name) {
        ESP_LOGE(TAG, "Chinese MultiNet model not found in 'model' partition!");
        return;
    }
    ESP_LOGI(TAG, "Initializing MultiNet: %s", mn_name);
    s_multinet = esp_mn_handle_from_name(mn_name);
    s_mn_data = s_multinet->create(mn_name, 5760);
    assert(s_mn_data != NULL);
    if (s_multinet->switch_loader_mode) {
        s_multinet->switch_loader_mode(s_mn_data, ESP_MN_LOAD_FROM_PSRAM);
    }
    if (s_multinet->set_det_threshold) {
        s_multinet->set_det_threshold(s_mn_data, 0.18f);
    }

    ESP_ERROR_CHECK(esp_mn_commands_alloc(s_multinet, s_mn_data));
    for (size_t i = 0; i < sizeof(s_phrases) / sizeof(s_phrases[0]); i++) {
        ESP_ERROR_CHECK(esp_mn_commands_add(s_phrases[i].id, s_phrases[i].pinyin));
    }
    esp_mn_error_t *err = esp_mn_commands_update();
    if (err && err->num > 0) {
        ESP_LOGW(TAG, "Some MultiNet phrases had errors (%d)", err->num);
    }
    if (s_multinet->print_active_speech_commands) {
        s_multinet->print_active_speech_commands(s_mn_data);
    }

    /* 6. Start worker tasks */
    xTaskCreatePinnedToCore(audio_feed_task, "audio_feed", 4096, NULL, 6, NULL, 0);
    xTaskCreatePinnedToCore(sr_detect_task, "sr_detect", 8192, NULL, 5, NULL, 1);
    xTaskCreatePinnedToCore(oled_render_task, "oled_50fps", 4096, NULL, 4, NULL, 0);
    xTaskCreatePinnedToCore(ui_and_console_task, "ui_console", 4096, NULL, 3, NULL, 0);

    print_help_banner();
    voice_prompts_play_async(PROMPT_BOOT);
}
