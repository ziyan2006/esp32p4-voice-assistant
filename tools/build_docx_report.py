#!/usr/bin/env python3
"""
Generate a formatted university-submission-ready Word (.docx) report
with cover page, styled academic tables, equations, and embedded high-DPI figures.
"""
import os
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
PROJ_DIR = os.path.dirname(TOOLS_DIR)
FIG_DIR = os.path.join(PROJ_DIR, "docs", "figures")
OUT_DOCX = os.path.join(PROJ_DIR, "docs", "基于声学特征分析的抗噪语音交互系统实验报告.docx")

NAVY = RGBColor(0x16, 0x35, 0x5E)
BLUE = RGBColor(0x1D, 0x4E, 0xD8)
DARK = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x47, 0x55, 0x69)


def set_run_font(run, cn_font="宋体", en_font="Times New Roman", size_pt=10.5, bold=False, italic=False, color=DARK):
    run.font.name = en_font
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), en_font)
    rFonts.set(qn("w:hAnsi"), en_font)
    rFonts.set(qn("w:eastAsia"), cn_font)
    rFonts.set(qn("w:cs"), en_font)


def set_cell_shading(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tcPr.append(shd)


def set_cell_margins(cell, top=80, bottom=80, left=120, right=120):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for m, val in [("top", top), ("bottom", bottom), ("left", left), ("right", right)]:
        node = OxmlElement(f"w:{m}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def set_table_borders(table, border_color="CBD5E1"):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="10" w:space="0" w:color="16355E"/>'
        f'<w:bottom w:val="single" w:sz="10" w:space="0" w:color="16355E"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_color}"/>'
        f'<w:left w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def add_page_number_field(run):
    fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instrText = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGE </w:instrText>' % nsdecls("w"))
    fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fldChar3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def add_heading_1(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pBdr = parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="16355E"/></w:pBdr>')
    pPr.append(pBdr)
    r = p.add_run(text)
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=14, bold=True, color=NAVY)
    return p


def add_heading_2(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=11.5, bold=True, color=BLUE)
    return p


def add_body(doc, text, bold_prefix=None, indent=True, space_after=5):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.32
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    if indent:
        p.paragraph_format.first_line_indent = Cm(0.74)
    if bold_prefix:
        r0 = p.add_run(bold_prefix)
        set_run_font(r0, cn_font="微软雅黑", en_font="Segoe UI", size_pt=10.5, bold=True, color=DARK)
    r = p.add_run(text)
    set_run_font(r, cn_font="宋体", en_font="Times New Roman", size_pt=10.5, bold=False, color=DARK)
    return p


def add_bullet(doc, bold_prefix, text):
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.3
    p.paragraph_format.left_indent = Cm(0.75)
    p.paragraph_format.first_line_indent = Cm(-0.35)
    p.paragraph_format.space_after = Pt(3.5)
    rb = p.add_run("• ")
    set_run_font(rb, cn_font="微软雅黑", en_font="Segoe UI", size_pt=10.5, bold=True, color=BLUE)
    if bold_prefix:
        r0 = p.add_run(bold_prefix)
        set_run_font(r0, cn_font="微软雅黑", en_font="Segoe UI", size_pt=10.2, bold=True, color=DARK)
    r1 = p.add_run(text)
    set_run_font(r1, cn_font="宋体", en_font="Times New Roman", size_pt=10.2, bold=False, color=DARK)
    return p


def add_callout(doc, lines, mono=False):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl.columns[0].width = Inches(6.1)
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.1)
    set_cell_shading(cell, "F1F5F9")
    set_cell_margins(cell, top=100, bottom=100, left=180, right=140)
    tcPr = cell._tc.get_or_add_tcPr()
    tcBorders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:left w:val="single" w:sz="20" w:space="0" w:color="2563EB"/>'
        f'<w:top w:val="none"/><w:right w:val="none"/><w:bottom w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(tcBorders)
    for i, line in enumerate(lines):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.paragraph_format.line_spacing = 1.22
        p.paragraph_format.space_after = Pt(2 if i < len(lines) - 1 else 0)
        r = p.add_run(line)
        if mono:
            set_run_font(r, cn_font="微软雅黑", en_font="Consolas", size_pt=9.0, color=DARK)
        else:
            set_run_font(r, cn_font="微软雅黑", en_font="Cambria Math", size_pt=9.8, color=NAVY)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(3)


def add_styled_table(doc, headers, rows, col_widths_in, center_cols=None):
    center_cols = set(center_cols or [])
    tbl = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    set_table_borders(tbl)

    # Header row
    hdr_row = tbl.rows[0]
    trPr = hdr_row._tr.get_or_add_trPr()
    trPr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    for j, h in enumerate(headers):
        cell = hdr_row.cells[j]
        cell.width = Inches(col_widths_in[j])
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        set_cell_shading(cell, "16355E")
        set_cell_margins(cell, top=90, bottom=90, left=90, right=90)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(h)
        set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=9.3, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))

    for i, row_data in enumerate(rows):
        row = tbl.rows[i + 1]
        bg = "F8FAFC" if i % 2 == 1 else "FFFFFF"
        for j, val in enumerate(row_data):
            cell = row.cells[j]
            cell.width = Inches(col_widths_in[j])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_shading(cell, bg)
            set_cell_margins(cell, top=70, bottom=70, left=85, right=85)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if j in center_cols else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.line_spacing = 1.18
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(val)
            set_run_font(r, cn_font="宋体", en_font="Times New Roman", size_pt=9.0,
                         bold=(j == 0), color=DARK)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(3)
    return tbl


def add_figure(doc, filename, caption, width_in=6.15):
    path = os.path.join(FIG_DIR, filename)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(path, width=Inches(width_in))

    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.space_after = Pt(8)
    r = cap.add_run(caption)
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=9.0, bold=False, color=MUTED)


def build_report():
    doc = Document()

    # Page setup: A4 with balanced 2.3cm margins
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.top_margin = Cm(2.3)
    sec.bottom_margin = Cm(2.3)
    sec.left_margin = Cm(2.4)
    sec.right_margin = Cm(2.4)
    sec.different_first_page_header_footer = True

    # Running Header & Footer (pages 2+)
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hr = hp.add_run("电子科技大学《智能嵌入式系统设计》课程设计报告  |  语音交互与嵌入式集成（ESP32-P4）")
    set_run_font(hr, cn_font="微软雅黑", en_font="Segoe UI", size_pt=8.5, color=MUTED)

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr1 = fp.add_run("第 ")
    set_run_font(fr1, cn_font="宋体", en_font="Times New Roman", size_pt=9.0, color=MUTED)
    fr_num = fp.add_run()
    set_run_font(fr_num, cn_font="宋体", en_font="Times New Roman", size_pt=9.0, color=MUTED)
    add_page_number_field(fr_num)
    fr2 = fp.add_run(" 页")
    set_run_font(fr2, cn_font="宋体", en_font="Times New Roman", size_pt=9.0, color=MUTED)

    # ==================== COVER PAGE ====================
    p_uni = doc.add_paragraph()
    p_uni.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_uni.paragraph_format.space_before = Pt(34)
    p_uni.paragraph_format.space_after = Pt(6)
    r = p_uni.add_run("电 子 科 技 大 学")
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=22, bold=True, color=NAVY)

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(36)
    r = p_sub.add_run("UNIVERSITY OF ELECTRONIC SCIENCE AND TECHNOLOGY OF CHINA")
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=9.5, bold=False, color=MUTED)

    p_tag = doc.add_paragraph()
    p_tag.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_tag.paragraph_format.space_after = Pt(12)
    r = p_tag.add_run("《智能嵌入式系统设计》课程设计报告")
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=14, bold=True, color=BLUE)

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(8)
    r = p_title.add_run("语音交互与嵌入式集成")
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=22, bold=True, color=DARK)

    p_title2 = doc.add_paragraph()
    p_title2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title2.paragraph_format.space_after = Pt(32)
    r = p_title2.add_run("基于声学特征分析的 ESP32-P4 端侧离线抗噪语音交互系统与 MFCC 算法验证")
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=11.5, bold=False, color=MUTED)

    # Team & Meta Table on Cover
    cover_rows = [
        ["成员 1", "农子琰", "2025010908006"],
        ["成员 2", "张梓瑞", "2025010907017"],
        ["成员 3", "罗子诚", "2025010908022"],
    ]
    add_styled_table(doc, ["角色", "姓名", "学号"], cover_rows, [1.5, 2.0, 2.6], center_cols=[0, 1, 2])

    meta_rows = [
        ["课程名称", "智能嵌入式系统设计"],
        ["课设名称", "语音交互与嵌入式集成"],
        ["具体课题", "基于声学特征分析的抗噪语音交互系统"],
        ["硬件平台", "ESP32-P4-Function-EV-Board (rev v1.3)、ES8311、128×64 SSD1306 OLED"],
        ["软件框架", "ESP-IDF v5.5.6 · ESP-SR v2.6.2 (NSNet2 + VADNet1 + MultiNet7) · Python 3.12"],
        ["唤醒词设置", "电子科大（4 音节自定义唤醒词，支持 12 类指令 / 73 条容错短语）"],
        ["开源仓库", "https://github.com/ziyan2006/esp32p4-voice-assistant"],
    ]
    add_styled_table(doc, ["项目属性", "配置与说明"], meta_rows, [1.6, 4.5], center_cols=[0])

    p_date = doc.add_paragraph()
    p_date.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_date.paragraph_format.space_before = Pt(20)
    r = p_date.add_run("2026 年 12 月  ·  中国 · 成都")
    set_run_font(r, cn_font="微软雅黑", en_font="Segoe UI", size_pt=11, color=MUTED)

    doc.add_page_break()

    # ==================== ABSTRACT ====================
    add_heading_1(doc, "摘要")
    add_body(
        doc,
        "针对电子竞赛现场及工业环境中普遍存在空调风机轰鸣、设备工频嗡声与人群交谈混响等强背景噪声，导致传统离线语音模块误唤醒率高、识别率骤降的实际痛点，本小组基于 ESP32-P4-Function-EV-Board（芯片修订版 v1.3）设计并实现了一套全端侧离线抗噪语音交互终端，同时完成了完整的 MFCC（梅尔频率倒谱系数）声学特征提取与抗噪定量验证。"
    )
    add_body(
        doc,
        "系统采用 ESP-IDF v5.5.6 与 ESP-SR v2.6.2，在 360 MHz 双核 RISC-V 处理器上构建了“ES8311 全双工 16 kHz 采集 → AFE 深度学习抗噪前端（NSNet2 单麦降噪 + WebRTC AGC + VADNet1_medium 端点检测）→ MultiNet7 中文识别引擎”的实时流水线，支持 4 音节自定义唤醒词“电子科大”及 12 类核心语音指令（内置 73 条多音近容错映射）。在此基础上，实现了双路频谱隔离（频谱模式支持语音切换 NS 降噪流与 RAW 原始麦流对比，且不影响听指令通道）、50 FPS 双主题 128×64 OLED 图形交互（赛博声学仪表 + 极简 AI 流体球，支持“切换主题”无缝滑屏切换）、15 条离线中文语音播报及声学防自激保护，以及 PSRAM 2 秒双路同步 WAV 录音与串口无损导出。"
    )
    add_body(
        doc,
        "离线 MFCC 算法验证严格遵循课程公式实现了预加重（α = 0.97）、25 ms/10 ms 汉明窗分帧、512 点 FFT、26 通道梅尔三角滤波器组与 13 维 DCT 倒谱提取。针对“电子科大”唤醒词在 5.0 dB 复合环境底噪下的对比实验表明：预加重使高频/低频能量比提升 +11.55 dB；谱降噪后语音段信噪比由 5.00 dB 提升至 10.41 dB（+5.41 dB），静默段底噪衰减达 -21.93 dB，语音段 12 维 MFCC（C1~C12）与纯净参考特征的余弦相似度由 0.5517 提升至 0.7431，欧氏距离误差由 8.972 降至 7.185，从声学特征层面定量证实了抗噪前端对离线语音系统鲁棒性的显著提升。"
    )
    add_body(
        doc,
        "ESP32-P4；端侧抗噪语音交互；NSNet2；MultiNet7；MFCC 声学特征；50 FPS 双主题 OLED",
        bold_prefix="关键词：",
        indent=False,
        space_after=8,
    )

    # ==================== SECTION 1 ====================
    add_heading_1(doc, "1. 项目背景与任务需求分析")
    add_heading_2(doc, "1.1 课程任务要求（对应课程 PPT 案例 1 · 第 42 页）")
    add_body(
        doc,
        "在电子竞赛答辩现场或工业厂房中，麦克风采集的语音往往混杂风机、电源工频及人群交谈等复杂背景噪声。围绕《智能嵌入式系统设计》课程“语音交互与嵌入式集成”课设任务要求，本系统需实现三大核心目标：（1）构建一套能在嘈杂环境下离线稳定工作的抗噪语音控制系统；（2）配置 3~4 音节自定义唤醒词（采用 4 音节“电子科大”以显著降低短词误触发率）；（3）完成独立的 MFCC 声学特征验证报告，涵盖 WAV 音频读取、预加重、分帧加窗、梅尔滤波器组、MFCC 热力图绘制及抗噪效果测试。"
    )

    add_heading_2(doc, "1.2 端侧神经网络方案与传统模块方案对比")
    add_body(
        doc,
        "传统方案通常采用外挂串口离线模块（如 HLK-V20、SU-03T）配合 STM32 单片机。此类方案虽开发门槛低，但语音芯片内部黑盒化，既无法导出降噪前后音频对比，也无法精细调优 VAD 端点检测门限与声学容错词表。本小组选用 ESP32-P4-Function-EV-Board，在保持极简接线（仅额外连接 1 块 4 线 I2C OLED）的前提下，实现了全端侧白盒可控的抗噪语音交互系统："
    )
    add_styled_table(
        doc,
        ["对比维度", "传统串口模块方案 (HLK-V20 / SU-03T + STM32)", "本系统端侧方案 (ESP32-P4 + ESP-SR)"],
        [
            ["算力与存储", "外挂专用语音芯片 + 低主频 MCU", "360 MHz 双核 RISC-V + 32 MB PSRAM + 16 MB Flash"],
            ["抗噪前端", "厂商固件黑盒，不可观测与调节", "开源可配 AFE：NSNet2 神经降噪 + WebRTC AGC + VADNet1"],
            ["指令与容错", "依赖厂商在线平台重新打包烧录", "代码级热注册 MultiNet7 词表（12 类指令 / 73 条拼音容错）"],
            ["验证可观测性", "无法获取内部降噪前后的 PCM 流", "OLED 实时切换 NS/RAW 频谱对比 + PSRAM 双路 WAV 导出"],
            ["交互体验", "串口打印或简单指示灯", "50 FPS 双主题 SSD1306 图形动画 + 15 条离线中文语音播报"],
        ],
        [1.15, 2.35, 2.6],
        center_cols=[0],
    )

    # ==================== SECTION 2 ====================
    add_heading_1(doc, "2. 系统总体架构与硬件设计")
    add_heading_2(doc, "2.1 系统总体架构")
    add_body(
        doc,
        "系统按数据流与实时性要求划分为四个逻辑层：硬件感知与交互外设层、ESP32-P4 Core 1 端侧抗噪与识别引擎层、Core 0 实时交互调度与 50 FPS 双主题 OLED 渲染层，以及 PC 端 MFCC 声学特征验证层，如图 1 所示。"
    )
    add_figure(doc, "fig1_system_architecture.png", "图 1  ESP32-P4 端侧离线抗噪语音交互系统总体架构与数据流图")

    add_heading_2(doc, "2.2 硬件配置与接线规范")
    add_styled_table(
        doc,
        ["硬件模块", "型号 / 规格", "接口与引脚定义", "运行参数"],
        [
            ["核心主控", "ESP32-P4-Function-EV-Board (v1.3)", "40 MHz 晶振，原生 USB-Serial/JTAG", "360 MHz 双核，16 MB QIO Flash，32 MB HEX PSRAM"],
            ["音频编解码器", "板载 ES8311 + 全向麦 + 扬声器", "板载 I2S + I2C_NUM_1 (GPIO7/8, 0x18)", "16 kHz / 16-bit 单声道全双工，麦增益 30 dB，默认音量 72%"],
            ["OLED 显示屏", "0.96\" 128×64 I2C (SSD1306)", "J1 排针：VDD→3V3、VSS→G、SDA→20、SCL→21", "I2C_NUM_AUTO 自动总线，0x3C，400 kHz，120 Hz 扫描"],
        ],
        [1.05, 1.65, 1.75, 1.65],
        center_cols=[0],
    )

    add_heading_2(doc, "2.3 Flash 分区表与双核 FreeRTOS 任务调度")
    add_body(
        doc,
        "为容纳 3.31 MB 量化模型文件 srmodels.bin（含 fst、mn7_cn、nsnet2、vadnet1_medium）与 15 条嵌入式中文 PCM 提示音，系统在 16 MB Flash 中定制 partitions.csv（nvs 24 KB、phy_init 4 KB、factory 应用分区 3 MB、model SPIFFS 模型分区 8 MB），并利用双核亲和性绑定隔离音频计算与图形渲染负载："
    )
    add_styled_table(
        doc,
        ["任务名称", "绑定核心", "优先级", "栈大小", "核心职责"],
        [
            ["audio_feed", "Core 0", "6", "4096 B", "实时读取 ES8311 麦克风帧，播报期送零防自激，推送 RAW 快照与录音缓冲"],
            ["sr_detect + AFE", "Core 1", "5", "8192 B", "NSNet2 → AGC → VADNet1 推理、VAD 门控 MultiNet7 解码、256 点 FFT 频谱计算"],
            ["oled_50fps", "Core 0", "4", "4096 B", "vTaskDelayUntil(20 ms) 锁帧 50 FPS，执行双缓冲脏区间差分 I2C 刷新"],
            ["prompt_play", "Core 0", "4", "4096 B", "异步中文语音播报队列，32 ms 分块播放并附加 180 ms 声学尾音门限"],
            ["ui_console", "Core 0", "3", "4096 B", "15 s 唤醒超时、倒计时维护、PSRAM 双路 WAV Base64 导出与串口快捷调试"],
        ],
        [1.15, 0.72, 0.58, 0.72, 2.93],
        center_cols=[1, 2, 3],
    )

    # ==================== SECTION 3 ====================
    add_heading_1(doc, "3. 核心算法与端侧抗噪语音系统实现")
    add_heading_2(doc, "3.1 AFE 端侧深度学习抗噪流水线")
    add_body(
        doc,
        "系统在 Core 1 上初始化单麦高性能 AFE 流水线（AFE_TYPE_VC、AFE_MODE_HIGH_PERF），音频帧依次流经 NSNet2 神经网络单麦降噪、WebRTC 自动增益控制（AGC）与 VADNet1_medium 神经网络端点检测。为兼顾抗噪能力与完整音节保留，实机调定关键参数：VAD_MODE_1、最小语音时长 vad_min_speech_ms = 128 ms、最小静音间隔 vad_min_noise_ms = 600 ms，以及 vad_delay_ms = 256 ms（在语音触发瞬间通过 res->vad_cache 回填前 256 ms 历史音频，防止首音节截断）。"
    )

    add_heading_2(doc, "3.2 VAD 门控 MultiNet7 识别引擎与 12 类中文指令设计")
    add_body(
        doc,
        "针对 MultiNet7 存在 5.76 s 固定内部解码窗口超时的特性，系统摒弃静默期持续送帧做法，设计了 VAD 门控送帧与 800 ms（25 帧）尾音刷出状态机：仅在语音起止区间向 CTC 解码器喂入数据并在超时未匹配时自动打印 raw_pinyin 诊断日志。系统共加载 12 类指令、73 条拼音映射（阈值 0.18），结合页面作用域隔离与免重复唤醒直达机制，在强噪声与自然语速下实现了高命中与低误触平衡："
    )
    add_styled_table(
        doc,
        ["ID", "语音指令", "支持表达与典型容错拼音", "作用域与功能说明"],
        [
            ["1", "电子科大", "dian zi ke da（4 音节唤醒词）", "全局唤醒 15 秒并语音回应"],
            ["2", "打开频谱", "打开频谱 / 频谱模式 / 打开声谱 (pin/ping)", "进入 16 阶实时 FFT 频谱页"],
            ["3", "开始计时", "开始计时 / 打开计时 / 继续计时 (shi/si)", "启动/恢复 60 秒专注倒计时"],
            ["4", "暂停计时", "暂停 / 暂停计时 / 停止计时 (zan/zhan/dan)", "仅计时页生效，免唤醒直达"],
            ["5", "调大音量", "调大音量 / 增大音量 / 大声一点 (yin/ying, l/n)", "ES8311 输出音量 +10%（上限 95%）"],
            ["6", "调小音量", "调小音量 / 减小音量 / 小声一点", "ES8311 输出音量 -10%（下限 20%）"],
            ["7", "返回主页", "返回主页 / 回到主页", "唤醒态或频谱/计时页免唤醒直达"],
            ["8", "录制样本", "录制样本 / 开始录音", "PSRAM 同步录 2 s RAW+NS 并导出 WAV"],
            ["9", "开启降噪", "开启降噪 / 打开降噪 (zao/zhao)", "仅频谱页生效：频谱切为 NSNet2 降噪流"],
            ["10", "关闭降噪", "关闭降噪 / 关掉降噪 (zao/zhao)", "仅频谱页生效：频谱切为 RAW（不影响听指令）"],
            ["11", "继续计时", "继续 / 开始 / 恢复 / 恢复计时 (xu/qu/shu)", "仅计时页生效，免唤醒恢复倒计时"],
            ["12", "切换主题", "切换主题 / 更换主题 / 换个主题 / 切换风格", "全局/子页直达，切换 CYBER ↔ AI ORB"],
        ],
        [0.42, 0.92, 2.48, 2.28],
        center_cols=[0],
    )

    add_heading_2(doc, "3.3 双路频谱隔离、音乐高灵敏度 FFT 与全双工防自激")
    add_bullet(
        doc,
        "控制面与显示面双路隔离：",
        "MultiNet7 语音识别通道始终固定消费 AFE NSNet2 降噪输出 res->data；而频谱柱与示波器波形依据原子变量 s_spectrum_ns_on 独立切换 res->data（NS）或原始麦快照 s_latest_raw_pcm（RAW）。用户在频谱页说“关闭降噪”观察真实环境底噪时，听指令抗噪性能零损失。"
    )
    add_bullet(
        doc,
        "音乐高灵敏度 256 点 Radix-2 FFT：",
        "采用汉宁窗加权并划分为 16 阶伪对数音乐频段（62.5 Hz ~ 8 kHz）；使用 0.55·Peak + 0.45·RMS 混合池化保留窄带乐器谐波；叠加 0 ~ +14.25 dB 高频斜率补偿抵消 1/f 滚降，并在 RAW 模式下额外施加 +11 dB 增益补偿以对齐 WebRTC AGC 增益差。"
    )
    add_bullet(
        doc,
        "防回声自激与 PSRAM 双路录音：",
        "播报 15 条内置中文 PCM 提示音期间向 AFE 送零并保持 180 ms 声学尾音门限，彻底消除板载扬声器回声自触发；PSRAM 内预分配 2×64 KB 缓冲区同步捕获 2 秒 RAW 与 NSNet2 音频，加装 44 字节 WAV 头后经 Base64 分块无损回传至 PC。"
    )

    # ==================== SECTION 4 ====================
    add_heading_1(doc, "4. 50 FPS 双主题 OLED 图形交互引擎设计")
    add_body(
        doc,
        "为在 128×64 单色 OLED 上获得丝滑流畅的视觉反馈，驱动层将 I2C 速率提升至 400 kHz（带 250 kHz / 100 kHz 自动回退），配置 SSD1306 寄存器 0xD5 0xF0 使面板扫描率达约 120 Hz，并实现双缓冲逐页脏区间差分刷新（仅传输每页内发生像素变化的最小列区间 [col_min, col_max]，显著降低总线开销）。交互层借鉴 WouoUI 指数缓动过渡思路，完整实现了两套可语音实时切换的 50 FPS 主题界面（如图 4 所示）："
    )
    add_bullet(
        doc,
        "主题 B（UI_THEME_CYBER · 赛博声学仪表，开机默认）：",
        "融合实时 64 点声波示波器、18 段 VU 峰值表、旋转声学雷达、左侧 dB 刻度尺分段 LED 频谱（带重力阻尼峰标）以及圆形计时仪表盘，突出声学工程仪器质感。"
    )
    add_bullet(
        doc,
        "主题 C（UI_THEME_ORB · 极简 AI 流体球）：",
        "利用 4×4 Bayer 有序抖动在单色屏上模拟灰度层次，构建呼吸流体球与双星环绕轨道、随音量膨胀的三层旋转 Siri 声波花瓣、抖动山脊轮廓频谱及 30 颗 Nothing OS 风格点阵计时环。"
    )
    add_figure(doc, "fig4_oled_dual_themes.png", "图 4  128×64 OLED 双主题 1:1 单色像素帧缓冲展示（上：主题 B 赛博声学仪表；下：主题 C 极简 AI 流体球）")

    # ==================== SECTION 5 ====================
    add_heading_1(doc, "5. MFCC 声学特征算法验证与抗噪对比实验")
    add_heading_2(doc, "5.1 MFCC 数学原理与实现流程")
    add_body(
        doc,
        "依据课程 PPT 第 34–41 页的声学特征推导，小组编写了独立工具 tools/mfcc_analysis.py 与批量验证脚本 tools/generate_report_assets.py，对 16 kHz / 16-bit 单声道 WAV 执行标准五步 MFCC 特征提取："
    )
    add_callout(
        doc,
        [
            "① 一阶高通预加重：  y[n] = x[n] − 0.97 · x[n−1]   （补偿高频声门辐射滚降，拉平频谱）",
            "② 分帧与汉明窗：    帧长 25 ms (N = 400)，帧移 10 ms (H = 160)，w[n] = 0.54 − 0.46 cos(2πn/(N−1))",
            "③ FFT 功率谱：      N_FFT = 512 点实数 FFT，P[k] = (1 / N_FFT) · |FFT(y_win[n])|²",
            "④ 梅尔三角滤波器组：Mel(f) = 2595 · log10(1 + f / 700)，0 ~ 8000 Hz 构造 26 组非线性三角滤波器",
            "⑤ 对数与 DCT 变换： 对 26 维梅尔能量取对数并执行 Type-II DCT，提取 C1 ~ C12 共 12 维声纹倒谱特征",
        ],
        mono=False,
    )

    add_heading_2(doc, "5.2 实验样本配置与 MFCC 阶段性验证")
    add_body(
        doc,
        "本实验采用 16 kHz / 16-bit 单声道、时长 2.00 s（32,000 点，共 199 帧）的 4 音节唤醒词“电子科大”标准 WAV 样本（docs/samples/dianzikeda_clean.wav）。为定量评估恶劣声学环境下的特征退化与降噪恢复效果，在纯净语音上叠加模拟竞赛/工业现场的复合底噪（1/f 风机粉红噪声 + 100/200/300 Hz 工频设备嗡声 + 300~1800 Hz 人群交谈底噪），精确控制有效语音段输入信噪比 SNR = 5.00 dB，随后执行决策导向维纳谱降噪处理并逐帧比对 MFCC。此外，使用同一套工具连接 ESP32-P4 串口执行 python tools/mfcc_analysis.py --port COM6 --record 即可直接采集板端 2 秒实机 RAW + NSNet2 音频并一键重绘热力图。"
    )
    add_figure(doc, "fig2_mfcc_pipeline.png", "图 2  “电子科大”唤醒词 WAV 的 MFCC 全流程阶段性验证（预加重、汉明窗分帧、26 通道梅尔滤波器组与热力图）")
    add_body(
        doc,
        "由图 2 可见：（a）预加重使 2~7.5 kHz 高频段与 0.1~1 kHz 低频段的功率比由 -16.43 dB 提升至 -4.88 dB（净增益 +11.55 dB），清晰凸显清辅音高频信息；（b）第 51 帧加汉明窗后帧边界平滑归零，有效遏制了截断频谱泄露；（c）26 通道梅尔滤波器组呈现典型的“低频密集、高频稀疏”仿生听觉特性；（d）MFCC 热力图在 0.45 s ~ 1.30 s 区间清晰刻画出“电-子-科-大”四个音节的时频纹理跃迁。"
    )

    add_heading_2(doc, "5.3 强噪声环境抗噪前后对比与定量评估")
    add_figure(doc, "fig3_antinoise_mfcc_comparison.png", "图 3  SNR = 5.0 dB 强环境底噪下，纯净参考、含噪原始输入与降噪输出的波形、Log-Mel 语谱及 MFCC 热力图对比")
    add_styled_table(
        doc,
        ["定量评估指标", "含噪原始输入 (RAW)", "抗噪处理后 (Denoised)", "改善效果与物理意义"],
        [
            ["语音段信噪比 (Speech SNR)", "5.00 dB", "10.41 dB", "提升 +5.41 dB，有效语音轮廓凸显"],
            ["全段信噪比 (Full-Clip SNR)", "0.16 dB", "10.13 dB", "提升 +9.97 dB，整体信噪比大幅改善"],
            ["静默段底噪均方根电平", "-22.87 dBFS", "-44.80 dBFS", "静默底噪抑制 -21.93 dB，大幅降低 VAD 误触发"],
            ["语音段 MFCC 余弦相似度 (vs Clean)", "0.5517", "0.7431", "提升 +0.1914（相对 +34.7%），声纹方向高度还原"],
            ["语音段 MFCC 欧氏距离误差 (L2)", "8.972", "7.185", "倒谱特征失真降低 19.9%，识别鲁棒性显著增强"],
        ],
        [2.05, 1.15, 1.25, 1.65],
        center_cols=[1, 2],
    )
    add_body(
        doc,
        "实验数据定量证实：未降噪时，Log-Mel 语谱图在非语音时段被亮黄色底噪完全掩埋，语音段 MFCC 特征余弦相似度跌至 0.5517；经过抗噪处理后，静默段底噪能量压低 21.93 dB，语音起止边界锐利清晰，C1~C6 主共振峰倒谱纹理得以显著恢复，与 ESP32-P4 板端启用 AFE NSNet2 后嘈杂环境唤醒率与命令命中率显著提高的实机表现完全一致。"
    )

    # ==================== SECTION 6 ====================
    add_heading_1(doc, "6. 工程调试实录、问题排查与系统优化")
    add_bullet(
        doc,
        "ESP32-P4 rev v1.3 芯片版本适配：",
        "ESP-IDF v5.5.6 默认面向 P4 ≥ v3.1 构建。通过在 sdkconfig.defaults 显式启用 CONFIG_ESP32P4_SELECTS_REV_LESS_V3=y 与 CONFIG_ESP32P4_REV_MIN_100=y，引导 esp-sr v2.6.2 自动链接 lib/esp32p4_less_v3 库，实现 360 MHz + 200 MHz HEX PSRAM 零报错稳定运行。"
    )
    add_bullet(
        doc,
        "MultiNet7 空指针崩溃排查（Instruction access fault）：",
        "初版固件在调用 s_multinet->switch_loader_mode() 时因 mn7_cn 该可选指针为 NULL 触发 Core 0 Panic（MEPC=0x0）。通过对所有可选接口增加空指针检查彻底修复。"
    )
    add_bullet(
        doc,
        "BSP I2C 端口冲突与外接 OLED 排查：",
        "板载 ES8311 已占用 I2C_NUM_1，直接申请固定端口号导致初始化冲突。修改为 I2C_NUM_AUTO 动态分配并增加 SDA/SCL 交叉自动扫描，精准定位出首块损坏 OLED 模组，更换后立即在 0x3C @ 400 kHz 点亮。"
    )
    add_bullet(
        doc,
        "基于实机 raw_pinyin 日志的语音识别调优：",
        "实测初期“暂停计时”“继续”等词易漏检。通过串口抓取原始拼音输出（如 dan ting ji、zhan ping），定位到 VAD_MODE_2 与 400 ms 尾静音过严导致轻声尾音被提前截断。放宽至 VAD_MODE_1 + 600 ms 尾静音 + 256 ms 预缓存，并补充 73 条多音近容错与计时模式专属短词（暂停/继续/恢复），实机识别体验大幅跃升。"
    )
    add_bullet(
        doc,
        "RAW 原生频谱音乐灵敏度提升：",
        "发现关闭频谱降噪后因缺少 WebRTC AGC 增益及音乐高频 1/f 衰减导致频谱柱偏矮。引入 RAW +11 dB 增益对齐、Peak/RMS 混合能量池化与 0 ~ +14.25 dB 高频倾斜补偿后，人声与音乐频谱律动均饱满灵敏。"
    )

    # ==================== SECTION 7 ====================
    add_heading_1(doc, "7. 实机功能验收、团队分工与总结展望")
    add_heading_2(doc, "7.1 实机功能测试验收表")
    add_styled_table(
        doc,
        ["验收项目", "测试方法与现象描述", "结论"],
        [
            ["系统启动与模型自检", "成功加载 3.31 MB srmodels.bin（NSNet2 + VADNet1 + MultiNet7），73 条短语就绪并播报开机音", "通过"],
            ["4 音节唤醒词识别", "说“电子科大”即刻进入 15 秒唤醒态并语音应答，OLED 切至雷达 / 声波花瓣监听动效", "通过"],
            ["频谱双路降噪切换", "频谱页内交替说“关闭降噪 / 开启降噪”，右上角切 RAW/NS 且底噪变化直观，听指令不受影响", "通过"],
            ["专注计时与短词控制", "“开始计时”启动 60 秒倒计时，页内直接说“暂停/继续/恢复”即时响应，计时结束自动播报", "通过"],
            ["音量调节与防自激", "“调大音量 / 调小音量”动态调节 ES8311（20%~95%），高音量播报期间无回声自触发误唤醒", "通过"],
            ["50 FPS 双主题切换", "说“切换主题”或串口按 m，以 WouoUI 水平滑屏在赛博仪表与 AI 流体球间流畅切换并播报", "通过"],
            ["双路 WAV 采集与 MFCC", "支持 PSRAM 2 秒 RAW+NS 同步录制与 Base64 导出，Python 工具输出全套 MFCC 图表与量化指标", "通过"],
        ],
        [1.45, 4.05, 0.6],
        center_cols=[0, 2],
    )

    add_heading_2(doc, "7.2 小组成员分工")
    add_styled_table(
        doc,
        ["姓名", "学号", "主要负责任务"],
        [
            ["农子琰", "2025010908006", "ESP-IDF v5.5.6 环境搭建、ESP32-P4 v1.3 底层适配、ESP-SR AFE/MultiNet7 核心固件架构与 Git 仓库维护"],
            ["张梓瑞", "2025010907017", "ES8311/OLED 硬件外设联调、音乐高灵敏度 FFT 频谱调优、50 FPS 双主题 OLED 渲染引擎与实机语音容错测试"],
            ["罗子诚", "2025010908022", "MFCC 声学特征 Python 算法验证、强噪声定量对比实验与热力图绘制、中文提示音素材整理与实验报告撰写"],
        ],
        [0.95, 1.35, 3.8],
        center_cols=[0, 1],
    )

    add_heading_2(doc, "7.3 总结与未来展望")
    add_body(
        doc,
        "本小组依托 ESP32-P4-Function-EV-Board 完成了从端侧深度学习抗噪流水线、自定义 4 音节中文离线唤醒与多指令状态机、50 FPS 双主题 SSD1306 图形引擎到 MFCC 声学特征定量验证的完整工程闭环。离线与实机测试充分验证了前端降噪对强噪声下声学特征保真度与语音控制稳定性的关键价值。未来可结合课程 PPT 案例 3 进一步外接双 INMP441 数字麦克风阵列，在 ESP32-P4 上实现 GCC-PHAT 声源定位（DOA）与延时求和波束成形，并叠加轻量级声纹确认以拓展更复杂的多人嘈杂交互场景。"
    )

    add_callout(
        doc,
        [
            "项目一键复现与板端实测命令：",
            "  1) 编译烧录固件：idf.py set-target esp32p4 && idf.py build flash monitor -p COM6",
            "  2) 生成基准音频与报告图表：python tools/generate_report_assets.py",
            "  3) 板端实时采录 2 s RAW+NSNet2 音频并绘制实机 MFCC 对比图：",
            "     python tools/mfcc_analysis.py --port COM6 --record --out-dir mfcc_report_live",
        ],
        mono=True,
    )

    doc.save(OUT_DOCX)
    print(f"[DOCX] Saved {OUT_DOCX} ({os.path.getsize(OUT_DOCX)} bytes)")


if __name__ == "__main__":
    build_report()
