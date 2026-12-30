# 黑白輪廓 · Outline methods

選擇「黑白輪廓」後，按「比較 4 種輪廓方法」。固定針數、靈敏度與線寬，比對狐狸的眼睛、耳尖和葉柄，再檢查背景的細小紋理是否變成多餘針目。

Use the same chart size, edge sensitivity and line width for all four methods. Check the eyes, ear tips and leaf stems before comparing how much background texture remains.

| 方法 | 適合觀察的細節 | 可能的取捨 |
| --- | --- | --- |
| Legacy | 以每針兩個取樣點進行灰階 Canny 偵測 | 細長線段可能中斷 |
| Rolling Guidance | 按空間尺度減少小結構 | 低對比特徵可能一起消失 |
| Bilateral Texture | 減少布料、毛髮等重複紋理 | 高強度會抹掉窄小物件 |
| L0 gradient smoothing | 將細碎明暗整理成較大的區域 | 陰影也可能產生清楚邊線 |

The three alternative filters share the same [edge pipeline](../crochet/outlines.py). They run before color Canny detection, remove short connected components, pool edge pixels into the stitch grid and thin the result. Only the photo content is processed to avoid tracing the padding. The legacy baseline uses a separate [grayscale pipeline](../crochet/engine.py), so a comparison against it measures more than the smoothing step.

## Parameters

For strength `s` between 0 and 100, let `a = s / 100` and `r = max(image.shape[:2]) / 640`. Zero strength skips smoothing.

| OpenCV function | Parameters |
| --- | --- |
| `rollingGuidanceFilter` | Four iterations, `sigmaColor = 20 + 100a`, `sigmaSpace = max(1, (1 + 7a)r)` |
| `bilateralTextureFilter` | Radius `max(1, round((1 + 5a)r))`, iterations `1 + floor(s / 40)` |
| `l0Smooth` | `lambda = 0.002 + 0.06a²`, `kappa = 2`, 16 px of reflected padding |

The [outline tests](../tests/test_outlines.py) measure structural detail and texture suppression together. A blank result would incorrectly look ideal if the only metric were fewer edges.

## References

- [Rolling Guidance Filter](https://www.cse.cuhk.edu.hk/leojia/projects/rollguidance/)
- [Image Smoothing via L0 Gradient Minimization](https://www.cse.cuhk.edu.hk/~leojia/projects/L0smoothing/)
- [OpenCV extended image processing filters](https://docs.opencv.org/4.x/da/d17/group__ximgproc__filters.html)
