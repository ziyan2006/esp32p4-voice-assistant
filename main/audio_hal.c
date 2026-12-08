#include "audio_hal.h"

#include "bsp/esp32_p4_function_ev_board.h"
#include "driver/i2s_std.h"
#include "esp_codec_dev.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include <stdatomic.h>

static const char *TAG = "audio_hal";

static esp_codec_dev_handle_t s_spk_dev = NULL;
static esp_codec_dev_handle_t s_mic_dev = NULL;
static SemaphoreHandle_t s_play_mutex = NULL;
static atomic_bool s_is_playing = false;
static int s_volume = 72;

esp_err_t audio_hal_init(void)
{
    ESP_ERROR_CHECK(bsp_i2c_init());

    i2s_std_config_t i2s_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIP_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = {
            .mclk = BSP_I2S_MCLK,
            .bclk = BSP_I2S_SCLK,
            .ws = BSP_I2S_LCLK,
            .dout = BSP_I2S_DOUT,
            .din = BSP_I2S_DSIN,
            .invert_flags = {
                .mclk_inv = false,
                .bclk_inv = false,
                .ws_inv = false,
            },
        },
    };

    ESP_ERROR_CHECK(bsp_audio_init(&i2s_cfg));

    s_spk_dev = bsp_audio_codec_speaker_init();
    s_mic_dev = bsp_audio_codec_microphone_init();
    if (!s_spk_dev || !s_mic_dev) {
        ESP_LOGE(TAG, "Failed to initialize ES8311 codec handles");
        return ESP_FAIL;
    }

    esp_codec_dev_sample_info_t fs = {
        .bits_per_sample = 16,
        .channel = 1,
        .channel_mask = 0,
        .sample_rate = AUDIO_SAMPLE_RATE,
        .mclk_multiple = 0,
    };

    /* Open speaker first, then mic (mic init uses WORK_MODE_BOTH on ES8311) */
    ESP_ERROR_CHECK(esp_codec_dev_open(s_spk_dev, &fs));
    ESP_ERROR_CHECK(esp_codec_dev_open(s_mic_dev, &fs));

    ESP_ERROR_CHECK(esp_codec_dev_set_out_vol(s_spk_dev, s_volume));
    ESP_ERROR_CHECK(esp_codec_dev_set_in_gain(s_mic_dev, 30.0f));

    s_play_mutex = xSemaphoreCreateMutex();
    ESP_LOGI(TAG, "ES8311 duplex audio ready (%d Hz, 16-bit mono, vol=%d%%, mic_gain=30dB)",
             AUDIO_SAMPLE_RATE, s_volume);
    return ESP_OK;
}

esp_err_t audio_hal_read_mic(int16_t *dst, size_t sample_count)
{
    if (!s_mic_dev || !dst) {
        return ESP_ERR_INVALID_STATE;
    }
    int ret = esp_codec_dev_read(s_mic_dev, dst, (int)(sample_count * sizeof(int16_t)));
    return (ret == ESP_CODEC_DEV_OK) ? ESP_OK : ESP_FAIL;
}

esp_err_t audio_hal_play_pcm(const int16_t *pcm, size_t sample_count)
{
    if (!s_spk_dev || !pcm || sample_count == 0) {
        return ESP_ERR_INVALID_ARG;
    }
    if (xSemaphoreTake(s_play_mutex, pdMS_TO_TICKS(5000)) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }

    atomic_store(&s_is_playing, true);
    /* Write in 512-sample (32ms) chunks so tasks stay responsive */
    const size_t chunk = 512;
    size_t offset = 0;
    while (offset < sample_count) {
        size_t n = (sample_count - offset > chunk) ? chunk : (sample_count - offset);
        esp_codec_dev_write(s_spk_dev, (void *)(pcm + offset), (int)(n * sizeof(int16_t)));
        offset += n;
    }
    /* Brief acoustic tail guard so speaker echo does not self-trigger ASR */
    vTaskDelay(pdMS_TO_TICKS(180));
    atomic_store(&s_is_playing, false);

    xSemaphoreGive(s_play_mutex);
    return ESP_OK;
}

int audio_hal_set_volume(int vol_percent)
{
    if (vol_percent < 20) {
        vol_percent = 20;
    }
    if (vol_percent > 95) {
        vol_percent = 95;
    }
    s_volume = vol_percent;
    if (s_spk_dev) {
        esp_codec_dev_set_out_vol(s_spk_dev, s_volume);
    }
    return s_volume;
}

int audio_hal_get_volume(void)
{
    return s_volume;
}

bool audio_hal_is_playing(void)
{
    return atomic_load(&s_is_playing);
}
