# ESP32-P4 端侧离线抗噪语音交互系统

> 电子科技大学《智能嵌入式系统设计》课程设计 —— **语音交互与嵌入式集成** · 基于 **ESP32-P4-Function-EV-Board (rev v1.3)** + **ESP-SR (`NSNet2` + `VADNet1` + `MultiNet7`)** + **50 FPS 双主题 SSD1306 OLED** + **MFCC 声学特征定量验证**

## 小组成员

| 姓名 | 学号 |
| :--- | :--- |
| **农子琰** | `2025010908006` |
| **张梓瑞** | `2025010907017` |
| **罗子诚** | `2025010908022` |

---

## 核心特性

- **全端侧深度学习抗噪流水线**：`ES8311` 全双工 16 kHz 采集 → `AFE`（`NSNet2` 单麦降噪 + `WebRTC AGC` + `VADNet1_medium` 端点检测，256 ms 预缓存防吞字）→ `MultiNet7` 中文语音识别（VAD 门控 + 800 ms 尾音刷出）。
- **4 音节自定义唤醒词 + 12 类语音指令（73 条拼音容错）**：唤醒词 **“电子科大”**，支持前后鼻音、平翘舌、自然语速尾音截断容错及页面专属短词（避免误触）。
- **双路隔离实时频谱（NS vs RAW）**：进入频谱模式后可语音说 **“开启降噪 / 关闭降噪”** 实时切换 `NSNet2` 降噪频谱与 `RAW` 原始麦频谱对比；**切换 RAW 仅影响频谱与波形可视化，绝不影响 `MultiNet7` 听指令通道**。
- **音乐高灵敏度 256 点 Radix-2 FFT**：16 阶伪对数音乐频段（62.5 Hz–8 kHz）+ `Peak/RMS` 混合池化 + `0 ~ +14.25 dB` 高频斜率补偿 + `RAW +11 dB` 增益对齐。
- **50 FPS 双主题 128×64 OLED 图形引擎**：400 kHz I2C + 120 Hz 面板扫描 + 双缓冲逐页脏区间差分刷新 + WouoUI 水平滑屏；内置 **主题 B（赛博声学仪表）** 与 **主题 C（极简 AI 流体球）**，语音说 **“切换主题”**（或串口按 `m`）无缝切换。
- **PSRAM 2 秒双路 WAV 同步录音 + MFCC 验证套件**：支持一键将板端 `RAW` 与 `NSNet2` 降噪音频封装 44 字节 WAV 头并经 USB 串口 Base64 导出至 PC，配套 Python 工具完成预加重、汉明窗分帧、26 通道梅尔滤波器组及 MFCC 热力图定量分析。

---

## 系统架构与视觉展示

### 总体架构

![系统总体架构](docs/figures/fig1_system_architecture.png)

### 50 FPS 双主题 OLED 界面（支持语音“切换主题”）

![OLED 双主题展示](docs/figures/fig4_oled_dual_themes.png)

### MFCC 算法验证与强噪声抗噪对比（“电子科大”，SNR = 5.0 dB）

![MFCC 抗噪对比](docs/figures/fig3_antinoise_mfcc_comparison.png)

---

## 硬件连接（极简 4 线）

| 硬件 | 连接方式 |
| :--- | :--- |
| **开发板** | ESP32-P4-Function-EV-Board（rev `v1.3`），USB-Serial/JTAG 连接 PC（`COM6`） |
| **麦克风 & 扬声器** | 全部复用板载 `ES8311`（`I2C_NUM_1: GPIO7/8`, `0x18`），无需额外接线 |
| **0.96" 128×64 I2C OLED** | 接 J1 扩展排针：`VDD → 3V3`，`VSS → G`，`SDA → GPIO20`，`SCL → GPIO21`（地址 `0x3C`） |

---

## 语音指令表

| 指令 | 支持表达 | 说明 |
| :--- | :--- | :--- |
| **唤醒词** | `电子科大` | 唤醒 15 秒并语音应答 |
| **打开频谱** | `打开频谱` / `频谱模式` / `打开声谱` | 进入 16 阶实时 FFT 频谱页 |
| **开启/关闭降噪** | `开启降噪` / `关闭降噪` | **频谱模式专属**：在 `NSNet2` 与 `RAW` 频谱间实时对比（不影响听指令） |
| **切换主题** | `切换主题` / `更换主题` / `换个主题` / `切换风格` | 在赛博声学仪表（B）与极简 AI 流体球（C）间无缝滑屏切换 |
| **专注计时** | `开始计时` / `暂停` / `暂停计时` / `继续` / `恢复` | 60 秒专注倒计时（计时页内短词免唤醒直达） |
| **音量控制** | `调大音量` / `调小音量` / `大声一点` / `小声一点` | 动态调节扬声器音量（20% ~ 95%） |
| **返回主页** | `返回主页` / `回到主页` | 返回待机主页 |
| **录制样本** | `录制样本` / `开始录音` | 同步录制 2 秒 `RAW` + `NSNet2` 音频并经串口 Base64 导出 WAV |

> 串口快捷调试键：`1~9, 0`（模拟对应指令）、`m`（切换主题）、`r`（触发 2 秒双路 WAV 录制导出）、`s`（串口 ASCII 频谱）、`i`（重扫 OLED I2C）、`t`（播报测试）、`h`（帮助）。

---

## 快速开始

### 1. 编译与烧录固件（ESP-IDF v5.5.6）

```powershell
# 激活 ESP-IDF v5.5.6 环境后在项目根目录执行
idf.py set-target esp32p4
idf.py build flash monitor -p COM6
```

> `sdkconfig.defaults` 已预设 `CONFIG_ESP32P4_SELECTS_REV_LESS_V3=y`、`CONFIG_ESP32P4_REV_MIN_100=y`（适配 ESP32-P4 rev v1.3）、32 MB 200 MHz HEX PSRAM 与 8 MB `model` 分区。

### 2. 运行 MFCC 算法验证与图表生成

```powershell
# 一键复现离线 MFCC 基准验证（预加重/分帧加窗/梅尔滤波器/热力图与 SNR=5dB 抗噪对比）
python tools/generate_report_assets.py

# 连接 ESP32-P4 后，直接从板端采集 2 秒实机 RAW + NSNet2 音频并生成 MFCC 对比图
python tools/mfcc_analysis.py --port COM6 --record --out-dir mfcc_report_live

# 重新生成提交版 Word (.docx) 实验报告
python tools/build_docx_report.py
```

---

## 实验报告文档

- Markdown 完整版：[docs/基于声学特征分析的抗噪语音交互系统实验报告.md](docs/基于声学特征分析的抗噪语音交互系统实验报告.md)
- Word 提交版：[docs/基于声学特征分析的抗噪语音交互系统实验报告.docx](docs/基于声学特征分析的抗噪语音交互系统实验报告.docx)
