# P1-001 模型来源验收

**结果** `PASS`，覆盖 M3.S01、T-MODEL-01 来源子项。Zipformer Small CTC 中文 INT8 固定到 2025-04-01 发布资产 `242594222`。下载的 `tar.bz2` 为 21,264,113 字节，验证 SHA-256 `b3b309f7ce4a737195fcc6963ea19b0653a7d3401580af5ae0d3e284cbb71f0b`。

`freeze_sources.py` 校验压缩包并发布六个只读原文件到 `model/original/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01`。源清单记录模型、分词器、词表、三个示例 WAV 的实际大小及哈希。[来源锁](../../../configs/model_preparation/fixed_source.json) · [源文件验收清单](../../../model/metadata/model_source_manifest.json)

Hugging Face 对应 revision 为 `763e4e5169ede1a08c65ee03b20ee6adb797ad0a`，五个 LFS 文件的 SHA-256 与 GitHub 发行包解出的字节一致。`tokens.txt` 从固定 revision 单独下载验证，其 SHA-256 也一致。模型卡声明 Apache-2.0，示例声音的单独分发授权待核对。示例语音在本机用于 smoke，CER 的有标签语料来自 Google FLEURS。[源 API 快照](huggingface_model_api.json) · [固定模型卡](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01/tree/763e4e5169ede1a08c65ee03b20ee6adb797ad0a) · [PC 验证与标签来源](../../P1-002/20261118-pc-asr-baseline/summary.md)

以下命令从项目根目录执行。实际使用 Python 3.11.5 和 `--archive` 校验本机缓存包，输出 `SOURCE_FILES_VERIFIED`、`archive_validation=VERIFIED`，退出码 0。

```powershell
$py = 'build/host/m3_pc_venv/Scripts/python.exe'
$id = 'sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01'
& $py scripts/model_preparation/freeze_sources.py `
    --archive "build/host/m3_source_bootstrap/$id.tar.bz2" `
    --output-dir "model/original/$id" --manifest-out model/metadata/model_source_manifest.json
```

获取缓存包可改用 `--download`。使用固定缓存包对该路径复验得到相同的六文件哈希，并保留了独立 manifest。2026-11-20 用相同归档再验证原位文件并刷新源证据引用。[缓存路径复验](cached-download-replay.json) · [最新归档复验](../20261120-m3-source-recheck/source_manifest.json) · [复跑说明](../../../README.md#复跑原模型-pc-基线)
