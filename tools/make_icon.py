"""Draw the Garage Gym icon: a dumbbell over a warm glow, with a snowflake for freeze protection."""
# Usage: python tools/make_icon.py custom_components/garage_gym/brand   (needs Pillow)
import math
import sys

from PIL import Image, ImageDraw

S = 2048
out_dir = sys.argv[1]


def sc(v):
    return int(v * S / 1024)


mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([sc(32), sc(32), sc(992), sc(992)], radius=sc(210), fill=255)
grad = Image.new("RGB", (S, S))
gd = ImageDraw.Draw(grad)
top, bottom = (59, 130, 246), (234, 88, 12)
for y in range(S):
    k = y / S
    gd.line([(0, y), (S, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * k) for i in range(3)))
icon = Image.new("RGBA", (S, S), (0, 0, 0, 0))
icon.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(icon)
white = (255, 255, 255, 255)
# Dumbbell
d.rounded_rectangle([sc(250), sc(490), sc(774), sc(550)], radius=sc(20), fill=white)
for x in (190, 734):
    d.rounded_rectangle([sc(x), sc(370), sc(x + 100), sc(670)], radius=sc(30), fill=white)
for x in (130, 834):
    d.rounded_rectangle([sc(x), sc(420), sc(x + 60), sc(620)], radius=sc(22), fill=white)
# Snowflake (top) and flame (bottom)
cx, cy = 512, 230
for i in range(6):
    a = i * math.pi / 3
    d.line([(sc(cx), sc(cy)), (sc(cx + math.cos(a) * 90), sc(cy + math.sin(a) * 90))], fill=white, width=sc(22))
d.polygon([(sc(512), sc(700)), (sc(590), sc(830)), (sc(560), sc(900)), (sc(464), sc(900)), (sc(434), sc(830))],
          fill=(255, 237, 213, 255))
for size, name in ((256, "icon.png"), (512, "icon@2x.png")):
    icon.resize((size, size), Image.LANCZOS).save(f"{out_dir}/{name}")
