# How the frozen routers make decisions

These rules were exported from the already-fitted development artifacts. No held-out outcome was read and no model was refitted. Exact thresholds and leaf values are in `rules.json`; the text rendering rounds them for readability.

The fixed controls below were selected using the full development set before test generation. Their final test behavior uses those fixed choices, not the varying choices fitted within earlier cross-validation folds.

The original classifier predicts the smallest successful requested budget seen in development. The separate accuracy-oriented tree predicts five leaf-average correctness estimates and chooses the largest, breaking ties toward the smaller requested budget. Those estimates and Laya's input scores have not been shown to be calibrated probabilities on this dataset.

## qwen3-1.7b

Fixed global request: 16 steps.
Fixed per-language requests: en = 16, bn = 8, te = 16.

### router

```text
|--- quantity_count <= 4.5000
|   |--- sentence_count <= 3.5000
|   |   |--- language=te <= 0.5000
|   |   |   |--- class: 2
|   |   |--- language=te >  0.5000
|   |   |   |--- class: 0
|   |--- sentence_count >  3.5000
|   |   |--- character_length <= 207.0000
|   |   |   |--- class: 0
|   |   |--- character_length >  207.0000
|   |   |   |--- class: 2
|--- quantity_count >  4.5000
|   |--- character_length <= 264.5000
|   |   |--- class: 2
|   |--- character_length >  264.5000
|   |   |--- class: 16

```

### router_without_language

```text
|--- quantity_count <= 4.5000
|   |--- sentence_count <= 3.5000
|   |   |--- character_length <= 209.0000
|   |   |   |--- class: 2
|   |   |--- character_length >  209.0000
|   |   |   |--- class: 2
|   |--- sentence_count >  3.5000
|   |   |--- character_length <= 207.0000
|   |   |   |--- class: 0
|   |   |--- character_length >  207.0000
|   |   |   |--- class: 2
|--- quantity_count >  4.5000
|   |--- character_length <= 264.5000
|   |   |--- class: 2
|   |--- character_length >  264.5000
|   |   |--- class: 16

```

### laya_router

```text
|--- laya_rate_or_equal_groups <= 0.2790
|   |--- class: 4
|--- laya_rate_or_equal_groups >  0.2790
|   |--- laya_rate_or_equal_groups <= 0.6796
|   |   |--- laya_unit_conversion <= 0.2294
|   |   |   |--- class: 2
|   |   |--- laya_unit_conversion >  0.2294
|   |   |   |--- class: 2
|   |--- laya_rate_or_equal_groups >  0.6796
|   |   |--- laya_fraction_or_percent <= 0.5321
|   |   |   |--- class: 0
|   |   |--- laya_fraction_or_percent >  0.5321
|   |   |   |--- class: 2

```

### accuracy_router

```text
|--- language=en <= 0.5000
|   |--- character_length <= 231.5000
|   |   |--- language=te <= 0.5000
|   |   |   |--- value: [0.0357, 0.2321, 0.2321, 0.3750, 0.3571]
|   |   |--- language=te >  0.5000
|   |   |   |--- value: [0.0667, 0.1556, 0.0667, 0.2222, 0.2222]
|   |--- character_length >  231.5000
|   |   |--- language=bn <= 0.5000
|   |   |   |--- value: [0.0364, 0.0545, 0.0182, 0.0909, 0.1273]
|   |   |--- language=bn >  0.5000
|   |   |   |--- value: [0.0227, 0.1591, 0.2500, 0.1364, 0.1364]
|--- language=en >  0.5000
|   |--- sentence_count <= 4.5000
|   |   |--- quantity_count <= 2.5000
|   |   |   |--- value: [0.1034, 0.4483, 0.5172, 0.4483, 0.4828]
|   |   |--- quantity_count >  2.5000
|   |   |   |--- value: [0.1053, 0.4737, 0.2456, 0.1930, 0.4912]
|   |--- sentence_count >  4.5000
|   |   |--- value: [0.1429, 0.0714, 0.1429, 0.1429, 0.1429]

```

### accuracy_router_without_language

```text
|--- character_length <= 264.5000
|   |--- quantity_count <= 3.5000
|   |   |--- sentence_count <= 3.5000
|   |   |   |--- value: [0.0606, 0.3535, 0.3131, 0.3434, 0.4242]
|   |   |--- sentence_count >  3.5000
|   |   |   |--- value: [0.1395, 0.2558, 0.1163, 0.3023, 0.3488]
|   |--- quantity_count >  3.5000
|   |   |--- quantity_count <= 5.5000
|   |   |   |--- value: [0.0465, 0.3023, 0.1628, 0.2093, 0.1860]
|   |   |--- quantity_count >  5.5000
|   |   |   |--- value: [0.0000, 0.0769, 0.2308, 0.0000, 0.3077]
|--- character_length >  264.5000
|   |--- character_length <= 398.5000
|   |   |--- quantity_count <= 4.5000
|   |   |   |--- value: [0.0588, 0.1373, 0.1765, 0.1765, 0.1765]
|   |   |--- quantity_count >  4.5000
|   |   |   |--- value: [0.0000, 0.1200, 0.1200, 0.0800, 0.3600]
|   |--- character_length >  398.5000
|   |   |--- character_length <= 433.0000
|   |   |   |--- value: [0.0000, 0.0000, 0.1000, 0.0000, 0.0000]
|   |   |--- character_length >  433.0000
|   |   |   |--- value: [0.1250, 0.0625, 0.0000, 0.0625, 0.0000]

```

### laya_accuracy_router

```text
|--- language=en <= 0.5000
|   |--- laya_unit_conversion <= 0.1529
|   |   |--- value: [0.0000, 0.5385, 0.3077, 0.3077, 0.5385]
|   |--- laya_unit_conversion >  0.1529
|   |   |--- character_length <= 231.5000
|   |   |   |--- value: [0.0526, 0.1789, 0.1579, 0.2947, 0.2737]
|   |   |--- character_length >  231.5000
|   |   |   |--- value: [0.0326, 0.0652, 0.0978, 0.1087, 0.1087]
|--- language=en >  0.5000
|   |--- sentence_count <= 4.5000
|   |   |--- laya_part_whole <= 0.6271
|   |   |   |--- value: [0.1053, 0.4474, 0.3026, 0.2368, 0.4474]
|   |   |--- laya_part_whole >  0.6271
|   |   |   |--- value: [0.1000, 0.6000, 0.6000, 0.6000, 0.8000]
|   |--- sentence_count >  4.5000
|   |   |--- value: [0.1429, 0.0714, 0.1429, 0.1429, 0.1429]

```

## qwen3-4b

Fixed global request: 4 steps.
Fixed per-language requests: en = 0, bn = 4, te = 4.

### router

```text
|--- language=en <= 0.5000
|   |--- sentence_count <= 2.5000
|   |   |--- quantity_count <= 2.5000
|   |   |   |--- class: 0
|   |   |--- quantity_count >  2.5000
|   |   |   |--- class: 0
|   |--- sentence_count >  2.5000
|   |   |--- character_length <= 324.0000
|   |   |   |--- class: 0
|   |   |--- character_length >  324.0000
|   |   |   |--- class: 0
|--- language=en >  0.5000
|   |--- sentence_count <= 4.5000
|   |   |--- character_length <= 252.5000
|   |   |   |--- class: 0
|   |   |--- character_length >  252.5000
|   |   |   |--- class: 0
|   |--- sentence_count >  4.5000
|   |   |--- class: 0

```

### router_without_language

```text
|--- character_length <= 249.0000
|   |--- sentence_count <= 2.5000
|   |   |--- quantity_count <= 2.5000
|   |   |   |--- class: 0
|   |   |--- quantity_count >  2.5000
|   |   |   |--- class: 0
|   |--- sentence_count >  2.5000
|   |   |--- character_length <= 193.5000
|   |   |   |--- class: 0
|   |   |--- character_length >  193.5000
|   |   |   |--- class: 0
|--- character_length >  249.0000
|   |--- character_length <= 258.5000
|   |   |--- class: 0
|   |--- character_length >  258.5000
|   |   |--- character_length <= 324.0000
|   |   |   |--- class: 0
|   |   |--- character_length >  324.0000
|   |   |   |--- class: 0

```

### laya_router

```text
|--- language=en <= 0.5000
|   |--- sentence_count <= 2.5000
|   |   |--- laya_comparison_relationship <= 0.4067
|   |   |   |--- class: 0
|   |   |--- laya_comparison_relationship >  0.4067
|   |   |   |--- class: 0
|   |--- sentence_count >  2.5000
|   |   |--- laya_part_whole <= 0.4997
|   |   |   |--- class: 0
|   |   |--- laya_part_whole >  0.4997
|   |   |   |--- class: 0
|--- language=en >  0.5000
|   |--- laya_unit_conversion <= 0.3999
|   |   |--- quantity_count <= 4.5000
|   |   |   |--- class: 0
|   |   |--- quantity_count >  4.5000
|   |   |   |--- class: 0
|   |--- laya_unit_conversion >  0.3999
|   |   |--- class: 0

```

### accuracy_router

```text
|--- language=en <= 0.5000
|   |--- character_length <= 243.5000
|   |   |--- language=te <= 0.5000
|   |   |   |--- value: [0.6949, 0.6780, 0.7627, 0.7288, 0.7458]
|   |   |--- language=te >  0.5000
|   |   |   |--- value: [0.5714, 0.5510, 0.5918, 0.5714, 0.4694]
|   |--- character_length >  243.5000
|   |   |--- quantity_count <= 2.5000
|   |   |   |--- value: [0.3000, 0.3000, 0.3333, 0.2667, 0.4000]
|   |   |--- quantity_count >  2.5000
|   |   |   |--- value: [0.4032, 0.4839, 0.5645, 0.5000, 0.4355]
|--- language=en >  0.5000
|   |--- quantity_count <= 4.5000
|   |   |--- character_length <= 270.5000
|   |   |   |--- value: [0.9375, 0.8750, 0.8750, 0.8281, 0.7188]
|   |   |--- character_length >  270.5000
|   |   |   |--- value: [0.8889, 0.9444, 0.8889, 0.8333, 1.0000]
|   |--- quantity_count >  4.5000
|   |   |--- value: [0.7778, 0.6111, 0.6111, 0.8333, 0.6111]

```

### accuracy_router_without_language

```text
|--- character_length <= 247.5000
|   |--- sentence_count <= 2.5000
|   |   |--- character_length <= 176.5000
|   |   |   |--- value: [0.7297, 0.7027, 0.6216, 0.5946, 0.4595]
|   |   |--- character_length >  176.5000
|   |   |   |--- value: [0.9375, 0.8125, 0.8750, 0.8125, 0.6875]
|   |--- sentence_count >  2.5000
|   |   |--- character_length <= 218.5000
|   |   |   |--- value: [0.7391, 0.7174, 0.7935, 0.7826, 0.7609]
|   |   |--- character_length >  218.5000
|   |   |   |--- value: [0.7000, 0.5667, 0.7000, 0.6667, 0.6000]
|--- character_length >  247.5000
|   |--- quantity_count <= 1.5000
|   |   |--- value: [0.3077, 0.3846, 0.2308, 0.3077, 0.3846]
|   |--- quantity_count >  1.5000
|   |   |--- quantity_count <= 4.5000
|   |   |   |--- value: [0.5325, 0.5974, 0.6623, 0.5584, 0.5974]
|   |   |--- quantity_count >  4.5000
|   |   |   |--- value: [0.4857, 0.4857, 0.4857, 0.5429, 0.4000]

```

### laya_accuracy_router

```text
|--- language=en <= 0.5000
|   |--- character_length <= 243.5000
|   |   |--- laya_linked_intermediate <= 0.5833
|   |   |   |--- value: [0.7031, 0.7344, 0.7969, 0.7812, 0.6875]
|   |   |--- laya_linked_intermediate >  0.5833
|   |   |   |--- value: [0.5455, 0.4545, 0.5227, 0.4773, 0.5227]
|   |--- character_length >  243.5000
|   |   |--- laya_comparison_relationship <= 0.4645
|   |   |   |--- value: [0.4894, 0.5319, 0.5957, 0.5532, 0.5532]
|   |   |--- laya_comparison_relationship >  0.4645
|   |   |   |--- value: [0.2444, 0.3111, 0.3778, 0.2889, 0.2889]
|--- language=en >  0.5000
|   |--- quantity_count <= 4.5000
|   |   |--- laya_unit_conversion <= 0.3999
|   |   |   |--- value: [0.9706, 0.8824, 0.9265, 0.8676, 0.7941]
|   |   |--- laya_unit_conversion >  0.3999
|   |   |   |--- value: [0.7143, 0.9286, 0.6429, 0.6429, 0.7143]
|   |--- quantity_count >  4.5000
|   |   |--- value: [0.7778, 0.6111, 0.6111, 0.8333, 0.6111]

```
