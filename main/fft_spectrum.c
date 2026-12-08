#include "fft_spectrum.h"
#include <math.h>
#include <string.h>

#define FFT_N 256
#define PI_F  3.14159265358979323846f

static float s_window[FFT_N];
static float s_smooth[SPECTRUM_BANDS];

void fft_spectrum_init(void)
{
    for (int i = 0; i < FFT_N; i++) {
        s_window[i] = 0.5f * (1.0f - cosf(2.0f * PI_F * i / (FFT_N - 1)));
    }
    memset(s_smooth, 0, sizeof(s_smooth));
}

static void fft_radix2(float *re, float *im, int n)
{
    int j = 0;
    for (int i = 1; i < n; i++) {
        int bit = n >> 1;
        while (j & bit) {
            j ^= bit;
            bit >>= 1;
        }
        j ^= bit;
        if (i < j) {
            float tr = re[i]; re[i] = re[j]; re[j] = tr;
            float ti = im[i]; im[i] = im[j]; im[j] = ti;
        }
    }

    for (int len = 2; len <= n; len <<= 1) {
        float ang = -2.0f * PI_F / (float)len;
        float wlen_r = cosf(ang);
        float wlen_i = sinf(ang);
        for (int i = 0; i < n; i += len) {
            float wr = 1.0f, wi = 0.0f;
            int half = len >> 1;
            for (int k = 0; k < half; k++) {
                float ur = re[i + k];
                float ui = im[i + k];
                float vr = re[i + k + half] * wr - im[i + k + half] * wi;
                float vi = re[i + k + half] * wi + im[i + k + half] * wr;
                re[i + k] = ur + vr;
                im[i + k] = ui + vi;
                re[i + k + half] = ur - vr;
                im[i + k + half] = ui - vi;
                float nwr = wr * wlen_r - wi * wlen_i;
                wi = wr * wlen_i + wi * wlen_r;
                wr = nwr;
            }
        }
    }
}

void fft_spectrum_compute(const int16_t *pcm, size_t n_samples, bool is_raw,
                          uint8_t out_bands[SPECTRUM_BANDS], uint8_t *out_level)
{
    static float re[FFT_N];
    static float im[FFT_N];

    size_t use_n = (n_samples >= FFT_N) ? FFT_N : n_samples;
    double sum_sq = 0.0;
    for (int i = 0; i < FFT_N; i++) {
        float x = (i < (int)use_n) ? ((float)pcm[i] / 32768.0f) : 0.0f;
        sum_sq += (double)x * (double)x;
        re[i] = x * s_window[i];
        im[i] = 0.0f;
    }

    if (out_level) {
        float rms = sqrtf((float)(sum_sq / (double)(use_n > 0 ? use_n : 1)));
        float db = 20.0f * log10f(rms + 1e-6f) + (is_raw ? 10.0f : 0.0f);
        float norm = (db + 58.0f) / 44.0f;
        if (norm < 0.0f) norm = 0.0f;
        if (norm > 1.0f) norm = 1.0f;
        *out_level = (uint8_t)(norm * 100.0f);
    }

    fft_radix2(re, im, FFT_N);

    /* 16 pseudo-log music-friendly bands covering 62.5 Hz .. 8000 Hz */
    static const int band_edges[SPECTRUM_BANDS + 1] = {
        1, 2, 3, 4, 6, 8, 11, 15, 20, 27, 36, 48, 62, 78, 95, 112, 128
    };

    /* RAW mic lacks AFE's WebRTC AGC (+10..12 dB), so boost RAW sensitivity to match music playback */
    const float mode_gain_db = is_raw ? 11.0f : 0.0f;
    const float floor_db = is_raw ? -62.0f : -56.0f;
    const float span_db  = is_raw ? 42.0f  : 44.0f;

    for (int b = 0; b < SPECTRUM_BANDS; b++) {
        float sum_p2 = 0.0f;
        float peak = 0.0f;
        int cnt = 0;
        for (int k = band_edges[b]; k < band_edges[b + 1]; k++) {
            float mag = sqrtf(re[k] * re[k] + im[k] * im[k]) / (FFT_N * 0.25f);
            sum_p2 += mag * mag;
            if (mag > peak) peak = mag;
            cnt++;
        }
        float rms = (cnt > 0) ? sqrtf(sum_p2 / (float)cnt) : 0.0f;
        /* Peak + RMS blend preserves narrow musical harmonics & cymbals without averaging them away */
        float energy = 0.55f * peak + 0.45f * rms;
        /* Perceptual high-frequency tilt (+0 dB bass -> +14.25 dB treble) compensates music 1/f roll-off */
        float tilt_db = (float)b * 0.95f;
        float db = 20.0f * log10f(energy + 1e-6f) + tilt_db + mode_gain_db;

        float v = (db - floor_db) / span_db;
        if (v < 0.0f) v = 0.0f;
        if (v > 1.0f) v = 1.0f;
        float target = v * 100.0f;
        /* Light pre-smoothing here; 50 FPS OLED renderer handles silky attack/decay & gravity peaks */
        s_smooth[b] = (target > s_smooth[b]) ? (0.85f * target + 0.15f * s_smooth[b])
                                             : (0.45f * target + 0.55f * s_smooth[b]);
        out_bands[b] = (uint8_t)s_smooth[b];
    }
}
