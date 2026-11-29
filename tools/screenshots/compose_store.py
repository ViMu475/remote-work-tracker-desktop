"""Google Play images: German heading on a colour band above the phone screenshot (1080 x 1920, 9:16).

    venv/bin/python compose_store.py <raw-dir> <out-dir> [de|en]

Raw images are named NN-name.png; the heading comes from CAPTIONS by number. Fictional demo data only.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

CAPTIONS = {
    '01': 'Remote-Quote immer im Blick',
    '02': 'Gleitzeit überwacht – rot ab 40 Stunden',
    '03': 'Plan: so bleibst du unter 40 Stunden',
    '04': 'Eintragen mit Live-Vorschau',
    '05': 'SAP-Zeitnachweis per PDF einlesen',
    '06': 'Gleitzeit-Verlauf mit Grenzen',
    '07': 'Remote, Büro oder gemischt – auf einen Blick',
    '08': 'Quartalsbericht auf Knopfdruck',
}
CAPTIONS_EN = {
    '01': 'Your remote quota at a glance',
    '02': 'Flextime monitored – red above 40 hours',
    '03': 'A plan to stay below 40 hours',
    '04': 'Log your time with a live preview',
    '05': 'Import the SAP time statement (PDF)',
    '06': 'Flextime trend with limits',
    '07': 'Remote, office or mixed – at a glance',
    '08': 'Quarter report in one tap',
}
W, H, BAND = 1080, 1920, 330
PRIMARY, DARK = (79, 70, 229), (30, 27, 75)
BOLD = '/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf'


def wrap(draw, text, font, width):
    lines, line = [], ''
    for word in text.split():
        test = f'{line} {word}'.strip()
        if draw.textlength(test, font=font) <= width:
            line = test
        else:
            lines.append(line)
            line = word
    return lines + [line]


def compose(raw_path, caption, out_path):
    canvas = Image.new('RGB', (W, H), PRIMARY)
    grad = Image.linear_gradient('L').resize((W, H))                 # soft gradient to a darker blue
    canvas = Image.composite(Image.new('RGB', (W, H), DARK), canvas, grad.point(lambda v: v * 0.55))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.truetype(BOLD, 64)
    lines = wrap(draw, caption, font, W - 140)
    y = (BAND - len(lines) * 80) // 2 + 20
    for line in lines:
        draw.text(((W - draw.textlength(line, font=font)) / 2, y), line, font=font, fill='white')
        y += 80

    shot = Image.open(raw_path).convert('RGB')
    max_h, max_w = H - BAND - 60, W - 160
    scale = min(max_h / shot.height, max_w / shot.width)
    shot = shot.resize((round(shot.width * scale), round(shot.height * scale)), Image.LANCZOS)
    x, y = (W - shot.width) // 2, BAND + (H - BAND - 30 - shot.height) // 2

    radius = 36
    mask = Image.new('L', shot.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, shot.width - 1, shot.height - 1], radius, fill=255)
    shadow = Image.new('L', (W, H), 0)
    ImageDraw.Draw(shadow).rounded_rectangle([x + 6, y + 14, x + shot.width + 6, y + shot.height + 14], radius, fill=140)
    canvas = Image.composite(Image.new('RGB', (W, H), (10, 10, 30)), canvas, shadow.filter(ImageFilter.GaussianBlur(18)))
    frame = Image.new('RGB', (shot.width + 16, shot.height + 16), (17, 24, 39))     # thin dark phone edge
    fmask = Image.new('L', frame.size, 0)
    ImageDraw.Draw(fmask).rounded_rectangle([0, 0, frame.width - 1, frame.height - 1], radius + 8, fill=255)
    canvas.paste(frame, (x - 8, y - 8), fmask)
    canvas.paste(shot, (x, y), mask)
    canvas.save(out_path, optimize=True)


if __name__ == '__main__':
    raw_dir, out_dir = sys.argv[1], sys.argv[2]
    english = len(sys.argv) > 3 and sys.argv[3] == 'en'
    captions = CAPTIONS_EN if english else CAPTIONS
    os.makedirs(out_dir, exist_ok=True)
    for name in sorted(os.listdir(raw_dir)):
        number = name[:2]
        if name.endswith('.png') and number in captions:
            dark = ('dark' in name or 'dunkel' in name) and number == '01'
            caption = captions[number] + ((' – also in dark mode' if english else ' – auch im Dunkelmodus') if dark else '')
            compose(os.path.join(raw_dir, name), caption, os.path.join(out_dir, name))
            print('ok', name)
