# V2 七类障碍证据独立源闭包（候选，未部署）

V1正式入口、策略、评分及科学门禁不变。V2新增独立类型化七类×四周期清单、原始身份和排除证据、动态原锚点、角色与去重、融合和边界映射，并复用冻结PA/G障碍选取公式。合成输入仅证明接口计算和拒绝路径；真实源读取器按精确来源授权、日期、原始行、完整UTC日历、实际可知时钟、四周期嵌套及独立结构核查。

源接口不会发起网络调用或自行授权。当前精确源日历适配器仅支持既已定义的Binance现货适配器；不将Twelve Data私人MID读入资格等同于正式科学可用性。现有候选ZoneRegistry不等同正式事件及可信市场版本证明。来源/正式报价、完整成本或独立正式证据缺失时，正式RR为UNKNOWN；不改变个人候选、Attention或B榜展示。V2真实正式运行尚未验收。

独立Python 3.12.16复验：
```
PYTHONPATH=.:tests python -B -m unittest tests.test_formal_obstacle_v2 tests.test_formal_obstacle_v2_registry tests.test_formal_obstacle_v2_source -v
```
