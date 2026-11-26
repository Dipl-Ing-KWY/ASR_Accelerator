# M9 PS 应用服务规格交付与文档审查

**日期：** 2026-11-26（Europe/Berlin）  
**Task：** P8-001 的规格文档准备子项  
**子项状态：** DONE；P8-001 的依赖/平台/schema 实现冻结及后续 P8 编码尚未完成  
**范围：** 文档新增、架构审查、导航和需求/测试追踪；未实现应用、运行网络服务或操作开发板。  
**取证基线：** `3193c98450300d4c79fd40508d4539dd7106a7bf`，仓库默认分支 main。

## 交付

主文档为 [M9 PS 应用服务与外部接口 Specification](../../../docs/spec/09_PS_APPLICATION_SERVICE.md)，v0.1 / Proposed Contract。包含30条规范需求、8个M9实现单元、15项T-APP验收执行合同和P8-001～008任务。正文SHA-256：`31f61df05265d23c01f0f6afc8f2378fffd7fae54d7c5c44f42ea9d4d16fa857`。

同步更新根README、PS入口、总体设计、公共接口导航、目录归属、子模块索引、开发计划、TEST_PLAN、需求追踪和ADR-029～033。只增加相关应用层内容，原M1–M8、P0–P7、G0–G5和既有验收结果保持原意。

首版为有限ASR会话、Linux用户态C/C++服务、HTTP控制与WebSocket事件、设备级持久journal、单primary接收确认、外部异步总结。真实MIC按已验证的有限窗口策略声明停止能力；明确引用现有Issue #1～4，不把应用停止/超时当作DMA停写证据。

## 架构审查

`asr_architecture` 按仓库角色配置独立对照公共接口、M4和当前板级限制审查，最终结论为 **PASS（仅Proposed合同文档）**，绑定上述主文档hash。

审查中收敛的关键边界：

- 正常停止与abort遵循M4发布线性化点；HP1即时停止未验时采用finish_finite_window，报告真实停止状态。
- 全局journal能够补传断线期间完整开始/结束的会话；有效游标取客户端游标与已持久ACK的较小值，覆盖最后一条ACK丢失且无后续事件的情况。
- primary连接替换使用subscription身份隔离旧ACK；observer不能推进持久游标或阻塞其他连接。
- final与ended成对事务提交；存储提交超时按UNKNOWN处理，隔离旧writer并回读后再决定恢复，避免两个矛盾终态。
- start预留至少三个可靠序号及本轮终态存储空间；未ACK记录不因容量/TTL自动覆盖；跨boot时基与journal lineage明确。

未发现阻塞v0.1作为Proposed Contract交付的设计问题；这不是生产签核或实时性能结论。

## 独立静态检查

`asr_verify` 独立检查主文档与十份导航/索引，使用基线完整仓库tree清单核对未下载路径，避免把临时部分快照误判为缺文件。

| 检查 | 结果 | 实际证据 |
|---|---|---|
| 基线身份 | PASS | 十个修改前文档的Git blob SHA与远端取证内容一致 |
| 需求/锚点唯一性 | PASS | 30个规范定义、30个显式锚点，无重复 |
| 需求追踪 | PASS | 30/30需求均有owner与test；覆盖8个M9单元和15个T-APP |
| JSON与Markdown结构 | PASS | 2个JSON示例可解析；围栏配对、表格列数检查通过 |
| 文档链接 | PASS | 主文档本地引用可解析；59条选定新增导航/追踪链接及需求锚点可解析 |
| 任务与实现归属 | PASS | 8项P8任务、8个M9单元唯一；未来源码路径明确为规划 |
| 结果状态 | PASS | 新测试与实现状态均为NOT_RUN/未实现，没有将文档检查记成运行验收 |
| 软件/网络/ARM32/实板/性能/断电 | NOT_RUN | 本次为规格文档任务，没有相应运行环境操作或性能测量 |

主整合者另以Python核对修改前blob hash、30条trace行、15项测试、8任务/8单元及2个JSON示例，检查退出码0。索引差异只涉及相关新增导航/条款和开发计划版本，未改源码、模型、RTL、驱动或现有报告。

### 可在仓库根复查的核心静态命令

下面为本次检查逻辑的可复查子集，不能替代未来T-APP运行验收：

```bash
python - <<'PY'
from pathlib import Path
import hashlib, json, re
p = Path('docs/spec/09_PS_APPLICATION_SERVICE.md')
s = p.read_text(encoding='utf-8')
trace = Path('docs/verification/REQUIREMENTS_TRACEABILITY.md').read_text(encoding='utf-8')
ids = re.findall(r'^\*\*(M09-[A-Z]+-\d{3})', s, re.M)
assert len(ids) == len(set(ids)) == 30
for item in ids:
    assert trace.count('[' + item + ']') == 1
    row = next(line for line in trace.splitlines() if '[' + item + ']' in line)
    assert 'M9.S' in row and 'T-APP-' in row and 'NOT_RUN' in row
blocks = re.findall(r'```json\n(.*?)\n```', s, re.S)
assert len(blocks) == 2
for block in blocks:
    json.loads(block)
print('PASS', len(ids), 'requirements;', len(blocks), 'JSON examples')
print(hashlib.sha256(p.read_bytes()).hexdigest())
PY
```

## 交接与剩余工作

后续从P8-001读取平台/source能力和依赖冻结要求，再按§14拆分功能与验证。先做host协议/状态/存储原型，随后连接真实Runtime、ARM32与有限实麦。现有[#1](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/1)、[#2](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/2)、[#3](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/3)、[#4](https://github.com/Dipl-Ing-KWY/ASR_Accelerator/issues/4)由原任务继续取证；本报告不关闭它们。资源/延迟实测为TBD，板卡状态未改变。

交付文件与SHA-256见同目录manifest.json；该清单绑定文档快照，不声称有可部署应用包。
