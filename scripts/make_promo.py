import os
from PIL import Image, ImageDraw, ImageFont
import qrcode

SANS_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"
SANS_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
if not os.path.exists(SANS_R):
    SANS_R = SANS_B

W, H = 1080, 1440
BG1 = (10, 20, 36)
BG2 = (16, 42, 70)
ACC = (0, 196, 255)
TXT = (240, 246, 252)
MUT = (150, 170, 190)

img = Image.new("RGBA", (W, H), BG1+(255,))
overlay = Image.new("RGBA", (W, H), (0,0,0,0))
do = ImageDraw.Draw(overlay)
d = ImageDraw.Draw(img)

# 竖向渐变
for y in range(H):
    t = y / H
    c = tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3))
    d.line([(0, y), (W, y)], fill=c)

# 网格
for x in range(0, W, 60):
    d.line([(x, 0), (x, H)], fill=(255, 255, 255, 14))
for y in range(0, H, 60):
    d.line([(0, y), (W, y)], fill=(255, 255, 255, 14))

def font(sz, bold=True):
    return ImageFont.truetype(SANS_B if bold else SANS_R, sz)

# 顶部标签
d.rounded_rectangle([72, 96, 340, 156], radius=30, fill=(0, 196, 255))
d.text((96, 108), "工程师自建", font=font(30), fill=(8, 18, 32))

# 主标题
d.text((72, 200), "工书库", font=font(132), fill=TXT)
d.text((72, 350), "工业说明书直取", font=font(76), fill=TXT)

# 分隔线
d.line([(72, 470), (1008, 470)], fill=(255, 255, 255, 40), width=2)

# 三个数据
stats = [("28,000+", "份说明书"), ("270+", "个品牌"), ("6", "大类资料")]
x = 72
for num, label in stats:
    d.text((x, 512), num, font=font(62), fill=ACC)
    d.text((x, 592), label, font=font(34, False), fill=MUT)
    x += 320

# 说明
lines = [
    "西门子 G120 · 三菱 FX5U · 丹佛斯 FC302",
    "输型号直接出结果，能在线看就直接看，",
    "不能看的，给厂商原厂下载入口。",
]
y = 700
for ln in lines:
    d.text((72, y), ln, font=font(34, False), fill=(210, 224, 236))
    y += 60

# 能力标签
tags = ["按型号搜", "在线预览", "原厂直链", "手机可看", "免费无广告"]
tx, ty = 72, 920
for t in tags:
    w = d.textlength(t, font=font(30, False)) + 44
    if tx + w > 1008:
        tx, ty = 72, ty + 66
    d.rounded_rectangle([tx, ty, tx + w, ty + 56], radius=28, fill=(20, 44, 70), outline=(60, 110, 150), width=2)
    d.text((tx + 22, ty + 10), t, font=font(30, False), fill=(190, 216, 238))
    tx += w + 14

# 二维码
qr = qrcode.QRCode(version=None, box_size=10, border=1,
                   error_correction=qrcode.constants.ERROR_CORRECT_M)
qr.add_data("https://gongshuku.pages.dev/")
qr.make(fit=True)
qi = qr.make_image(fill_color=(10, 20, 36), back_color="white").convert("RGB")
qs = 260
qi = qi.resize((qs, qs), Image.NEAREST)

card_x, card_y = 72, 1070
d.rounded_rectangle([card_x, card_y, card_x + 936, card_y + 300], radius=24, fill=(255, 255, 255, 245))
img.paste(qi, (card_x + 24, card_y + 20))
d.text((card_x + 316, card_y + 44), "扫码直接用", font=font(48), fill=(10, 20, 36))
d.text((card_x + 316, card_y + 118), "gongshuku.pages.dev", font=font(34, False), fill=(60, 80, 100))
d.text((card_x + 316, card_y + 178), "电脑手机都行  ·  免注册", font=font(30, False), fill=(110, 130, 150))

# 底部
d.text((72, 1394), "来源为各厂商公开资料，版权归原厂，仅供学习参考", font=font(24, False), fill=(120, 140, 160))

img.convert("RGB").save("dist/assets/promo-poster.png", optimize=True)
print("poster", os.path.getsize("dist/assets/promo-poster.png"))

# OG 封面 1200x630
W2, H2 = 1200, 630
og = Image.new("RGB", (W2, H2), BG1)
d2 = ImageDraw.Draw(og)
for y in range(H2):
    t = y / H2
    c = tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3))
    d2.line([(0, y), (W2, y)], fill=c)
for x in range(0, W2, 60):
    d2.line([(x, 0), (x, H2)], fill=(255, 255, 255, 10))
d2.text((72, 120), "工书库", font=font(96), fill=TXT)
d2.text((72, 240), "工业说明书直取", font=font(56), fill=ACC)
d2.text((72, 340), "28,000+ 份 · 270+ 品牌 · 输型号直接看", font=font(36, False), fill=(205, 220, 234))
d2.text((72, 420), "PLC / 变频器 / HMI / 伺服 / 传感器 / 制冷压缩机", font=font(30, False), fill=MUT)
d2.line([(72, 500), (1128, 500)], fill=(255, 255, 255, 30), width=2)
d2.text((72, 530), "gongshuku.pages.dev", font=font(34), fill=(150, 200, 230))
og.save("dist/assets/og-cover.jpg", quality=88, optimize=True)
print("og", os.path.getsize("dist/assets/og-cover.jpg"))