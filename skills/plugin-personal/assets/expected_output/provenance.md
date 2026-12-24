# 出处对照（provenance）

每个条目给出原表位置、原文单元格与原表上下文行；可用 `lookup` / `verify` 独立回查。

### E01 Sample A specific capacity at -20 °C
- 数值: 312 ± 3；规范单位 `mAh/g`（原表写法 `mAh g-1`，来源: header）
- 出处: `tables/capacity.csv` 第 1 数据行，E 列（表头 `Capacity (mAh g-1)`），文件第 2 行，sha256 `da717e8616ea`
- 原文单元格: `312 ± 3`
- 原表上下文:
```text
L1: Sample,Sample ID,Electrolyte,Temperature (°C),Capacity (mAh g-1),Rate (C),Cycles
L2: A,S-101,diglyme,−20,312 ± 3,0.2,1000
L3: B,S-102,diglyme,−20,287 ± 4,0.2,1000
```

### E02 Sample B specific capacity at -20 °C
- 数值: 287 ± 4；规范单位 `mAh/g`（原表写法 `mAh g-1`，来源: header）
- 出处: `tables/capacity.csv` 第 2 数据行，E 列（表头 `Capacity (mAh g-1)`），文件第 3 行，sha256 `da717e8616ea`
- 原文单元格: `287 ± 4`
- 原表上下文:
```text
L2: A,S-101,diglyme,−20,312 ± 3,0.2,1000
L3: B,S-102,diglyme,−20,287 ± 4,0.2,1000
L4: C,S-103,ec-dec,25,341 ± 5,0.1,500
```

### E03 Test temperature for sample A
- 数值: -20；规范单位 `°C`（原表写法 `°C`，来源: header）
- 出处: `tables/capacity.csv` 第 1 数据行，D 列（表头 `Temperature (°C)`），文件第 2 行，sha256 `da717e8616ea`
- 原文单元格: `−20`
- 原表上下文:
```text
L1: Sample,Sample ID,Electrolyte,Temperature (°C),Capacity (mAh g-1),Rate (C),Cycles
L2: A,S-101,diglyme,−20,312 ± 3,0.2,1000
L3: B,S-102,diglyme,−20,287 ± 4,0.2,1000
```

### E04 Control sample C specific capacity at 25 °C
- 数值: 341 ± 5；规范单位 `mAh/g`（原表写法 `mAh g-1`，来源: header）
- 出处: `tables/capacity.csv` 第 3 数据行，E 列（表头 `Capacity (mAh g-1)`），文件第 4 行，sha256 `da717e8616ea`
- 原文单元格: `341 ± 5`
- 原表上下文:
```text
L3: B,S-102,diglyme,−20,287 ± 4,0.2,1000
L4: C,S-103,ec-dec,25,341 ± 5,0.1,500
L5: 
```

### E05 Capacity retention sample A after 1000 cycles
- 数值: 84.6；规范单位 `%`（原表写法 `%`，来源: header）
- 出处: `tables/retention.md` 第 1 数据行，B 列（表头 `Retention (%)`），文件第 3 行，sha256 `0ebdd6ccd398`
- 原文单元格: `84.6`
- 原表上下文:
```text
L2: | --- | --- | --- | --- | --- |
L3: | A | 84.6 | 99.8 | 0.20 | 310 |
L4: | B | 71.2 | 99.5 | 0.20 | 285 |
```

### E06 Post-mortem electrode thickness sample A
- 数值: 45；规范单位 `µm`（原表写法 `µm`，来源: header）
- 出处: `tables/samples.json` 第 1 数据行，C 列（表头 `Thickness (µm)`），JSON 表（无物理行号），sha256 `4f61bcafe4e6`
- 原文单元格: `45`
- 原表位置: `tables/samples.json` → rows[0] 的 `Thickness (µm)` 字段（JSON 表无物理行号）

### E07 Stack pressure sample A
- 数值: 1.20；规范单位 `MPa`（原表写法 `MPa`，来源: header）
- 出处: `tables/samples.json` 第 1 数据行，B 列（表头 `Pressure (MPa)`），JSON 表（无物理行号），sha256 `4f61bcafe4e6`
- 原文单元格: `1.20`
- 原表位置: `tables/samples.json` → rows[0] 的 `Pressure (MPa)` 字段（JSON 表无物理行号）

### E08 Test temperature for sample C
- 数值: 25；规范单位 `°C`（原表写法 `°C`，来源: header）
- 出处: `tables/capacity.csv` 第 3 数据行，D 列（表头 `Temperature (°C)`），文件第 4 行，sha256 `da717e8616ea`
- 原文单元格: `25`
- 原表上下文:
```text
L3: B,S-102,diglyme,−20,287 ± 4,0.2,1000
L4: C,S-103,ec-dec,25,341 ± 5,0.1,500
L5: 
```

### E09 C-rate of the sample A capacity value
- 数值: 0.2；规范单位 `C`（原表写法 `C`，来源: header）
- 出处: `tables/capacity.csv` 第 1 数据行，F 列（表头 `Rate (C)`），文件第 2 行，sha256 `da717e8616ea`
- 原文单元格: `0.2`
- 原表上下文:
```text
L1: Sample,Sample ID,Electrolyte,Temperature (°C),Capacity (mAh g-1),Rate (C),Cycles
L2: A,S-101,diglyme,−20,312 ± 3,0.2,1000
L3: B,S-102,diglyme,−20,287 ± 4,0.2,1000
```

### E10 Capacity retention sample B after 1000 cycles
- 数值: 71.2；规范单位 `%`（原表写法 `%`，来源: header）
- 出处: `tables/retention.md` 第 2 数据行，B 列（表头 `Retention (%)`），文件第 4 行，sha256 `0ebdd6ccd398`
- 原文单元格: `71.2`
- 原表上下文:
```text
L3: | A | 84.6 | 99.8 | 0.20 | 310 |
L4: | B | 71.2 | 99.5 | 0.20 | 285 |
L5: | C | 92.1 | 99.9 | 0.10 | 338 |
```

### E11 Sample A reversible capacity from the retention table
- 数值: 310；规范单位 `mAh/g`（原表写法 `mA h g^-1`，来源: header）
- 出处: `tables/retention.md` 第 1 数据行，E 列（表头 `Reversible capacity (mA h g^-1)`），文件第 3 行，sha256 `0ebdd6ccd398`
- 原文单元格: `310`
- 原表上下文:
```text
L2: | --- | --- | --- | --- | --- |
L3: | A | 84.6 | 99.8 | 0.20 | 310 |
L4: | B | 71.2 | 99.5 | 0.20 | 285 |
```
