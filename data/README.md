# Frozen workload data

This directory contains the shared CPU inference model and encoded image inputs
for `app.workload.classify_image`. Keep input bytes frozen when comparing sites.

## Layout and payload classes

- `small/` contains compact JPEG inputs (currently about 12 KB).
- `large/` contains larger JPEG inputs (currently about 330 KB).
- `known_answers.json` freezes expected top-1 label, confidence, and byte count.
- Add images to either tier as the collection grows toward roughly 30 samples;
  record each image's source and licence here and add its expected output to
  `known_answers.json`.

The initial tiers are two deterministic JPEG encodings derived from one source
photograph so the payload classes can be exercised immediately. They are not
independent photographs. The source is “Picture of cat.jpg” by Theeyes 07,
released under CC0 1.0; it contains no personal data:
[Wikimedia Commons file page](https://commons.wikimedia.org/wiki/File:Picture_of_cat.jpg).
The small file is a 320-pixel JPEG at quality 78; the large file is an 1800-pixel
JPEG at quality 94.

## Model

`mobilenetv2-12-int8.onnx` is the ONNX Model Zoo quantized MobileNetV2 INT8
artifact, Apache-2.0 licensed. Download source:
[ONNX Model Zoo on Hugging Face](https://huggingface.co/onnxmodelzoo/mobilenetv2-12-int8).
The model expects RGB float input shaped `1x3x224x224`. The workload applies EXIF
orientation, RGB conversion, bilinear fit, `[0,1]` scaling, and ImageNet mean/std
normalization. Inference is pinned to ONNX Runtime's CPU execution provider.

`imagenet:N` labels are stable zero-based ImageNet output class indices. The
returned confidence is the softmax probability for the top class. The timing is
model execution time in milliseconds; payload bytes count the original encoded
image, not the preprocessed tensor.
