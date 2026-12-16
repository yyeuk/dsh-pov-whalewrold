"""Offline alternative: place the first transparent PNG over the camera background."""
import io
from PIL import Image
from dsh_pov.camera import Shot


def generate(shot: Shot) -> bytes:
    if not shot.references:
        raise ValueError("Pass --reference character.png")
    with Image.open(io.BytesIO(shot.background)) as bg, Image.open(io.BytesIO(shot.references[0])) as ref:
        canvas = bg.convert("RGBA")
        subject = ref.convert("RGBA")
        if subject.getextrema()[3][0] == 255:
            raise ValueError("Use a PNG with a transparent background")
        if not subject.getbbox():
            raise ValueError("Empty character")
        subject = subject.crop(subject.getbbox())
        size = min(shot.width*.82/subject.width, shot.height*.85/subject.height)
        subject = subject.resize((max(1, int(subject.width*size)), max(1, int(subject.height*size))),
                                 Image.Resampling.LANCZOS)
        canvas.alpha_composite(subject, ((shot.width-subject.width)//2, int(shot.height*.96)-subject.height))
        out = io.BytesIO()
        canvas.convert("RGB").save(out, "JPEG", quality=96)
        return out.getvalue()
