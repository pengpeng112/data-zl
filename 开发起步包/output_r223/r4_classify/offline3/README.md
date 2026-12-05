> 类别：证据（223-R4 S4.5 分类候选离线产物索引）

# offline3 产物说明（大文件已删，确定性可复现）

- `candidates.csv`（215MB）与 `proposals.json`（135MB）为本目录生成器原始产物，因体积原因未入库；
  保留 `candidates_sample_50rows.csv`（前 50 行样例）、`summary.json`、`SHA256SUMS.txt`（含两份大文件的完整 sha256，可校验复现结果）。
- 复现步骤（键口径：平台库导出的 source_code/namespace）：
  1) 只读导出表列清单（SQL 见 执行记录_R4.md §2 第 4 步）得 tables_plat.csv / columns_plat.csv；
  2) `backend/.venv/Scripts/python.exe backend/scripts/build_security_classification_candidates.py \
       --tables-csv tables_plat.csv --columns-csv columns_plat.csv --out-dir <本目录>`
  生成器确定性输出（时间取输入 mtime），重跑应得 byte-identical 文件并以 SHA256SUMS.txt 对拍。
- 入库结果：planned=51,090（表 663/列 50,427）→ apply 51,090 → 复跑 planned=0；见 ../s45_import_preview.json。
