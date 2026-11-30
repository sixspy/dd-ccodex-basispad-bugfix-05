# BUGFIX-05 封修说明 · 风控审批允许申请人自批

- 封修日期：2026-11-30（当日封修）
- 题号：basispad-bugfix-05
- 修复主题：风控审批允许申请人自批
- 登录体系：原样保留，未改账号、会话与角色判定
- 测试器锚点：自批修锚
- 互斥锁名：风控自批互斥
- 压测命令：`python -m tests.duel_self_approve_pack`

## 一、埋雷与修链补记

埋雷点位于 `backend/risk_svc.py` 的 approve 写口：审批分支只校验
`status == 'pending'`，未校验审批人与申请人是否同一人，导致同一
trader 的 admin 会话可以把自己提交的 pending 单自批通过。

修链补记（独立记录，不与权益回滚等邻修叙事混用）：

1. 申请人自批解冻原本仍能成功——冻结的策略纸面簿被直接翻成 active，
   正式风控申请被写成 approved，双人审批形同虚设。
2. 合规要求是**拦截写口**，不是改解冻页提示：本修在后端 approve
   写口落硬闸，前端按钮禁用仅为体验层，绕过前端直打接口同样 409。
3. 拦截后**零正式解冻行**：`sleeves.status` 不翻、`risk_limits`
   不改、`risk_requests` 仍 pending 且 `approved_by` 留空、无正式
   approve 审计痕。
4. 交端口径写清两个角色：**申请人（requested_by）与审批人
   （approved_by）必须为不同自然人账号**；同用户名多会话持不同
   token，互视为争用对手，不视为不同审批人。

## 二、正确性口径（甲路径，不混用乙路径）

本修选定**甲路径：自批整笔拒写**。

- 自批请求在任何正式写与决策锁之前被 409 拒绝；
- 正式申请保持 pending，正式簿状态与限额零改写；
- 不落任何「影子批准草案」，不引入影子升正流程；
- 乙路径（只落影子批准草案、正式区零改）在本修中不实现、不混用。

乙路径相关的防假绿要求落在只读侧：策略纸面簿服务
（`sleeves_svc.py`）正式状态灯只认 `sleeves.status`，待复核解冻以
独立计数 `pending_unfreeze_requests` 联查暴露，绝不把待复核/影子
信息渲染成 active 假绿。

## 三、并发修「风控自批互斥」（与甲乙口径拆开）

- 锁服务新增 `acquire_decision_lock`：借 `write_locks.resource`
  UNIQUE 约束做原子 INSERT 占位，并发决策只有一路成功，败方立即
  409，杜绝无锁双成。
- 锁资源 `risk_approve:{rid}`，holder 为 `用户名:会话token`。
- 胜方：锁内复查仍 pending 后落正式写（申请 approved、簿/限额生效、
  一条正式 approve 审计痕）。
- 败方：只写 `approve_contention` 争用痕（独立短事务），正式申请、
  策略簿、限额零改。
- 争用互斥解决「两路抢批」，甲乙口径解决「同一人能不能批自己」，
  两者拆开，互不替代。

## 四、改动服务与页面

- `backend/risk_svc.py`：自批写口硬闸（甲路径）+ 决策锁 + 败方只痕
- `backend/locks.py`：原子决策锁原语
- `backend/sleeves_svc.py`：正式灯与待复核计数联查，防假绿
- `backend/audit_svc.py`：审计支持 action/entity 过滤，正式痕与
  争用痕可跨表回查
- `backend/history_svc.py`：风控审批进入时间线，申请人/审批人可回溯
- `frontend/js/views/risk_view.js`（风控限额页）：审批人列、自批按钮
  禁用并明示「申请人不得自批」
- `frontend/js/views/sleeves_view.js`（策略纸面簿页）：状态灯只认真式
  账，另列待复核解冻计数
- `frontend/js/app.js`：向风控视图传入当前登录人

## 五、红→绿证据

红测夹具以「申请人自批仍成功」起笔，三缺陷分居异服务，修复前先红：

| 缺陷测路径 | 失败看点（红） |
| --- | --- |
| `tests/bug_self_appr_red.py` | 自批后正式申请变 approved、簿被解冻/限额被改写 |
| `tests/bug_self_sleeve_fake.py` | 策略簿页把影子/待复核自批当成已解冻假绿 |
| `tests/bug_self_race.py` | 两路以上抢「风控自批互斥」无锁双成 |

- 修复前：5 项缺陷断言红（压测每轮 2~5 路多胜、多条正式痕、零争用痕）。
- 修复后：全量 18 项通过；`duel_self_approve_pack` 5 轮各 6 路，
  每轮恰 1 胜 5 败、1 条正式 approve 痕 + 5 条争用痕，终态 approved。
- 五页（时间线、总览、委托撮合、风控限额、策略纸面簿）接口与静态
  资源均 200；端到端自批 409 且账实零改，他人批准 200 正常落库。

## 六、交班约束

- 申请人与审批人同人即拒，拦截在写口，禁止退回为仅前端提示。
- 本修自批拦截叙事为 basispad-bugfix-05 专属，禁止整段外借或粘到
  权益回滚等邻修；邻修须各自独立措辞。
- 禁止折中补丁、禁止只改页角标徽章。
