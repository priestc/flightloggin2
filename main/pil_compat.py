import math


def text_size(font, text):
    """
    (width, height) of `text` drawn with a PIL ImageFont. Replaces
    FreeTypeFont.getsize(), which Pillow 10 removed.
    """
    left, top, right, bottom = font.getbbox(text)
    return math.ceil(font.getlength(text)), bottom
