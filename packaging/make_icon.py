"""Draw the app icon and save it as packaging/AppIcon.icns (run by build_macos.sh)."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
OUT = Path(__file__).with_name("AppIcon.icns")


def draw_icon() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Background: rounded square with a vertical blue gradient (macOS icon grid ~ 824px).
    inset = 100
    gradient = Image.new("RGBA", (SIZE, SIZE))
    gd = ImageDraw.Draw(gradient)
    for y in range(SIZE):
        t = y / SIZE
        gd.line([(0, y), (SIZE, y)], fill=(int(58 + 20 * t), int(140 - 60 * t), int(235 - 50 * t), 255))
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle([inset, inset, SIZE - inset, SIZE - inset],
                                           radius=185, fill=255)
    img.paste(gradient, (0, 0), mask)

    # Folder back + tab.
    d.rounded_rectangle([230, 330, 500, 430], radius=36, fill=(255, 205, 90, 255))
    d.rounded_rectangle([230, 380, 794, 740], radius=44, fill=(255, 205, 90, 255))

    # Photo card on top of the folder.
    d.rounded_rectangle([330, 300, 700, 600], radius=24, fill=(255, 255, 255, 255))
    d.rectangle([358, 328, 672, 572], fill=(120, 190, 255, 255))
    d.ellipse([600, 350, 650, 400], fill=(255, 235, 120, 255))
    d.polygon([(358, 572), (470, 430), (560, 540), (610, 480), (672, 572)], fill=(70, 160, 90, 255))

    # Folder front flap.
    d.rounded_rectangle([230, 470, 794, 740], radius=44, fill=(255, 185, 50, 255))
    # Tag "lines" to suggest metadata.
    for i, w in enumerate((360, 280)):
        y = 560 + i * 70
        d.rounded_rectangle([290, y, 290 + w, y + 34], radius=17, fill=(255, 255, 255, 210))
    return img


def main():
    icon = draw_icon()
    icon.save(OUT, sizes=[(16, 16), (32, 32), (64, 64), (128, 128),
                          (256, 256), (512, 512), (1024, 1024)])
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
