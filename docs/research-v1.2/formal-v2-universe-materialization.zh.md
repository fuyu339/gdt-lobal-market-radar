# V2精确完整Universe自动构造边界

`materialize_actual_v2_clock` 不读取使用者手写完整Universe。它首先从现有
owner私人trust.json独立注册的精确文件读取Member/Fusion补充及原独立review。
该文件的schema为 GDT_V2_MEMBER_FUSION_COMPLETION_V1：
members、fusions、review_file、raw_observation_refs（可为空）。
现有trust.json schema不变；对应文件须有独立packet_sha256及 reviews.completion 原review哈希。
这不是新的权限或签名服务。原有权限、用户保管、独立注册和原独立review必须真实存在。

实际入口重读现有批准原始源、七方法独立review、原候选registry。
由这些数据生成Root的物理/逻辑来源绑定、28个MethodEvidence、原Exclusion；
原独立review的实际reviewed_at及各Member/Fusion真实补证不得自行推断。
原raw ID / method/role/bounds/reaction/role-proof、实际已证明星及原动态投影、转换回测、
全部独立融合成员/边界/反应/父谱系逐一比对。方法及成员按(period,method)及raw ID排序；
fusion按fused ID排序，prefix/availability按period排序，与原review完整Universe哈希严格一致。
需要提供本地原raw观测引用时，必须精确读回其原版本、实际观测UTC和原角色证据，
禁止以观察未来源来填充既往known_at。无本地观察时不可从candidate版本自行补原版本，
仍必须由原真实独立review的每条成员source reference及exact hash独立覆盖。

完成后调用原 verify、原独立 _parse_review、原 verify_actual_clock；
后者实际调用 read_actual_v2_registry 和独立source readback，旧门禁完全保留。
任何不完整方法、原版本/角色未获独立证据、原融合缺失、未注册review/合法source缺失均UNKNOWN。
已验证的完整结构也只授予原有结构/障碍clock类型，绝不直接授予交易资格、净RR或最终A榜。
当前真实正式历史原始源及独立review未取得，不能把合成完整例升格。

合成完整正例及负例命令：
`python -B -m unittest tests.test_formal_obstacle_v2_materialization -v`
