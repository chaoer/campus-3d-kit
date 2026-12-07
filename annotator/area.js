/* 当前区域配置（示例）。
   用 tools/prepare_area.py 重新生成后会覆盖本文件。
   若要接入已有三维场景，请让 layout 与场景的 S / OX / OY / theta 保持一致。 */
window.AREA = {
  "name": "demo",
  "image": "demo.jpg",
  "zoom": 19,
  "mpp": 0.26,
  "crop": { "x": 0, "y": 0 },
  "layout": { "OX": 800, "OY": 600, "S": 0.26, "thetaDeg": 0 },
  "bbox": [0, 0, 0, 0],
  "tile": { "x0": 0, "y0": 0, "z": 19 },
  "source": "demo"
};
