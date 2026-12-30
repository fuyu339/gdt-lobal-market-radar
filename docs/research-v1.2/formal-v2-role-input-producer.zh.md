# V2候选输入构造的实际边界

`formal_obstacle_v2_producer.produce_actual_v2_role_inputs` 接受现有
ActualAttentionRequest、只读候选 registry 对象、精确逻辑 snapshot、registry scope 和
原始登记时钟；读取已批准的现有原始来源，不接受 caller 声称完整的 frames/hash。
使用四周期精确来源、原 registry CANDIDATE_ONLY 前缀承诺、原 detector、
独立 reviewer、完整融合 audit、实际 registry 谱系一致性核验，产生 28 个
typed MethodEvidence、确有独立排除凭证的 typed Exclusion、原始角色/融合 draft。

不能从融合 registry 的 version 推导单独原 raw zone 的可信历史 version。
reviewer 的 known_at 在实际显式时钟模式为 SOURCE_AVAILABILITY_AS_OF_ONLY_NOT_HISTORICAL_OBSERVATION，
而不是原历史独立角色认证时钟。当前重新计算不能回填原历史实际认证时间。
因此返回的 raw_formal_version/historical_role_known_at/actual_verified_at 保持 None，
Universe=None。不把动态识别、转换路径、冲量候选、当前几何或融合星级自升格为正式角色资格。
未核实 raw identity/排除保留 UNKNOWN；没有原始独立排除凭证不补成完整方法。
合并多成员不能复用融合星级当每个 raw 星级。此候选入口不授予行情权限、正式 A 榜或 RR。
原有正式独立 review 许可、clock、逐 raw version/signature 及完成 inventory 的 gate 不改。

独立验证：`python -B -m unittest tests.test_formal_obstacle_v2_producer -v`。
合成来源实算 detector/review/fusion，另设明确 SYNTHETIC_ONLY 协议完整正例，
缺证、篡改 review 或试图将 synthetic completion 指向 actual root 均拒绝。
真实已授权正式来源/原 raw clock 尚未实测，不能以该合成结果替代。
