#!/usr/bin/env python3
"""Panel check for the Triple LED Matrix Bonnet (Port 1) + 64x64 panel.

    sudo ~/env/bin/python3 test_panel.py

Shows full red, green, blue (3 seconds each), then four coloured quarters
with a white dot in the top-left corner. Press Ctrl+C to stop.
"""

import time

from PIL import Image, ImageDraw
from rgbmatrix import RGBMatrix, RGBMatrixOptions

options = RGBMatrixOptions()
options.rows = 64
options.cols = 64
options.hardware_mapping = "regular"
options.brightness = 40
options.gpio_slowdown = 1
matrix = RGBMatrix(options=options)

try:
    for name, color in (("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255))):
        print("Whole panel should be", name)
        matrix.SetImage(Image.new("RGB", (64, 64), color))
        time.sleep(3)

    image = Image.new("RGB", (64, 64))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 31, 31), fill=(255, 0, 0))      # top-left red
    draw.rectangle((32, 0, 63, 31), fill=(0, 255, 0))     # top-right green
    draw.rectangle((0, 32, 31, 63), fill=(0, 0, 255))     # bottom-left blue
    draw.rectangle((32, 32, 63, 63), fill=(255, 255, 0))  # bottom-right yellow
    draw.rectangle((0, 0, 3, 3), fill=(255, 255, 255))    # white dot, top-left
    matrix.SetImage(image)
    print("Quarters: red top-left, green top-right, blue bottom-left, yellow bottom-right.")
    print("Press Ctrl+C to stop.")
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    matrix.Clear()
