# Frozen workload data

This directory contains a shared CPU inference model and 30 public source images. Each source has a compact JPEG in `small/` and a higher-resolution JPEG in `large/`. The licensing entries below come from the dataset contributor. Some scenes include people or vehicle plates. Review those images against the course data rule before submission.

## Reproducible reference outputs

`sha256.json` freezes the model and all 60 JPEGs. `known_answers.json` records regression expectations for those exact bytes in the pinned Linux containers. These are model outputs, not human annotations. Compare each encoding separately.

The 10 December 2026 Linux x86-64 reference run agreed with checks using one and two inference threads and a separate session with graph optimization disabled. Linux ARM64 under QEMU matched all 60 labels. Only `large/colosseum.jpg` required a separate ARM64 confidence at the original absolute tolerance of 1e-7.

On 26 December, QEMU's x86-64 Haswell CPU (AVX2 without VNNI) reproduced [the Intel Mac report](https://github.com/Ali-e1/edge-cloud-computation-offloading/pull/4#issuecomment-8079872632) of 60 failures and 22 passes. With ONNX Runtime 1.20.1 defaults, all 60 results matched the archived [PR #3](https://github.com/Ali-e1/edge-cloud-computation-offloading/pull/3) predictions in `pr3_answers.json`. They differed from `known_answers.json` on 24 labels and 60 confidences.

[ONNX Runtime documents how intermediate sums can saturate on this CPU path](https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html#when-and-why-do-i-need-to-try-u8u8). Enabling [`session.x64quantprecision`](https://github.com/microsoft/onnxruntime/blob/v1.20.1/include/onnxruntime/core/session/onnxruntime_session_options_config_keys.h#L122-L126) in the shared session restored all 60 reference predictions under emulated Haswell with both thread counts. The native x86-64 run with VNNI produced identical results before and after the change.

On the Intel Mac, rerun the [pinned tests](../README.md#run-the-pinned-tests) and [three-tier check](../README.md#check-all-three-tiers) after rebuilding. Use emulation only for correctness checks. Report timing results separately for each physical laptop.

## Image sources and licences

Each photograph below is from Wikimedia Commons. Its file page records the author and CC0 or public-domain status. The additional `small/` files have a 224-pixel longest edge; the original cat image remains at its existing 320-pixel size. The `large/` files target 250–600 KB. The cat pair is derived from its Commons source.

| Image | Creator | Licence | Source |
|---|---|---|---|
| `airplane.jpg` | Yannkemper | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AAirplane%21.jpg) |
| `apple.jpg` | Eunice Ameh | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AApple_fruit_in_illorin.jpg) |
| `banana.jpg` | ArulkumarRajamani | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3ABanana_pic.jpg) |
| `bicycle.jpg` | Wilfredo Rodríguez | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3ABike_on_a_snowy_street_in_Quebec_City_at_night.jpg) |
| `broccoli.jpg` | Andy Li | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3ABroccoli_and_cheddar_soup_-_Pausa_Cafe%2C_Dunelm_Shoreham_2026-01-13.jpg) |
| `bus.jpg` | Ryanandlenny | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AVWBus.jpg) |
| `car.jpg` | TheSaturnLover | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AWeird_classic_car_I_saw_at_work.jpg) |
| `cat.jpg` | Theeyes 07 | CC0 1.0 | [Picture of cat.jpg](https://commons.wikimedia.org/wiki/File:Picture_of_cat.jpg) |
| `clock.jpg` | Amitbalani | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AAntique_wall_clock.jpg) |
| `colosseum.jpg` | Jebulon | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AArch_Colosseum_Rome_Italy.jpg) |
| `dog.jpg` | Wilfredo Rodríguez | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3ADog_in_Chacachacare.jpg) |
| `eagle.jpg` | U.S. Fish and Wildlife Service | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3ABald_eagle.jpg) |
| `eiffel_tower.jpg` | José Rosael, Hélio Nobre, Museu Paulista da USP | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AContorno_da_Torre_Eiffel_com_o_Dirig%C3%ADvel_N%C2%BA6_-_1-13651-0000-0000%2C_Acervo_do_Museu_Paulista_da_USP.jpg) |
| `elephant.jpg` | Universal | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3ACharlie_big_Universal_elephant.jpg) |
| `giraffe.jpg` | safaritravelplus | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AAdult_Giraffe.jpg) |
| `golden_gate_bridge.jpg` | Brocken Inaglory | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3ACrissy_Field_beach_and_Golden_Gate_Bridge.jpg) |
| `guitar.jpg` | Piqsels contributor | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AFender_California_Series_Acoustic_Guitar_%28serial_no._CSC10001615%29_%282018-04-26_13.21.46_Piqsels.com_id_olkmb%29.jpg) |
| `horse.jpg` | George Chernilevsky | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AHorse-drawn_sleighs_2012_G1.jpg) |
| `lighthouse.jpg` | Jebulon | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3ALighthouse_Chania_evening_sun.jpg) |
| `lion.jpg` | Ken Stansell, U.S. Fish and Wildlife Service | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AAfrican_lion_hd.jpg) |
| `motorcycle.jpg` | ACP Magazines Ltd. | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AMale_Motorcycle_rider_posing_with_a_Rudge_racing_bike%2C_No._45.jpg) |
| `piano.jpg` | Bartolomeo Cristofori | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AGrand_Piano_MET_129110.jpg) |
| `pizza.jpg` | JAYASHREESATHIYAMOORTHY | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AFood_photography..pizza.jpg) |
| `red_fox.jpg` | Wilhelm Kuhnert | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3ACommon_foxes_in_the_snow.jpg) |
| `ship.jpg` | Public Domain Images | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3ASailing_ship.jpg) |
| `strawberry.jpg` | Fumikas Sagisavas | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3ACanned_pear_juice_strawberry_%F0%9F%A5%AB.jpg) |
| `tiger.jpg` | Derek and Julie Ramsey, edit by Chris huh | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AAmur_Tiger_Panthera_tigris_altaica_Eye_2112px_edit.jpg) |
| `train.jpg` | Karora | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3AJA1271_crossing_the_Otaki_River.jpg) |
| `trumpet.jpg` | José-Manuel Benito | Public domain | [Commons file page](https://commons.wikimedia.org/wiki/File%3APocket_trumpet.jpg) |
| `violin.jpg` | Smithsonian | CC0 | [Commons file page](https://commons.wikimedia.org/wiki/File%3AGinger_Smock%27s_violin%2C_at_the_Smithsonian.jpg) |

## Model

`mobilenetv2-12-int8.onnx` is the ONNX Model Zoo quantized MobileNetV2 INT8 artifact, Apache-2.0 licensed. Download source: [ONNX Model Zoo on Hugging Face](https://huggingface.co/onnxmodelzoo/mobilenetv2-12-int8).

The model expects RGB float input shaped `1x3x224x224`. The workload applies EXIF orientation, RGB conversion, bilinear fit, `[0,1]` scaling, and ImageNet mean/std normalization. Inference is pinned to ONNX Runtime CPU execution. `imagenet:N` labels are stable zero-based ImageNet class indices. The returned confidence is the top-class softmax probability; `payload_bytes` counts the original encoded image.
