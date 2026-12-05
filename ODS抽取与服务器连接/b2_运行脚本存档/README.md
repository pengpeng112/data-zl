# B2 运行脚本存档（2026-12-05 入库，B2 实际使用的直跑形态）

> B2 未按原计划经 DataX-Web 建临时项目/作业（S2 偏差，见 b2 验收单 §四），改为在执行器主机
> 9.169 直接运行 `python /home/datax/bin/datax.py <渲染json>`（python2 + JAVA_HOME=/home/jdk1.8.0_171）。
> 本目录是当时的构建/解密脚本与操作要点，**凭据注入逻辑已过时**：B3 起凭据回归调度中心托管，
> 独立解密路径废弃（留档仅为审计与回退参考）。

| 文件 | 用途 |
|---|---|
| build2_window_mode.py | B2 实际构建器（窗口+三信号+LENGTHB 超宽排除+批号列注入），凭据来自 env RU/RP/WU/WP |
| decrypt_datax_creds.py | 调度中心同款派生解密（种子读 application.yml，不落盘）：SHA1PRNG→SHA1(SHA1(seed))[:16]→AES-128-ECB，openssl 解密 |
| run_steps.md | B2 直跑命令序列与注意点 |

安全注记：两脚本本身不含任何凭据与种子值；历史上明文凭据仅存在于 9.169 /tmp 临时文件（0600、用后即删，目录已整体删除）。
