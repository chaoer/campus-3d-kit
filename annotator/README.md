# 标注工具使用说明

纯前端标注页，读取同目录下的：

| 文件 | 作用 |
| --- | --- |
| `area.js` | 当前区域配置：底图文件名、裁剪原点、米/像素、场景原点/旋转角 |
| `refdata.js` | OSM 参考图层（道路 / 建筑 / 用地边界 / 水体） |
| `project_data.js` | 当前项目的标注数据（打开页面自动载入） |
| `project.json` | 同一份项目数据的普通 JSON（便于备份） |
| `*_z19.jpg` | 区域卫星底图 |

## 打开

直接双击 `annotator/index.html`，或 `python3 -m http.server` 后访问。页面不依赖后端。

## 准备新区域

```bash
python3 tools/prepare_area.py --bbox 114.5260,30.4938,114.5330,30.5000 --zoom 19 --name my_area
```

- `--provider auto|google|esri`：底图来源；auto 先谷歌、失败再用 Esri；
- `--center lat,lon --width-m/--height-m`：也可用中心点与尺寸；
- `--layout-ox/--layout-oy/--layout-scale/--theta`：与三维场景对齐用的原点、米/像素、旋转角；
- `--keep-project`：保留已有项目数据，不重置。

## 绘制模式

- **水体 / 建筑 / 边界 / 广场 / 车库入口 / 门岗**：点一圈，双击或 Enter 完成；
- **道路**：点中心线，完成后输入宽度（≤2 m 视作人行道）；
- **地形点**：点位置，输入抬高/下沉米数与影响半径；
- **地形线**：点多段线，输入米数与影响宽度，页面直接显示影响带；
- **地形面**：点一圈，输入米数，显示填充区域；
- **备注**：点位置并写一句“这里要改什么”，随 JSON 导出；
- **命名建筑**：点红色 OSM 建筑轮廓改名；「建筑名称」列表可恢复默认；
- **移动要素**：拖拽要素或 OSM 建筑轮廓，方向键 1 px、Shift+方向键 10 px 微调；建筑偏移按 OSM id 导出。

## 项目与导出

- 「保存标注 JSON」：包含 features（各类型要素）、buildingNames、buildingOffsets、meta（区域裁剪与坐标换算参数）；
- 「载入」：导入之前保存的 JSON，所有类型都会恢复；
- 「项目」：恢复为 `project_data.js` 的项目版本（覆盖未保存修改前会确认）。

## 坐标换算

标注坐标为底图像素 `(x, y)`。到场景米：

1. 加裁剪原点：`mx = x + crop.x, my = y + crop.y`；
2. 平移到场景原点：`dx = (mx - layout.OX) * S, dz = (my - layout.OY) * S`；
3. 旋转 `thetaDeg`：`u = dx cosθ - dz sinθ, v = dx sinθ + dz cosθ`。

`S` 为米/像素（默认按纬度和 zoom 计算）。接入三维场景时，让场景的 layout 与这里一致即可。
