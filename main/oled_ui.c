#include "oled_ui.h"

#include "bsp/esp32_p4_function_ev_board.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

static const char *TAG = "oled_ui";

/* Set to 1 if using a 1.3" SH1106 I2C OLED (2-pixel column offset) */
#ifndef OLED_SH1106_MODE
#define OLED_SH1106_MODE 0
#endif

#define OLED_W 128
#define OLED_H 64
#define OLED_PAGES (OLED_H / 8)
#define PI_F 3.14159265358979323846f

static i2c_master_bus_handle_t s_i2c1_bus = NULL;
static i2c_master_dev_handle_t s_oled_dev = NULL;
static bool s_oled_present = false;
static bool s_force_full_flush = true;

/* Double buffer for dirty-span differential I2C updates (50 FPS @ 400kHz) */
static uint8_t s_fb[OLED_W * OLED_PAGES];
static uint8_t s_prev_fb[OLED_W * OLED_PAGES];

typedef struct {
    bool initialized;
    ui_mode_t cur_mode;
    ui_mode_t prev_mode;
    ui_theme_t cur_theme;
    ui_theme_t prev_theme;
    float slide_x;
    int slide_dir;

    /* Continuous animation clocks & eased quantities */
    float radar_ang;
    float radar_pulse;
    float orbit_ang;
    float orb_phase;
    float orb_amp;
    float vu_smooth;
    float db_smooth;

    /* 16-band spectrum physics (shared smoothly across Theme B & Theme C) */
    float bar_h[SPECTRUM_BANDS];
    float peak_h[SPECTRUM_BANDS];
    float peak_vel[SPECTRUM_BANDS];
    uint8_t peak_hold[SPECTRUM_BANDS];

    /* Timer / Recording / Toast / Volume easing */
    float timer_prog;
    float rec_prog;
    float toast_y;
    char last_toast[24];
    float vol_smooth;
    uint8_t rec_hist[48];
} anim_state_t;

static anim_state_t s_anim;

/* Compact 5x7 ASCII font (0x20..0x7E) */
static const uint8_t s_font5x7[95][5] = {
    {0x00,0x00,0x00,0x00,0x00}, /*   */
    {0x00,0x00,0x5F,0x00,0x00}, /* ! */
    {0x00,0x07,0x00,0x07,0x00}, /* " */
    {0x14,0x7F,0x14,0x7F,0x14}, /* # */
    {0x24,0x2A,0x7F,0x2A,0x12}, /* $ */
    {0x23,0x13,0x08,0x64,0x62}, /* % */
    {0x36,0x49,0x55,0x22,0x50}, /* & */
    {0x00,0x05,0x03,0x00,0x00}, /* ' */
    {0x00,0x1C,0x22,0x41,0x00}, /* ( */
    {0x00,0x41,0x22,0x1C,0x00}, /* ) */
    {0x14,0x08,0x3E,0x08,0x14}, /* * */
    {0x08,0x08,0x3E,0x08,0x08}, /* + */
    {0x00,0x50,0x30,0x00,0x00}, /* , */
    {0x08,0x08,0x08,0x08,0x08}, /* - */
    {0x00,0x60,0x60,0x00,0x00}, /* . */
    {0x20,0x10,0x08,0x04,0x02}, /* / */
    {0x3E,0x51,0x49,0x45,0x3E}, /* 0 */
    {0x00,0x42,0x7F,0x40,0x00}, /* 1 */
    {0x42,0x61,0x51,0x49,0x46}, /* 2 */
    {0x21,0x41,0x45,0x4B,0x31}, /* 3 */
    {0x18,0x14,0x12,0x7F,0x10}, /* 4 */
    {0x27,0x45,0x45,0x45,0x39}, /* 5 */
    {0x3C,0x4A,0x49,0x49,0x30}, /* 6 */
    {0x01,0x71,0x09,0x05,0x03}, /* 7 */
    {0x36,0x49,0x49,0x49,0x36}, /* 8 */
    {0x06,0x49,0x49,0x29,0x1E}, /* 9 */
    {0x00,0x36,0x36,0x00,0x00}, /* : */
    {0x00,0x56,0x36,0x00,0x00}, /* ; */
    {0x08,0x14,0x22,0x41,0x00}, /* < */
    {0x14,0x14,0x14,0x14,0x14}, /* = */
    {0x00,0x41,0x22,0x14,0x08}, /* > */
    {0x02,0x01,0x51,0x09,0x06}, /* ? */
    {0x32,0x49,0x79,0x41,0x3E}, /* @ */
    {0x7E,0x11,0x11,0x11,0x7E}, /* A */
    {0x7F,0x49,0x49,0x49,0x36}, /* B */
    {0x3E,0x41,0x41,0x41,0x22}, /* C */
    {0x7F,0x41,0x41,0x22,0x1C}, /* D */
    {0x7F,0x49,0x49,0x49,0x41}, /* E */
    {0x7F,0x09,0x09,0x09,0x01}, /* F */
    {0x3E,0x41,0x49,0x49,0x7A}, /* G */
    {0x7F,0x08,0x08,0x08,0x7F}, /* H */
    {0x00,0x41,0x7F,0x41,0x00}, /* I */
    {0x20,0x40,0x41,0x3F,0x01}, /* J */
    {0x7F,0x08,0x14,0x22,0x41}, /* K */
    {0x7F,0x40,0x40,0x40,0x40}, /* L */
    {0x7F,0x02,0x0C,0x02,0x7F}, /* M */
    {0x7F,0x04,0x08,0x10,0x7F}, /* N */
    {0x3E,0x41,0x41,0x41,0x3E}, /* O */
    {0x7F,0x09,0x09,0x09,0x06}, /* P */
    {0x3E,0x41,0x51,0x21,0x5E}, /* Q */
    {0x7F,0x09,0x19,0x29,0x46}, /* R */
    {0x46,0x49,0x49,0x49,0x31}, /* S */
    {0x01,0x01,0x7F,0x01,0x01}, /* T */
    {0x3F,0x40,0x40,0x40,0x3F}, /* U */
    {0x1F,0x20,0x40,0x20,0x1F}, /* V */
    {0x3F,0x40,0x38,0x40,0x3F}, /* W */
    {0x63,0x14,0x08,0x14,0x63}, /* X */
    {0x07,0x08,0x70,0x08,0x07}, /* Y */
    {0x61,0x51,0x49,0x45,0x43}, /* Z */
    {0x00,0x7F,0x41,0x41,0x00}, /* [ */
    {0x02,0x04,0x08,0x10,0x20}, /* \ */
    {0x00,0x41,0x41,0x7F,0x00}, /* ] */
    {0x04,0x02,0x01,0x02,0x04}, /* ^ */
    {0x40,0x40,0x40,0x40,0x40}, /* _ */
    {0x00,0x01,0x02,0x04,0x00}, /* ` */
    {0x20,0x54,0x54,0x54,0x78}, /* a */
    {0x7F,0x48,0x44,0x44,0x38}, /* b */
    {0x38,0x44,0x44,0x44,0x20}, /* c */
    {0x38,0x44,0x44,0x48,0x7F}, /* d */
    {0x38,0x54,0x54,0x54,0x18}, /* e */
    {0x08,0x7E,0x09,0x01,0x02}, /* f */
    {0x0C,0x52,0x52,0x52,0x3E}, /* g */
    {0x7F,0x08,0x04,0x04,0x78}, /* h */
    {0x00,0x44,0x7D,0x40,0x00}, /* i */
    {0x20,0x40,0x44,0x3D,0x00}, /* j */
    {0x7F,0x10,0x28,0x44,0x00}, /* k */
    {0x00,0x41,0x7F,0x40,0x00}, /* l */
    {0x7C,0x04,0x18,0x04,0x78}, /* m */
    {0x7C,0x08,0x04,0x04,0x78}, /* n */
    {0x38,0x44,0x44,0x44,0x38}, /* o */
    {0x7C,0x14,0x14,0x14,0x08}, /* p */
    {0x08,0x14,0x14,0x18,0x7C}, /* q */
    {0x7C,0x08,0x04,0x04,0x08}, /* r */
    {0x48,0x54,0x54,0x54,0x20}, /* s */
    {0x04,0x3F,0x44,0x40,0x20}, /* t */
    {0x3C,0x40,0x40,0x20,0x7C}, /* u */
    {0x1C,0x20,0x40,0x20,0x1C}, /* v */
    {0x3C,0x40,0x30,0x40,0x3C}, /* w */
    {0x44,0x28,0x10,0x28,0x44}, /* x */
    {0x0C,0x50,0x50,0x50,0x3C}, /* y */
    {0x44,0x64,0x54,0x4C,0x44}, /* z */
    {0x00,0x08,0x36,0x41,0x00}, /* { */
    {0x00,0x00,0x7F,0x00,0x00}, /* | */
    {0x00,0x41,0x36,0x08,0x00}, /* } */
    {0x10,0x08,0x08,0x10,0x08}, /* ~ */
};

static inline float ease_to(float cur, float target, float k)
{
    return cur + (target - cur) * k;
}

static esp_err_t oled_cmds(const uint8_t *cmds, size_t len)
{
    uint8_t buf[32];
    if (len + 1 > sizeof(buf)) {
        return ESP_ERR_INVALID_SIZE;
    }
    buf[0] = 0x00;
    memcpy(buf + 1, cmds, len);
    return i2c_master_transmit(s_oled_dev, buf, len + 1, 50);
}

/* ==================== Monochrome 2D Graphics Primitives ==================== */

static void fb_clear(void)
{
    memset(s_fb, 0, sizeof(s_fb));
}

static inline void fb_px(int x, int y, bool on)
{
    if ((unsigned)x >= OLED_W || (unsigned)y >= OLED_H) {
        return;
    }
    int idx = x + (y >> 3) * OLED_W;
    uint8_t bit = (uint8_t)(1U << (y & 7));
    if (on) {
        s_fb[idx] |= bit;
    } else {
        s_fb[idx] &= (uint8_t)~bit;
    }
}

static void fb_hline(int x, int y, int w, bool on)
{
    if ((unsigned)y >= OLED_H || w <= 0) return;
    int x0 = x < 0 ? 0 : x;
    int x1 = (x + w > OLED_W) ? OLED_W : (x + w);
    int row = (y >> 3) * OLED_W;
    uint8_t bit = (uint8_t)(1U << (y & 7));
    if (on) {
        for (int i = x0; i < x1; i++) s_fb[row + i] |= bit;
    } else {
        for (int i = x0; i < x1; i++) s_fb[row + i] &= (uint8_t)~bit;
    }
}

static void fb_vline(int x, int y, int h, bool on)
{
    if ((unsigned)x >= OLED_W || h <= 0) return;
    int y0 = y < 0 ? 0 : y;
    int y1 = (y + h > OLED_H) ? OLED_H : (y + h);
    for (int j = y0; j < y1; j++) {
        fb_px(x, j, on);
    }
}

static void fb_line(int x0, int y0, int x1, int y1, bool on)
{
    int dx = x1 > x0 ? (x1 - x0) : (x0 - x1);
    int sx = x0 < x1 ? 1 : -1;
    int dy = -(y1 > y0 ? (y1 - y0) : (y0 - y1));
    int sy = y0 < y1 ? 1 : -1;
    int err = dx + dy;
    while (1) {
        fb_px(x0, y0, on);
        if (x0 == x1 && y0 == y1) break;
        int e2 = err << 1;
        if (e2 >= dy) { err += dy; x0 += sx; }
        if (e2 <= dx) { err += dx; y0 += sy; }
    }
}

static void fb_rect_fill(int x, int y, int w, int h, bool on)
{
    for (int j = 0; j < h; j++) {
        fb_hline(x, y + j, w, on);
    }
}

static void fb_rect_outline(int x, int y, int w, int h, bool on)
{
    if (w <= 0 || h <= 0) return;
    fb_hline(x, y, w, on);
    fb_hline(x, y + h - 1, w, on);
    fb_vline(x, y, h, on);
    fb_vline(x + w - 1, y, h, on);
}

static void fb_circle_fill(int cx, int cy, int r, bool on)
{
    if (r <= 0) {
        fb_px(cx, cy, on);
        return;
    }
    int r2 = r * r;
    for (int dy = -r; dy <= r; dy++) {
        int dx = (int)sqrtf((float)(r2 - dy * dy) + 0.25f);
        fb_hline(cx - dx, cy + dy, dx * 2 + 1, on);
    }
}

static void fb_circle_outline(int cx, int cy, int r, bool on)
{
    if (r <= 0) {
        fb_px(cx, cy, on);
        return;
    }
    int x = r, y = 0;
    int err = 1 - r;
    while (x >= y) {
        fb_px(cx + x, cy + y, on); fb_px(cx + y, cy + x, on);
        fb_px(cx - y, cy + x, on); fb_px(cx - x, cy + y, on);
        fb_px(cx - x, cy - y, on); fb_px(cx - y, cy - x, on);
        fb_px(cx + y, cy - x, on); fb_px(cx + x, cy - y, on);
        y++;
        if (err < 0) {
            err += 2 * y + 1;
        } else {
            x--;
            err += 2 * (y - x + 1);
        }
    }
}

static void fb_arc_thick(int cx, int cy, int r, float start_deg, float sweep_deg, int thickness, bool on)
{
    if (sweep_deg <= 0.5f) return;
    int steps = (int)(sweep_deg * 0.65f) + 6;
    for (int i = 0; i <= steps; i++) {
        float ang = (start_deg + sweep_deg * (float)i / (float)steps) * (PI_F / 180.0f);
        float ca = cosf(ang);
        float sa = sinf(ang);
        for (int t = 0; t < thickness; t++) {
            float rr = (float)r - (float)t * 0.85f;
            int px = cx + (int)lroundf(rr * ca);
            int py = cy + (int)lroundf(rr * sa);
            fb_px(px, py, on);
        }
    }
}

static void fb_rrect_fill(int x, int y, int w, int h, int r, bool on)
{
    if (w <= 0 || h <= 0) return;
    if (r < 0) r = 0;
    if (r * 2 > w) r = w / 2;
    if (r * 2 > h) r = h / 2;
    if (r == 0) {
        fb_rect_fill(x, y, w, h, on);
        return;
    }
    int r2 = r * r;
    for (int j = 0; j < h; j++) {
        int inset = 0;
        if (j < r) {
            int dy = r - j;
            int dx = (int)sqrtf((float)(r2 - dy * dy) + 0.5f);
            inset = r - dx;
        } else if (j >= h - r) {
            int dy = j - (h - 1 - r);
            int dx = (int)sqrtf((float)(r2 - dy * dy) + 0.5f);
            inset = r - dx;
        }
        fb_hline(x + inset, y + j, w - 2 * inset, on);
    }
}

static void fb_rrect_outline(int x, int y, int w, int h, int r, bool on)
{
    if (w <= 2 || h <= 2) return;
    if (r < 0) r = 0;
    if (r * 2 > w) r = w / 2;
    if (r * 2 > h) r = h / 2;

    fb_hline(x + r, y, w - 2 * r, on);
    fb_hline(x + r, y + h - 1, w - 2 * r, on);
    fb_vline(x, y + r, h - 2 * r, on);
    fb_vline(x + w - 1, y + r, h - 2 * r, on);

    if (r > 0) {
        int f = 1 - r, ddf_x = 1, ddf_y = -2 * r, cx = 0, cy = r;
        int lx = x + r, rx = x + w - 1 - r;
        int ty = y + r, by = y + h - 1 - r;
        while (cx <= cy) {
            fb_px(lx - cx, ty - cy, on); fb_px(lx - cy, ty - cx, on);
            fb_px(rx + cx, ty - cy, on); fb_px(rx + cy, ty - cx, on);
            fb_px(lx - cx, by + cy, on); fb_px(lx - cy, by + cx, on);
            fb_px(rx + cx, by + cy, on); fb_px(rx + cy, by + cx, on);
            if (f >= 0) { cy--; ddf_y += 2; f += ddf_y; }
            cx++; ddf_x += 2; f += ddf_x;
        }
    }
}

static void fb_char(int x, int y, char c, int scale, bool on)
{
    if (c < 0x20 || c > 0x7E) c = '?';
    if (x + 5 * scale <= 0 || x >= OLED_W) return;
    const uint8_t *glyph = s_font5x7[c - 0x20];
    for (int col = 0; col < 5; col++) {
        uint8_t bits = glyph[col];
        for (int row = 0; row < 7; row++) {
            if (bits & (1U << row)) {
                for (int sy = 0; sy < scale; sy++) {
                    for (int sx = 0; sx < scale; sx++) {
                        fb_px(x + col * scale + sx, y + row * scale + sy, on);
                    }
                }
            }
        }
    }
}

static void fb_text(int x, int y, const char *s, int scale, bool on)
{
    while (*s) {
        fb_char(x, y, *s++, scale, on);
        x += 6 * scale;
    }
}

/* ==================== Differential Dirty-Span Flush ==================== */

static void oled_flush_diff(void)
{
    if (!s_oled_present || !s_oled_dev) {
        return;
    }
    uint8_t tx_buf[1 + OLED_W];
    tx_buf[0] = 0x40;
    const uint8_t col_off = OLED_SH1106_MODE ? 2 : 0;

    for (uint8_t p = 0; p < OLED_PAGES; p++) {
        const uint8_t *cur = &s_fb[p * OLED_W];
        uint8_t *prv = &s_prev_fb[p * OLED_W];

        int x0 = 0, x1 = OLED_W - 1;
        if (!s_force_full_flush) {
            x0 = OLED_W;
            x1 = -1;
            for (int x = 0; x < OLED_W; x++) {
                if (cur[x] != prv[x]) {
                    if (x < x0) x0 = x;
                    x1 = x;
                }
            }
            if (x1 < x0) continue;
        }

        uint8_t start_col = (uint8_t)(x0 + col_off);
        uint8_t pos_cmds[3] = {
            (uint8_t)(0xB0 | p),
            (uint8_t)(0x00 | (start_col & 0x0F)),
            (uint8_t)(0x10 | ((start_col >> 4) & 0x0F)),
        };
        oled_cmds(pos_cmds, sizeof(pos_cmds));

        size_t span = (size_t)(x1 - x0 + 1);
        memcpy(tx_buf + 1, cur + x0, span);
        i2c_master_transmit(s_oled_dev, tx_buf, span + 1, 50);
        memcpy(prv + x0, cur + x0, span);
    }
    s_force_full_flush = false;
}

/* ==================== I2C Auto-Detection & Init ==================== */

static uint8_t scan_bus_for_oled(i2c_master_bus_handle_t bus, const char *bus_name)
{
    char found_list[128] = "";
    int pos = 0;
    uint8_t oled_addr = 0;
    for (uint8_t addr = 0x08; addr <= 0x77; addr++) {
        if (i2c_master_probe(bus, addr, 25) == ESP_OK) {
            pos += snprintf(found_list + pos, sizeof(found_list) - (size_t)pos, " 0x%02X", addr);
            if ((addr == 0x3C || addr == 0x3D) && oled_addr == 0) {
                oled_addr = addr;
            }
        }
    }
    ESP_LOGI(TAG, "%s scan found:%s", bus_name, found_list[0] ? found_list : " (none)");
    return oled_addr;
}

static bool try_init_oled_at_speed(i2c_master_bus_handle_t bus, uint8_t addr, uint32_t hz)
{
    if (s_oled_dev) {
        i2c_master_bus_rm_device(s_oled_dev);
        s_oled_dev = NULL;
    }
    i2c_device_config_t dev_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = addr,
        .scl_speed_hz = hz,
    };
    if (i2c_master_bus_add_device(bus, &dev_cfg, &s_oled_dev) != ESP_OK) {
        return false;
    }

    static const uint8_t init_seq[] = {
        0xAE, 0xD5, 0xF0, 0xA8, 0x3F, 0xD3, 0x00, 0x40,
        0x8D, 0x14, 0x20, 0x02, 0xA1, 0xC8, 0xDA, 0x12,
        0x81, 0xDF, 0xD9, 0xF1, 0xDB, 0x40, 0xA4, 0xA6, 0xAF
    };
    if (oled_cmds(init_seq, sizeof(init_seq)) != ESP_OK) {
        i2c_master_bus_rm_device(s_oled_dev);
        s_oled_dev = NULL;
        return false;
    }
    return true;
}

bool oled_ui_init(void)
{
    if (s_oled_dev) {
        i2c_master_bus_rm_device(s_oled_dev);
        s_oled_dev = NULL;
    }
    if (s_i2c1_bus) {
        i2c_del_master_bus(s_i2c1_bus);
        s_i2c1_bus = NULL;
    }

    i2c_master_bus_handle_t target_bus = NULL;
    uint8_t found_addr = 0;

    i2c_master_bus_handle_t bus0 = bsp_i2c_get_handle();
    if (bus0) {
        found_addr = scan_bus_for_oled(bus0, "I2C0 (SDA=7, SCL=8)");
        if (found_addr != 0) target_bus = bus0;
    }

    if (found_addr == 0) {
        const struct { gpio_num_t sda; gpio_num_t scl; const char *name; } tries[2] = {
            { GPIO_NUM_20, GPIO_NUM_21, "I2C1 (SDA=20, SCL=21)" },
            { GPIO_NUM_21, GPIO_NUM_20, "I2C1 (SDA=21, SCL=20)" },
        };
        for (int t = 0; t < 2; t++) {
            i2c_master_bus_config_t cfg = {
                .clk_source = I2C_CLK_SRC_DEFAULT,
                .i2c_port = -1,
                .sda_io_num = tries[t].sda,
                .scl_io_num = tries[t].scl,
                .glitch_ignore_cnt = 7,
                .flags.enable_internal_pullup = true,
            };
            if (i2c_new_master_bus(&cfg, &s_i2c1_bus) == ESP_OK) {
                found_addr = scan_bus_for_oled(s_i2c1_bus, tries[t].name);
                if (found_addr != 0) {
                    target_bus = s_i2c1_bus;
                    break;
                }
                i2c_del_master_bus(s_i2c1_bus);
                s_i2c1_bus = NULL;
            }
        }
    }

    if (found_addr == 0 || !target_bus) {
        ESP_LOGW(TAG, "No I2C OLED detected on GPIO7/8 or GPIO20/21");
        s_oled_present = false;
        return false;
    }

    const uint32_t speeds[3] = { 400000, 250000, 100000 };
    uint32_t locked_hz = 0;
    for (int i = 0; i < 3; i++) {
        if (try_init_oled_at_speed(target_bus, found_addr, speeds[i])) {
            locked_hz = speeds[i];
            break;
        }
    }
    if (locked_hz == 0) {
        s_oled_present = false;
        return false;
    }

    memset(&s_anim, 0, sizeof(s_anim));
    s_anim.toast_y = 66.0f;
    s_anim.vol_smooth = 72.0f;
    s_anim.db_smooth = -48.0f;
    s_force_full_flush = true;
    s_oled_present = true;

    fb_clear();
    fb_rrect_outline(6, 12, 116, 40, 6, true);
    fb_text(18, 22, "UESTC ESP32-P4", 1, true);
    fb_text(22, 36, "Dual Theme UI", 1, true);
    oled_flush_diff();
    ESP_LOGI(TAG, "I2C OLED initialized at 0x%02X @ %lu Hz (Cyber + AI Orb 50 FPS)",
             found_addr, (unsigned long)locked_hz);
    return true;
}

bool oled_ui_is_present(void)
{
    return s_oled_present;
}

/* ============================================================================
 *  THEME B: 赛博声学仪表 · 极客示波器 (Cyber Scope / Hi-Fi Instrument)
 * ============================================================================ */

static void cyber_render_home(const ui_state_t *st, int ox, uint32_t tick)
{
    fb_rect_outline(ox, 0, OLED_W, OLED_H, true);
    fb_rect_fill(ox, 0, OLED_W, 11, true);

    if (!st->awake) {
        /* Idle: Live Oscilloscope + Bottom 18-seg VU Meter */
        fb_text(4 + ox, 2, "UESTC ACOUSTIC", 1, false);
        char vbuf[12];
        snprintf(vbuf, sizeof(vbuf), "V%02d", (int)(s_anim.vol_smooth + 0.5f));
        fb_text(104 + ox, 2, vbuf, 1, false);

        /* Dotted oscilloscope graticule */
        for (int gx = 16; gx < 120; gx += 16) {
            for (int gy = 15; gy < 48; gy += 4) {
                fb_px(gx + ox, gy, true);
            }
        }
        fb_hline(4 + ox, 31, 120, true);

        /* Live real audio waveform (with calm standby carrier when quiet) */
        int prev_x = 4 + ox;
        int prev_y = 31;
        bool has_sig = (st->mic_level > 6);
        for (int i = 0; i < UI_WAVE_POINTS; i++) {
            int x = 4 + (i * 119) / (UI_WAVE_POINTS - 1) + ox;
            float env = sinf(PI_F * (float)i / (float)(UI_WAVE_POINTS - 1));
            float val;
            if (has_sig) {
                val = ((float)st->wave_pts[i] / 100.0f) * 15.0f;
            } else {
                val = 3.5f * env * sinf(s_anim.orb_phase * 1.4f + (float)i * 0.28f);
            }
            int y = 31 + (int)lroundf(val);
            if (y < 13) y = 13;
            if (y > 48) y = 48;
            if (i > 0) fb_line(prev_x, prev_y, x, y, true);
            prev_x = x;
            prev_y = y;
        }

        /* Bottom 18-segment VU meter */
        fb_hline(1 + ox, 50, 126, true);
        fb_text(4 + ox, 54, "VU", 1, true);
        int lit = (int)lroundf(s_anim.vu_smooth * 17.0f / 100.0f);
        for (int i = 0; i < 17; i++) {
            if (i < lit) {
                fb_rect_fill(20 + i * 5 + ox, 53, 3, 7, true);
            } else {
                fb_rect_outline(20 + i * 5 + ox, 55, 3, 3, true);
            }
        }
        fb_text(109 + ox, 54, st->vad_active ? "VA" : "NS", 1, true);
    } else {
        /* Awake: Rotating Acoustic Radar + Telemetry + Mini Voice Scope */
        fb_text(4 + ox, 2, "RADAR VAD", 1, false);
        char tbuf[12];
        snprintf(tbuf, sizeof(tbuf), "%2ds", st->awake_remain_s);
        fb_text(104 + ox, 2, tbuf, 1, false);

        int cx = 27 + ox, cy = 37;
        fb_circle_outline(cx, cy, 18, true);
        fb_circle_outline(cx, cy, 11, true);
        fb_circle_fill(cx, cy, 3, true);

        /* Expanding VAD sonar pulse */
        int pr = (int)lroundf(s_anim.radar_pulse);
        if (pr >= 4 && pr <= 17) {
            fb_circle_outline(cx, cy, pr, true);
        }

        /* Rotating sweep beam */
        int sx = cx + (int)lroundf(17.0f * cosf(s_anim.radar_ang));
        int sy = cy + (int)lroundf(17.0f * sinf(s_anim.radar_ang));
        fb_line(cx, cy, sx, sy, true);

        /* Right telemetry & live voice box */
        fb_text(53 + ox, 15, st->vad_active ? "VOICE:SPEAK" : "VOICE:AWAKE", 1, true);
        fb_text(53 + ox, 25, "AFE: NSNet2", 1, true);
        fb_rect_outline(53 + ox, 36, 70, 22, true);

        int prev_x = 55 + ox, prev_y = 47;
        for (int x = 0; x < 66; x += 2) {
            float u = (float)x / 65.0f;
            float env = sinf(PI_F * u);
            float amp = 2.0f + s_anim.orb_amp * 0.7f;
            if (amp > 8.5f) amp = 8.5f;
            int y = 47 + (int)lroundf(amp * env * sinf(s_anim.orb_phase * 2.1f + u * 16.0f));
            if (x > 0) fb_line(prev_x, prev_y, 55 + x + ox, y, true);
            prev_x = 55 + x + ox;
            prev_y = y;
        }
    }
}

static void cyber_render_spectrum(const ui_state_t *st, int ox, uint32_t tick)
{
    (void)tick;
    /* Top instrument strip: FFT [NS ON / RAW] 8kHz -XXdB */
    fb_text(2 + ox, 1, "FFT", 1, true);
    if (st->spectrum_ns_on) {
        fb_rrect_fill(23 + ox, 0, 35, 9, 2, true);
        fb_text(26 + ox, 1, "NS ON", 1, false);
    } else {
        fb_rrect_outline(23 + ox, 0, 35, 9, 2, true);
        fb_text(31 + ox, 1, "RAW", 1, true);
    }
    fb_text(63 + ox, 1, "8kHz", 1, true);
    char dbbuf[16];
    snprintf(dbbuf, sizeof(dbbuf), "%3ddB", (int)lroundf(s_anim.db_smooth));
    fb_text(94 + ox, 1, dbbuf, 1, true);
    fb_hline(ox, 10, OLED_W, true);

    /* Left dB axis ticks */
    fb_vline(11 + ox, 13, 49, true);
    fb_hline(8 + ox, 14, 3, true);
    fb_hline(8 + ox, 30, 3, true);
    fb_hline(8 + ox, 45, 3, true);
    fb_hline(8 + ox, 60, 3, true);
    fb_text(1 + ox, 12, "0", 1, true);
    fb_text(1 + ox, 54, "-", 1, true);

    const int base_y = 61;
    const int max_h = 46;
    for (int b = 0; b < SPECTRUM_BANDS; b++) {
        int h = (int)lroundf(s_anim.bar_h[b] * (float)max_h / 100.0f);
        if (h > max_h) h = max_h;
        int pk = (int)lroundf(s_anim.peak_h[b] * (float)max_h / 100.0f);
        if (pk > max_h) pk = max_h;

        int x = 15 + b * 7 + ox;
        for (int dy = 0; dy < h; dy += 3) {
            int seg_h = (h - dy >= 2) ? 2 : 1;
            fb_rect_fill(x, base_y - dy - seg_h + 1, 5, seg_h, true);
        }
        if (pk >= 1) {
            fb_hline(x, base_y - pk - 1, 5, true);
        }
    }
}

static void cyber_render_timer(const ui_state_t *st, int ox, uint32_t tick)
{
    fb_rect_outline(ox, 0, OLED_W, OLED_H, true);
    fb_text(5 + ox, 3, "CHRONO", 1, true);
    if (st->timer_running) {
        fb_rrect_fill(84 + ox, 2, 39, 9, 2, true);
        fb_text(89 + ox, 3, "FOCUS", 1, false);
    } else {
        fb_rrect_outline(84 + ox, 2, 39, 9, 2, true);
        fb_text(89 + ox, 3, "PAUSE", 1, true);
    }
    fb_hline(1 + ox, 12, 126, true);

    /* Left circular progress gauge + centered percentage */
    int cx = 26 + ox, cy = 38;
    fb_circle_outline(cx, cy, 19, true);
    fb_arc_thick(cx, cy, 16, -90.0f, s_anim.timer_prog * 360.0f, 3, true);
    char pbuf[12];
    int pct = (int)lroundf(s_anim.timer_prog * 100.0f);
    if (pct < 0) pct = 0;
    if (pct > 100) pct = 100;
    snprintf(pbuf, sizeof(pbuf), "%2d%%", pct);
    fb_text(cx - 9, cy - 3, pbuf, 1, true);

    /* Right bold 2x countdown digits */
    int rem = st->timer_remain_s < 0 ? 0 : st->timer_remain_s;
    char tbuf[16];
    if (!st->timer_running || ((tick % 50) < 32)) {
        snprintf(tbuf, sizeof(tbuf), "%02d:%02d", (rem / 60) % 100, rem % 60);
    } else {
        snprintf(tbuf, sizeof(tbuf), "%02d %02d", (rem / 60) % 100, rem % 60);
    }
    fb_text(55 + ox, 21, tbuf, 2, true);
    fb_text(55 + ox, 44, st->timer_running ? "SAY:PAUSE" : "SAY:RESUME", 1, true);
}

static void cyber_render_recording(const ui_state_t *st, int ox, uint32_t tick)
{
    (void)st;
    fb_rect_outline(ox, 0, OLED_W, OLED_H, true);
    int r = ((tick % 24) < 12) ? 3 : 2;
    fb_circle_fill(11 + ox, 7, r, true);
    fb_text(19 + ox, 4, "REC RAW + NSNet2", 1, true);
    fb_hline(1 + ox, 13, 126, true);

    fb_rect_outline(8 + ox, 18, 112, 26, true);
    for (int i = 0; i < 48; i++) {
        int h = (s_anim.rec_hist[i] * 20) / 100;
        if (h < 1) h = 1;
        fb_vline(16 + i * 2 + ox, 31 - h / 2, h, true);
    }

    int lit = (int)lroundf(s_anim.rec_prog * 22.0f);
    for (int i = 0; i < 22; i++) {
        if (i < lit) fb_rect_fill(8 + i * 5 + ox, 50, 4, 8, true);
        else fb_rect_outline(8 + i * 5 + ox, 52, 4, 4, true);
    }
}

/* ============================================================================
 *  THEME C: 极简流体球 · AI 点阵内核 (AI Orb / Nothing OS Dot-Matrix)
 * ============================================================================ */

static void orb_render_home(const ui_state_t *st, int ox, uint32_t tick)
{
    int cx = 64 + ox;
    int cy = 28;

    if (!st->awake) {
        /* Minimal top-right volume + top-left NS dot */
        fb_circle_fill(5 + ox, 5, st->vad_active ? 2 : 1, true);
        char vbuf[12];
        snprintf(vbuf, sizeof(vbuf), "V%02d", (int)(s_anim.vol_smooth + 0.5f));
        fb_text(106 + ox, 2, vbuf, 1, true);

        /* Tilted dotted elliptical orbit */
        for (int deg = 0; deg < 360; deg += 12) {
            float a = (float)deg * (PI_F / 180.0f);
            int ex = cx + (int)lroundf(36.0f * cosf(a));
            int ey = cy + (int)lroundf(10.0f * sinf(a) + 5.0f * cosf(a) * 0.4f);
            fb_px(ex, ey, true);
        }

        /* Back-side satellite (drawn behind orb when sin < 0) */
        float a1 = s_anim.orbit_ang;
        float a2 = s_anim.orbit_ang + PI_F;
        int s1x = cx + (int)lroundf(36.0f * cosf(a1));
        int s1y = cy + (int)lroundf(10.0f * sinf(a1) + 5.0f * cosf(a1) * 0.4f);
        int s2x = cx + (int)lroundf(36.0f * cosf(a2));
        int s2y = cy + (int)lroundf(10.0f * sinf(a2) + 5.0f * cosf(a2) * 0.4f);

        if (sinf(a1) < 0.0f) fb_circle_fill(s1x, s1y, 2, true);
        if (sinf(a2) < 0.0f) fb_circle_fill(s2x, s2y, 1, true);

        /* Bayer-dithered breathing AI sphere */
        float breath = sinf((float)tick * 0.07f) * 1.6f + s_anim.orb_amp * 0.25f;
        int r = (int)lroundf(13.5f + breath);
        if (r < 11) r = 11;
        if (r > 17) r = 17;
        for (int dy = -r; dy <= r; dy++) {
            for (int dx = -r; dx <= r; dx++) {
                float d = sqrtf((float)(dx * dx + dy * dy));
                if (d <= (float)r) {
                    if (d < (float)r * 0.42f) {
                        fb_px(cx + dx, cy + dy, true);
                    } else if (d < (float)r * 0.80f && (((dx + dy) & 1) == 0)) {
                        fb_px(cx + dx, cy + dy, true);
                    } else if (d >= (float)r - 1.15f) {
                        fb_px(cx + dx, cy + dy, true);
                    }
                }
            }
        }

        /* Front-side satellites */
        if (sinf(a1) >= 0.0f) {
            fb_circle_fill(s1x, s1y, 3, false);
            fb_circle_fill(s1x, s1y, 2, true);
        }
        if (sinf(a2) >= 0.0f) {
            fb_circle_fill(s2x, s2y, 2, true);
        }

        fb_text(28 + ox, 54, "UESTC AI ORB", 1, true);
    } else {
        /* Awake: 3-Layer Rotating Multi-Lobe Siri Voice Flower */
        float amp_boost = 1.0f + s_anim.orb_amp * 0.35f;
        for (int layer = 0; layer < 3; layer++) {
            float base_r = 9.0f + (float)layer * 5.8f + s_anim.orb_amp * 0.22f;
            float lobe_amp = ((layer == 1) ? 3.2f : 2.1f) * amp_boost;
            if (lobe_amp > 6.5f) lobe_amp = 6.5f;
            float freq = (layer == 0) ? 5.0f : ((layer == 1) ? 6.0f : 4.0f);
            float dir = (layer == 1) ? -1.0f : 1.0f;
            float ph = s_anim.orb_phase * (1.2f + 0.4f * (float)layer) * dir;

            int px0 = 0, py0 = 0;
            const int N = 48;
            for (int i = 0; i <= N; i++) {
                float a = (2.0f * PI_F * (float)i) / (float)N;
                float rr = base_r + lobe_amp * sinf(freq * a + ph);
                int px = cx + (int)lroundf(rr * cosf(a));
                int py = cy + (int)lroundf(rr * sinf(a));
                if (i > 0 && (layer < 2 || (i & 1) == 0)) {
                    fb_line(px0, py0, px, py, true);
                }
                px0 = px;
                py0 = py;
            }
        }
        fb_circle_fill(cx, cy, 4, true);

        /* Bottom rounded inverted LISTENING pill */
        char lbuf[20];
        snprintf(lbuf, sizeof(lbuf), "LISTEN %2ds", st->awake_remain_s);
        int pw = (int)strlen(lbuf) * 6 + 10;
        int lx = (OLED_W - pw) / 2 + ox;
        fb_rrect_fill(lx, 53, pw, 10, 4, true);
        fb_text(lx + 5, 55, lbuf, 1, false);
    }
}

static void orb_render_spectrum(const ui_state_t *st, int ox, uint32_t tick)
{
    (void)tick;
    fb_text(2 + ox, 1, "SPECTRUM", 1, true);
    if (st->spectrum_ns_on) {
        fb_rrect_fill(86 + ox, 0, 40, 9, 4, true);
        fb_text(91 + ox, 1, "NS ON", 1, false);
    } else {
        fb_rrect_outline(86 + ox, 0, 40, 9, 4, true);
        fb_text(96 + ox, 1, "RAW", 1, true);
    }

    int pts_x[SPECTRUM_BANDS];
    int pts_y[SPECTRUM_BANDS];
    for (int b = 0; b < SPECTRUM_BANDS; b++) {
        pts_x[b] = 4 + b * 8;
        int h = (int)lroundf(s_anim.bar_h[b] * 48.0f / 100.0f);
        if (h > 48) h = 48;
        pts_y[b] = 61 - h;
    }

    /* Smooth mountain ridge + dual-density Bayer dither gradient underneath */
    for (int b = 0; b < SPECTRUM_BANDS - 1; b++) {
        int x0 = pts_x[b], y0 = pts_y[b];
        int x1 = pts_x[b + 1], y1 = pts_y[b + 1];
        for (int x = x0; x <= x1; x++) {
            float t = (float)(x - x0) / (float)(x1 - x0);
            int yt = (int)lroundf((float)y0 + (float)(y1 - y0) * t);
            fb_px(x + ox, yt, true);
            fb_px(x + ox, yt + 1, true);
            for (int y = yt + 2; y < 62; y++) {
                int depth = y - yt;
                if (depth < 12 && (((x + y) & 1) == 0)) {
                    fb_px(x + ox, y, true);
                } else if (depth >= 12 && ((x & 1) == 0) && ((y & 1) == 0)) {
                    fb_px(x + ox, y, true);
                }
            }
        }
    }

    /* Glowing peak dots floating above ridge */
    for (int b = 0; b < SPECTRUM_BANDS; b += 2) {
        int pk = (int)lroundf(s_anim.peak_h[b] * 48.0f / 100.0f);
        if (pk > 48) pk = 48;
        int py = 61 - pk;
        fb_circle_fill(pts_x[b] + ox, py, 1, true);
    }
    fb_hline(2 + ox, 62, 124, true);
}

static void orb_render_timer(const ui_state_t *st, int ox, uint32_t tick)
{
    /* Nothing OS style 30-dot circular ring on right */
    int cx = 96 + ox, cy = 32;
    int filled_dots = (int)lroundf(s_anim.timer_prog * 30.0f);
    for (int i = 0; i < 30; i++) {
        float a = ((float)i * 12.0f - 90.0f) * (PI_F / 180.0f);
        int dx = cx + (int)lroundf(22.0f * cosf(a));
        int dy = cy + (int)lroundf(22.0f * sinf(a));
        if (i < filled_dots) {
            fb_circle_fill(dx, dy, 2, true);
        } else {
            fb_px(dx, dy, true);
        }
    }

    int pct = (int)lroundf(s_anim.timer_prog * 100.0f);
    if (pct < 0) pct = 0;
    if (pct > 100) pct = 100;
    char pbuf[12];
    snprintf(pbuf, sizeof(pbuf), "%2d%%", pct);
    fb_text(cx - 9, cy - 3, pbuf, 1, true);

    /* Minimal left typography */
    int rem = st->timer_remain_s < 0 ? 0 : st->timer_remain_s;
    char tbuf[16];
    if (!st->timer_running || ((tick % 50) < 32)) {
        snprintf(tbuf, sizeof(tbuf), "%02d:%02d", (rem / 60) % 100, rem % 60);
    } else {
        snprintf(tbuf, sizeof(tbuf), "%02d %02d", (rem / 60) % 100, rem % 60);
    }
    fb_text(6 + ox, 14, tbuf, 2, true);
    fb_text(6 + ox, 36, st->timer_running ? "FOCUS" : "PAUSED", 1, true);
    fb_hline(6 + ox, 46, 54, true);
    fb_text(6 + ox, 51, "NS ACTIVE", 1, true);
}

static void orb_render_recording(const ui_state_t *st, int ox, uint32_t tick)
{
    (void)st;
    int cx = 64 + ox, cy = 24;
    int r1 = 10 + ((tick % 30) / 5);
    fb_circle_outline(cx, cy, r1, true);
    fb_circle_fill(cx, cy, 4, true);
    fb_text(22 + ox, 42, "REC RAW+NS 2s", 1, true);
    int dots = (int)lroundf(s_anim.rec_prog * 18.0f);
    for (int i = 0; i < 18; i++) {
        fb_circle_fill(12 + i * 6 + ox, 56, (i < dots) ? 2 : 0, true);
    }
}

/* ==================== Dispatcher (with Dual-Theme Slide Transition) ==================== */

static void render_scene(ui_theme_t theme, ui_mode_t mode, const ui_state_t *st, int ox, uint32_t tick)
{
    if (ox <= -OLED_W || ox >= OLED_W) return;
    if (theme == UI_THEME_ORB) {
        switch (mode) {
        case UI_MODE_SPECTRUM:  orb_render_spectrum(st, ox, tick);  break;
        case UI_MODE_TIMER:     orb_render_timer(st, ox, tick);     break;
        case UI_MODE_RECORDING: orb_render_recording(st, ox, tick); break;
        case UI_MODE_HOME:
        default:                orb_render_home(st, ox, tick);      break;
        }
    } else {
        switch (mode) {
        case UI_MODE_SPECTRUM:  cyber_render_spectrum(st, ox, tick);  break;
        case UI_MODE_TIMER:     cyber_render_timer(st, ox, tick);     break;
        case UI_MODE_RECORDING: cyber_render_recording(st, ox, tick); break;
        case UI_MODE_HOME:
        default:                cyber_render_home(st, ox, tick);      break;
        }
    }
}

void oled_ui_render(const ui_state_t *st, uint32_t frame_tick)
{
    if (!s_oled_present || !st) {
        return;
    }

    if (!s_anim.initialized) {
        s_anim.initialized = true;
        s_anim.cur_mode = st->mode;
        s_anim.prev_mode = st->mode;
        s_anim.cur_theme = st->theme;
        s_anim.prev_theme = st->theme;
        s_anim.slide_x = 0.0f;
        s_anim.toast_y = 66.0f;
        s_anim.vol_smooth = (float)st->volume;
        s_anim.db_smooth = -48.0f;
    }

    /* Trigger smooth WouoUI horizontal slide on either mode change OR theme change! */
    if (st->mode != s_anim.cur_mode || st->theme != s_anim.cur_theme) {
        s_anim.prev_mode = s_anim.cur_mode;
        s_anim.prev_theme = s_anim.cur_theme;
        s_anim.cur_mode = st->mode;
        s_anim.cur_theme = st->theme;
        s_anim.slide_dir = (st->mode == UI_MODE_HOME && st->theme == s_anim.prev_theme) ? -1 : 1;
        s_anim.slide_x = (float)(s_anim.slide_dir * OLED_W);
    }
    if (fabsf(s_anim.slide_x) > 0.6f) {
        s_anim.slide_x *= 0.72f;
    } else {
        s_anim.slide_x = 0.0f;
    }

    /* Update continuous 50 FPS motion physics */
    s_anim.radar_ang += st->vad_active ? 0.14f : 0.08f;
    if (s_anim.radar_ang > 2.0f * PI_F) s_anim.radar_ang -= 2.0f * PI_F;

    s_anim.radar_pulse += st->vad_active ? 0.65f : 0.35f;
    if (s_anim.radar_pulse > 18.0f) s_anim.radar_pulse = 3.0f;

    s_anim.orbit_ang += 0.055f;
    if (s_anim.orbit_ang > 2.0f * PI_F) s_anim.orbit_ang -= 2.0f * PI_F;

    float amp_tgt = (float)st->mic_level * 0.14f;
    if (amp_tgt > 12.0f) amp_tgt = 12.0f;
    s_anim.orb_amp = ease_to(s_anim.orb_amp, amp_tgt, (amp_tgt > s_anim.orb_amp) ? 0.38f : 0.15f);
    s_anim.orb_phase += 0.10f + s_anim.orb_amp * 0.018f;
    if (s_anim.orb_phase > 1000.0f) s_anim.orb_phase -= 1000.0f;

    s_anim.vu_smooth = ease_to(s_anim.vu_smooth, (float)st->mic_level,
                               ((float)st->mic_level > s_anim.vu_smooth) ? 0.50f : 0.18f);
    float est_db = -58.0f + s_anim.vu_smooth * 0.52f;
    s_anim.db_smooth = ease_to(s_anim.db_smooth, est_db, 0.22f);

    /* Spectrum bars + gravity peak-hold physics */
    for (int b = 0; b < SPECTRUM_BANDS; b++) {
        float tgt = (float)st->bands[b];
        float k = (tgt > s_anim.bar_h[b]) ? 0.52f : 0.20f;
        s_anim.bar_h[b] = ease_to(s_anim.bar_h[b], tgt, k);
        if (s_anim.bar_h[b] >= s_anim.peak_h[b]) {
            s_anim.peak_h[b] = s_anim.bar_h[b];
            s_anim.peak_vel[b] = 0.0f;
            s_anim.peak_hold[b] = 9;
        } else if (s_anim.peak_hold[b] > 0) {
            s_anim.peak_hold[b]--;
        } else {
            s_anim.peak_vel[b] += 0.28f;
            s_anim.peak_h[b] -= s_anim.peak_vel[b];
            if (s_anim.peak_h[b] < s_anim.bar_h[b]) {
                s_anim.peak_h[b] = s_anim.bar_h[b];
                s_anim.peak_vel[b] = 0.0f;
            }
        }
    }

    float t_tgt = (st->timer_total_s > 0)
                      ? (float)(st->timer_total_s - st->timer_remain_s) / (float)st->timer_total_s
                      : 0.0f;
    s_anim.timer_prog = ease_to(s_anim.timer_prog, t_tgt, 0.22f);
    s_anim.rec_prog = ease_to(s_anim.rec_prog, (float)st->rec_percent / 100.0f, 0.28f);
    s_anim.vol_smooth = ease_to(s_anim.vol_smooth, (float)st->volume, 0.30f);

    if (st->mode == UI_MODE_RECORDING) {
        memmove(&s_anim.rec_hist[0], &s_anim.rec_hist[1], sizeof(s_anim.rec_hist) - 1);
        s_anim.rec_hist[sizeof(s_anim.rec_hist) - 1] = st->mic_level;
    }

    int64_t now_ms = esp_timer_get_time() / 1000;
    bool toast_active = (st->toast[0] != '\0' && now_ms < st->toast_until_ms);
    if (toast_active) {
        snprintf(s_anim.last_toast, sizeof(s_anim.last_toast), "%.23s", st->toast);
    }
    s_anim.toast_y = ease_to(s_anim.toast_y, toast_active ? 49.0f : 66.0f, 0.28f);

    /* Compose framebuffer */
    fb_clear();
    int ox = (int)lroundf(s_anim.slide_x);
    if (ox != 0) {
        render_scene(s_anim.prev_theme, s_anim.prev_mode, st, ox - s_anim.slide_dir * OLED_W, frame_tick);
    }
    render_scene(s_anim.cur_theme, s_anim.cur_mode, st, ox, frame_tick);

    /* Global WouoUI sliding toast pill */
    if (s_anim.toast_y < 64.5f && s_anim.last_toast[0] != '\0') {
        int ty = (int)lroundf(s_anim.toast_y);
        int tw = (int)strlen(s_anim.last_toast) * 6 + 12;
        if (tw > OLED_W - 4) tw = OLED_W - 4;
        int tx = (OLED_W - tw) / 2;
        fb_rrect_fill(tx - 1, ty - 1, tw + 2, 15, 5, false);
        fb_rrect_fill(tx, ty, tw, 13, 4, true);
        fb_text(tx + 6, ty + 3, s_anim.last_toast, 1, false);
    }

    oled_flush_diff();
}
