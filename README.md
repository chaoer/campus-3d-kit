# campus-3d-kit

把「卫星影像 + OpenStreetMap」变成一座可交互三维园区的通用工具包。
包含区域准备、网页标注、数据导入、几何校验、截图巡检和单文件打包六件工具，以及一套从零复刻的方法文档与 Agent Prompt。

> 这套工具来自一个实际完成的园区复刻项目（武汉某研究所），但**不包含**该项目的卫星影像、OSM 数据、三维场景代码或品牌素材。
> 仓库里的标注工具配了一张程序生成的示意底图，克隆后即可打开试用。

---

## 包含什么

| 路径 | 作用 |
| --- | --- |
| `tools/prepare_area.py` | 按经纬度范围/中心点下载 Google/Esri 卫星瓦片，拼接底图，拉取 OSM 道路/建筑/水体/边界，生成标注项目 |
| `annotator/index.html` | 纯前端标注页：水体、道路、建筑、边界、广场、车库入口、门岗、地形点/线/面、路灯、监控、备注、命名、偏移 |
| `tools/import_annotations.py` | 标注 JSON → 场景配置 `annotations.js` / `names.js`，并回写项目 |
| `tools/validate_annotations.py` | 只读自检：坐标、道路宽度、多边形自交、道路穿楼、无桥跨水、空备注 |
| `tools/qa_shots.mjs` | 无头 Chrome 批量截图 + 控制台报错采集，支持页面内 `eval` |
| `tools/build_standalone.py` | 把任意 `index.html` 及其本地脚本内联成单文件离线版 |
| `docs/复刻指南.md` | 坐标系统、九阶段流程、参数替换清单、验收标准 |
| `docs/PROMPTS.md` | 分阶段可直接复制的 Agent Prompt |
| `docs/QA-踩坑记录.md` | 实际踩过的坑与处理办法 |

**不包含**：三维场景渲染器（`world.js` / `main.js`）、园区专有数据、Google/Esri 影像、OSM 导出、Logo/字体等品牌素材。工具通过下面这份「数据契约」与任意 three.js 场景对接。

---

## 快速开始

### 0. 依赖

- Python 3.9+，`pip install pillow`
- Node 18+（仅截图巡检需要）
- Chrome / Chromium（无头截图）

### 1. 先看标注页（无需下载）

```bash
python3 -m http.server 8099
# 打开 http://localhost:8099/annotator/index.html
```

自带 `demo.jpg` 示意底图，可以直接试画水体、道路、建筑、备注，保存 JSON。

### 2. 准备真实区域

> **范围纪律**：园区边界明确（landuse / 围墙 / 红线）时，按**边界多边形本身**取范围——它可能不规则（L 形、多宗地、沿河/沿路锯齿），多块时取并集；沿边界外扩 80–150 m，只保留园区与边界道路。道路要**沿折线裁剪到缓冲边界**（不是按距离整条保留），过短残段丢弃。不要用矩形 bbox 硬套，也不要为了凑整把周边街区、远处道路拉进来。

```bash
python3 tools/prepare_area.py \
  --center 30.4969,114.5295 --width-m 1200 --height-m 1200 \
  --zoom 19 --name my_site

# 或按经纬度范围
python3 tools/prepare_area.py \
  --bbox 114.5235,30.4880,114.5355,30.5015 --zoom 19 --name my_site

# 底图源：auto（默认，谷歌失败自动 Esri）/ google / esri
# 保留已有标注项目：--keep-project
```

输出到 `annotator/`：`my_site_z19.jpg`、`area.js`、`refdata.js`、`project_data.js`。
刷新标注页即可开始。

### 3. 标注

按顺序标：边界 → 水体 → 道路（输入宽度，≤2 m 当人行道）→ 车库入口/门岗 → 建筑（只补 OSM 缺失的）→ 广场 → 地形 → 路灯/监控 → 命名建筑 → 备注。

- 命名建筑决定场景里显示哪些楼（白名单）；
- 备注写成可执行的一句话，例如「东侧加 4 个充电桩」；
- 跨水的道路记得标 `bridge`。

### 4. 导入场景

```bash
python3 tools/import_annotations.py ~/Downloads/my-site-annotations.json \
  --scene-dir ../my-scene/src \
  --annotator-dir ../my-scene/annotator
```

不传目录时默认是 `./src` 和 `./annotator`。脚本会打印所有备注，便于逐条实现。

### 5. 校验

```bash
python3 tools/validate_annotations.py \
  --annotations ../my-scene/annotator/project.json \
  --area ../my-scene/annotator/area.js \
  --ref ../my-scene/annotator/refdata.js
```

### 6. 截图巡检

```bash
SITE_ROOT=../my-scene node tools/qa_shots.mjs examples/shots.example.json
```

`shots.json` 每项：`{ "url": "index.html?shot=1&plan=1&h=1400", "out": "shots/qa/plan.png", "wait": 12000 }`。
`SITE_ROOT` 指向场景工程根目录；`CHROME_BIN` 可指定浏览器路径。

### 7. 打包单文件

```bash
python3 tools/build_standalone.py ../my-scene/index.html
# 输出 ../my-scene/dist/<title>.html
```

---

## 数据契约

### 7.1 坐标

标注坐标是底图像素 `(px, py)`，y 向下。转到场景米：

```
mx = px + crop.x
my = py + crop.y
dx = (mx - OX) * S
dz = (my - OY) * S
u  =  dx * cosθ - dz * sinθ
v  =  dx * sinθ + dz * cosθ
```

- `S`：米/像素，`156543.03392 * cos(lat) / 2^zoom`；
- `crop`：底图在整幅拼图中的偏移；
- `OX/OY`：场景原点在拼图中的像素位置；
- `θ`：组团旋转角。

`annotator/area.js` 的 `layout` 必须与场景的 `layout` 完全一致。

### 7.2 场景读取的全局变量

`import_annotations.py` 会生成：

```js
// annotations.js
window.HW = window.HW || {};
HW.ANN = {
  water: [{ pts: [[x, y], ...] }],
  roads: [{ w: 8, pts: [...], bridge: true }],
  plaza: [{ name, pts }],
  parking: [{ name, pts }],
  gate: [{ name, pts }],
  lamp: [{ name, pts }],
  camera: [{ name, pts }],
  notes: [{ text, pts }],
  terrainPoints: [{ pts, dh, radius }],
  terrainLines: [{ pts, dh, width }],
  terrainAreas: [{ pts, dh }],
  buildingOffsets: { "<osm-id>": [dx, dy] }
};

// names.js
window.HW_NAMES_FILE = { "<osm-id>": "A1", ... };
```

坐标已经是「拼图像素」（标注像素 + crop），场景只需减去 `OX/OY`、乘 `S`、按 `θ` 旋转。

---

## 目录

```
annotator/        标注页 + demo 底图 + 占位配置
tools/            六个脚本
docs/             复刻指南 / Prompt / 踩坑 QA
examples/         示例标注 JSON、示例截图清单
```

---

## 数据来源与使用边界

- 卫星影像来自 Google / Esri，使用需遵守相应服务条款；
- OSM 数据来自 OpenStreetMap contributors（ODbL）；
- 本仓库不附带任何影像、OSM 导出或品牌素材；
- 复刻成果是体量研究与可视化练习，不代表任何机构的官方模型。

工具代码采用 MIT License，见 `LICENSE`。

---

## 配套文档

- [复刻指南](docs/复刻指南.md)
- [Prompt 手册](docs/PROMPTS.md)
- [踩坑 QA](docs/QA-踩坑记录.md)
