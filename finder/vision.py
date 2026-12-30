"""Превращает фотографию в 1024 числа (визуальный эмбеддинг).

Похожие фотографии дают близкие числа. Модель MobileNetV3 (Google MediaPipe, лицензия Apache 2.0)
лежит рядом и работает на вашем компьютере: фотографии никуда не отправляются.
"""
from functools import lru_cache
from pathlib import Path
from threading import Lock

from PIL import Image, ImageOps

MODEL = Path(__file__).parent / 'model' / 'mobilenet_v3_small.tflite'
lock = Lock()


@lru_cache
def interpreter():
    """Загрузить модель один раз. None: библиотеки из requirements-ai.txt не установлены."""
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError:
        return None
    model = Interpreter(str(MODEL))
    model.allocate_tensors()
    return model


def is_ready():
    return interpreter() is not None


def embed(file):
    """Вернуть описание фотографии в байтах."""
    import numpy
    with Image.open(file) as picture:
        square = ImageOps.fit(ImageOps.exif_transpose(picture).convert('RGB'), (224, 224))
    pixels = numpy.asarray(square, dtype=numpy.float32)[None] / 127.5 - 1
    model = interpreter()
    with lock:  # Модель считает только одну фотографию за раз.
        model.set_tensor(model.get_input_details()[0]['index'], pixels)
        model.invoke()
        vector = model.get_tensor(model.get_output_details()[0]['index'])[0].copy()
    return (vector / numpy.linalg.norm(vector)).astype(numpy.float32).tobytes()


def similarity(first, second):
    """Сходство от 0 до 1."""
    import numpy
    return max(0.0, float(numpy.frombuffer(first, numpy.float32) @ numpy.frombuffer(second, numpy.float32)))
