#pragma once

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    PROMPT_BOOT = 0,
    PROMPT_WAKE,
    PROMPT_SPECTRUM,
    PROMPT_TIMER_START,
    PROMPT_TIMER_PAUSE,
    PROMPT_TIMER_DONE,
    PROMPT_VOL_UP,
    PROMPT_VOL_DOWN,
    PROMPT_HOME,
    PROMPT_REC_START,
    PROMPT_REC_DONE,
    PROMPT_NS_ON,
    PROMPT_NS_OFF,
    PROMPT_THEME_B,
    PROMPT_THEME_C,
    PROMPT_COUNT
} voice_prompt_id_t;

void voice_prompts_init(void);
void voice_prompts_play_async(voice_prompt_id_t id);
void voice_prompts_play_sync(voice_prompt_id_t id);

#ifdef __cplusplus
}
#endif
