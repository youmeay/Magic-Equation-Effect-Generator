# Magic Equation Effect Generator

## インストール

### 1) Pillow を入れる
pip install pillow

### 2) 起動
python magic_equation_effect_generator.py

---

## 使い方（基本手順）

1. Select Image で画像を選択
2. 必要なら左側 Template（出力YAMLの共通部分）を調整
3. 右側 Generator（画像→式の生成設定）を調整
4. Generate from Image (x/z inserted) を押す
5. 下部 Output に YAML が出力される
6. Copy Output でクリップボードへコピーし、Magic の設定へ貼り付け

---

## 出力形式

出力は、以下の形の YAML ブロック（クラスタ×分割数）を複数並べたものです。

- x_equation と z_equation は folded style（>）で出力
- color は「クラスタ色を使う」設定時、クラスタの代表色が入ります
- particles は auto の場合、L * hold_t（L=座標点数）になります

---

## パラメータ説明

### Template（Base Effect Shape）

#### location / source_location
Magic の effectlib 設定にそのまま出力されます。

#### update_directions / update_locations
effectlib の更新挙動フラグ。

#### particle / particle_size / particle_count / priod / particles
テンプレの各フィールドに対応します。

- particles (t steps per tick) は、あなたの運用前提（1tick内で t を複数進める）に合わせた入力欄です。
- auto (1 tick) ON の場合、点数と hold_t から自動算出します。

#### color / use cluster color
use cluster color ON で、クラスタの代表色を #RRGGBB で出力します。

#### particle_offset_x/y/z
そのまま出力されます。

#### fixed axis expression
plane の選択に応じて固定軸（XZならY、XYならZ、YZならX）の式になります。

#### x_eq_offset / y_eq_offset / z_eq_offset
生成した式に対して (式) + (オフセット) で加算します。

#### pitch/yaw と use
use をONにした場合のみ pitch_offset/pitch や yaw_offset/yaw を出力します。

#### duration (ms)
effectlib の duration として出力します。

---

### Generator（Image → 2D equations）

#### scale (block/px)
画像の1ピクセルを何ブロック相当で扱うか。

#### spatial_step (every N px)
Nピクセルごとにサンプリング（間引き）。大きいほど点数が減り軽くなります。

#### hold_t
1点を hold_t 回繰り返す前提で式を組みます。  
u = floor((t % (L*hold_t))/hold_t) の形で段階を固定します。

#### color_distance_threshold
RGB距離のしきい値。この範囲内なら同じクラスタに吸収します。

#### max_clusters (N)
生成するクラスタ最大数。上限に達した場合は最近傍クラスタへ強制割当します。

#### max_points_per_effect
1ブロックに入れる点数の上限。超える場合 part_1, part_2…に分割します。

#### plane (XZ / XY / YZ)
生成した2D座標を、どの2軸に割り当てるか。

- XZ: 生成→ x_equation と z_equation、固定軸は y_equation
- XY: 生成→ x_equation と y_equation、固定軸は z_equation
- YZ: 生成→ y_equation と z_equation、固定軸は x_equation

#### ignore alpha=0
透明ピクセル（A=0）を無視します。
