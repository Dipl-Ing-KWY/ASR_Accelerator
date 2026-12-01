# U2 槽重试裁定

Sol 技术审查发现 5a2c918 在分配成功前发布了 retained slot owner。初次分配失败后存在空槽解引用，替换失败后旧槽可能被新 owner 错误复用。先构造临时 shared_ptr，再持原 packet_lock 同步发布两个成员。功能块源文本直接提取到隔离故障注入 harness，模拟一次分配失败并检查旧 owner/slot 对保持不变，然后同实例完成重试。覆盖空槽首次设置和已有 owner 替换。

- 5a2c918 故障复现 exit=3，partial slot publication。
- 修正后同测试 exit=0，失败前后的匹配 owner/slot 对和重试均正确。
- 该验证只覆盖槽发布时序。Generic P5-001 权重变化兼容及只读 token 作用域另有复核，不能把 5a2c918 作为可部署版本。

执行：git show 5a2c918:ps/ort_custom_op/fixed_projection_op.cc 分别和新源码供 raw/extract_publication_test.py 提取。g++ -std=c++11 -O2 -Wall -Wextra -Werror -static 编译并对两个源快照执行测试，原始退出结果见 raw。
